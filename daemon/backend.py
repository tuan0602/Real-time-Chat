#
# Copyright (C) 2026 pdnguyen of HCMC University of Technology VNU-HCM.
# All rights reserved.
# This file is part of the CO3093/CO3094 course.
#
# AsynapRous release
#
# The authors hereby grant to Licensee personal permission to use
# and modify the Licensed Source Code for the sole purpose of studying
# while attending the course
#

"""
daemon.backend
~~~~~~~~~~~~~~~~~

This module provides a backend object to manage and persist backend daemon.
It implements a basic backend server using Python's socket, threading, and
select libraries — no asyncio or selectors wrapper used.

Three non-blocking modes are supported:

  threading  — one thread per connection (default).
  callback   — single-thread event loop driven by select.select() syscall.
  coroutine  — single-thread event loop driving generator-based coroutines
               via select.select(); no asyncio involved.
"""

import socket
import threading
import select
import inspect

from .response import *
from .httpadapter import HttpAdapter
from .dictionary import CaseInsensitiveDict

# mode_async = "threading"
# mode_async = "callback"
mode_async = "coroutine"


# ──────────────────────────────────────────────
# Mode 1: Multi-thread
# ──────────────────────────────────────────────

def handle_client(ip, port, conn, addr, routes):
    """
    Initializes an HttpAdapter and delegates to handle_client (threading mode).

    :param ip (str): Server IP address.
    :param port (int): Server port.
    :param conn (socket): Client connection socket.
    :param addr (tuple): Client address.
    :param routes (dict): Route handler mapping.
    """
    print("[Backend] handle_client from {}".format(addr))
    daemon = HttpAdapter(ip, port, conn, addr, routes)
    daemon.handle_client(conn, addr, routes)


# ──────────────────────────────────────────────
# Mode 2: Callback / Event-driven  (select.select)
# ──────────────────────────────────────────────

def run_callback_loop(server, ip, port, routes):
    """
    Single-thread event loop using select.select() syscall directly.

    The loop monitors a set of sockets. When the server socket is readable
    a new connection is accepted and added to the watch list. When a client
    socket is readable its request is handled via HttpAdapter.handle_client_select,
    which itself uses select.select() to guard both the read and write phases.

    :param server (socket): Bound, listening server socket (non-blocking).
    :param ip (str): Server IP address.
    :param port (int): Server port.
    :param routes (dict): Route handler mapping.
    """
    # Track all sockets we are watching for readability
    read_list = [server]

    print("[Backend] Callback/select loop started on port {}".format(port))

    while True:
        # select.select — block until at least one socket is ready
        readable, _, exceptional = select.select(read_list, [], read_list, 1)

        for sock in exceptional:
            print("[Backend] Socket error, removing: {}".format(sock))
            read_list.remove(sock)
            sock.close()

        for sock in readable:
            if sock is server:
                # New incoming connection
                conn, addr = server.accept()
                conn.setblocking(False)
                read_list.append(conn)
                print("[Backend] Callback: new connection from {}".format(addr))
            else:
                # Existing client has data ready — handle in a thread so the
                # event loop is not blocked while processing the request
                addr = sock.getpeername()
                read_list.remove(sock)
                t = threading.Thread(
                    target=_callback_worker,
                    args=(ip, port, sock, addr, routes),
                    daemon=True
                )
                t.start()


def _callback_worker(ip, port, conn, addr, routes):
    """
    Worker called by the callback event loop when a client socket is readable.
    Delegates to HttpAdapter.handle_client_select which uses select internally.

    :param ip (str): Server IP.
    :param port (int): Server port.
    :param conn (socket): Readable client socket.
    :param addr (tuple): Client address.
    :param routes (dict): Route handler mapping.
    """
    print("[Backend] Callback worker handling {}".format(addr))
    daemon = HttpAdapter(ip, port, conn, addr, routes)
    daemon.handle_client_select(conn, addr, routes)


# ──────────────────────────────────────────────
# Mode 3: Coroutine  (generator-based, no asyncio)
# ──────────────────────────────────────────────

def run_coroutine_loop(server, ip, port, routes):
    """
    Single-thread event loop driving generator-based coroutines.

    Coroutines are plain Python generators produced by
    HttpAdapter.handle_client_coroutine(). The loop uses select.select()
    to decide when to resume each coroutine:

      - When a coroutine yields ('read',  sock): add sock to read_wait.
      - When a coroutine yields ('write', sock): add sock to write_wait.
      - select.select() blocks until at least one sock is ready.
      - For read-ready sockets: call gen.send(data) to resume the coroutine.
      - For write-ready sockets: call gen.send(None) to resume the coroutine.

    :param server (socket): Bound, listening server socket (non-blocking).
    :param ip (str): Server IP address.
    :param port (int): Server port.
    :param routes (dict): Route handler mapping.
    """
    # Pending coroutines waiting for I/O
    # read_wait  / write_wait: {socket: generator}
    read_wait  = {}
    write_wait = {}

    # Bootstrap: the server socket itself needs to be watched for new connections
    # We model it as a special coroutine that yields ('read', server) forever
    def _accept_coroutine():
        while True:
            yield ('read', server)

    read_wait[server] = _accept_coroutine()
    next(read_wait[server])   # prime the generator to the first yield

    print("[Backend] Coroutine event loop started on port {}".format(port))

    while True:
        # Build watch lists from pending coroutines
        r_socks = list(read_wait.keys())
        w_socks = list(write_wait.keys())

        if not r_socks and not w_socks:
            break

        readable, writable, _ = select.select(r_socks, w_socks, [], 1)

        # Handle readable sockets
        for sock in readable:
            gen = read_wait.pop(sock)

            if sock is server:
                # Accept new connection and create a coroutine for it
                conn, addr = server.accept()
                conn.setblocking(False)
                print("[Backend] Coroutine: new connection from {}".format(addr))

                # Re-register server for next accept
                read_wait[server] = gen
                try:
                    next(gen)   # advance accept_coroutine back to its yield
                except StopIteration:
                    pass

                # Create client coroutine and prime it to first yield
                adapter = HttpAdapter(ip, port, conn, addr, routes)
                client_gen = adapter.handle_client_coroutine(conn, addr, routes)
                try:
                    event, target = next(client_gen)   # should yield ('read', conn)
                    if event == 'read':
                        read_wait[target] = client_gen
                    elif event == 'write':
                        write_wait[target] = client_gen
                except StopIteration:
                    pass
            else:
                # Client socket readable — read data and resume coroutine
                try:
                    data = sock.recv(4096)
                except Exception:
                    data = b''

                try:
                    event, target = gen.send(data)   # resumes after yield ('read', conn)
                    if event == 'write':
                        write_wait[target] = gen
                    elif event == 'read':
                        read_wait[target] = gen
                except StopIteration:
                    pass

        # Handle writable sockets
        for sock in writable:
            gen = write_wait.pop(sock)
            try:
                event, target = gen.send(None)   # resumes after yield ('write', conn)
                if event == 'read':
                    read_wait[target] = gen
                elif event == 'write':
                    write_wait[target] = gen
            except StopIteration:
                pass


# ──────────────────────────────────────────────
# Entry points
# ──────────────────────────────────────────────

def run_backend(ip, port, routes):
    """
    Starts the backend server and dispatches to the selected non-blocking mode.

    :param ip (str): IP address to bind the server.
    :param port (int): Port number to listen on.
    :param routes (dict): Route handler mapping.
    """
    global mode_async

    print("[Backend] Starting — mode={} port={}".format(mode_async, port))

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server.bind((ip, port))
        server.listen(50)
        print("[Backend] Listening on port {}".format(port))

        if mode_async == "callback":
            server.setblocking(False)
            run_callback_loop(server, ip, port, routes)

        elif mode_async == "coroutine":
            server.setblocking(False)
            run_coroutine_loop(server, ip, port, routes)

        else:
            # Default: threading
            print("[Backend] Threading mode active")
            while True:
                conn, addr = server.accept()
                t = threading.Thread(
                    target=handle_client,
                    args=(ip, port, conn, addr, routes),
                    daemon=True
                )
                t.start()

    except socket.error as e:
        print("[Backend] Socket error: {}".format(e))
    finally:
        server.close()


def create_backend(ip, port, routes={}):
    """
    Entry point for creating and running the backend server.

    :param ip (str): IP address to bind the server.
    :param port (int): Port number to listen on.
    :param routes (dict): Route handler mapping. Defaults to empty dict.
    """
    run_backend(ip, port, routes)