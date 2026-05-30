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
daemon.httpadapter
~~~~~~~~~~~~~~~~~

This module provides a http adapter object to manage and persist 
http settings (headers, bodies). The adapter supports both
raw URL paths and RESTful route definitions, and integrates with
Request and Response objects to handle client-server communication.
"""

from .request import Request
from .response import Response
from .dictionary import CaseInsensitiveDict

import select
import inspect


class HttpAdapter:
    """
    A mutable :class:`HTTP adapter <HTTP adapter>` for managing client connections
    and routing requests.

    Attributes:
        ip (str): IP address of the client.
        port (int): Port number of the client.
        conn (socket): Active socket connection.
        connaddr (tuple): Address of the connected client.
        routes (dict): Mapping of route paths to handler functions.
        request (Request): Request object for parsing incoming data.
        response (Response): Response object for building and sending replies.
    """

    __attrs__ = [
        "ip", "port", "conn", "connaddr",
        "routes", "request", "response",
    ]

    def __init__(self, ip, port, conn, connaddr, routes):
        """
        Initialize a new HttpAdapter instance.

        :param ip (str): IP address of the client.
        :param port (int): Port number of the client.
        :param conn (socket): Active socket connection.
        :param connaddr (tuple): Address of the connected client.
        :param routes (dict): Mapping of route paths to handler functions.
        """
        self.ip = ip
        self.port = port
        self.conn = conn
        self.connaddr = connaddr
        self.routes = routes
        self.request = Request()
        self.response = Response()

    # ------------------------------------------------------------------
    # Internal helper
    # ------------------------------------------------------------------

    def _process_request(self, conn, addr, data):
        """
        Parse raw bytes, dispatch to hook or static file, return response bytes.

        :param conn: Client socket.
        :param addr: Client address tuple.
        :param data (bytes): Raw received bytes.
        :rtype: bytes
        """
        req = self.request
        resp = self.response

        msg = data.decode('utf-8', errors='ignore')
        req.prepare(msg, self.routes)
        req.cookies = self.extract_cookies(req, resp)

        print("[HttpAdapter] Processing request from {}".format(addr))

        if req.hook:
            response_data = req.hook(req)
            if response_data is None:
                response_data = resp.build_notfound()
        else:
            response_data = resp.build_response(req)

        return response_data

    # ------------------------------------------------------------------
    # Mode 1: Multi-thread  (blocking recv — safe because each conn has
    #         its own thread, so blocking only blocks that one thread)
    # ------------------------------------------------------------------

    def handle_client(self, conn, addr, routes):
        """
        Handle an incoming client connection — multi-thread mode.

        Each connection runs in its own thread so blocking recv is fine.
        A 10-second timeout prevents threads from hanging on idle connections.

        :param conn (socket): The client socket connection.
        :param addr (tuple): The client address.
        :param routes (dict): Route mapping for dispatching requests.
        """
        self.conn = conn
        self.connaddr = addr
        conn.settimeout(10)

        try:
            data = conn.recv(4096)
            if not data:
                return
            response_data = self._process_request(conn, addr, data)
            conn.sendall(response_data)
        except Exception as e:
            print("[HttpAdapter] handle_client error: {}".format(e))
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Mode 2: Callback / Event-driven  (uses select.select syscall)
    # ------------------------------------------------------------------

    def handle_client_select(self, conn, addr, routes):
        """
        Handle an incoming client connection — callback/event-driven mode.

        Called by the selector event loop in backend.py only AFTER select.select()
        confirms the socket has data ready. Uses select.select() again internally
        to guard the write phase.

        :param conn (socket): The client socket connection (already readable).
        :param addr (tuple): The client address.
        :param routes (dict): Route mapping for dispatching requests.
        """
        self.conn = conn
        self.connaddr = addr

        try:
            # Double-check readability with a short timeout (should be instant
            # since backend already confirmed readable, but guards edge cases)
            readable, _, _ = select.select([conn], [], [], 5)
            if not readable:
                print("[HttpAdapter] handle_client_select: read timeout from {}".format(addr))
                return

            data = conn.recv(4096)
            if not data:
                return

            response_data = self._process_request(conn, addr, data)

            # Wait until socket is writable before sending
            _, writable, _ = select.select([], [conn], [], 5)
            if writable:
                conn.sendall(response_data)
            else:
                print("[HttpAdapter] handle_client_select: write timeout to {}".format(addr))

        except Exception as e:
            print("[HttpAdapter] handle_client_select error: {}".format(e))
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Mode 3: Coroutine  (generator-based, no asyncio)
    #
    # Protocol:
    #   - yield ('read',  conn)  => event loop waits until conn readable,
    #                               then calls gen.send(data_bytes)
    #   - yield ('write', conn)  => event loop waits until conn writable,
    #                               then calls gen.send(None)
    # ------------------------------------------------------------------

    def handle_client_coroutine(self, conn, addr, routes):
        """
        Handle an incoming client connection — generator coroutine mode.

        This is a plain Python generator, NOT asyncio. The event loop in
        backend.py drives execution via send():

            gen = adapter.handle_client_coroutine(conn, addr, routes)
            event, sock = next(gen)          # start: yields ('read', conn)
            data = sock.recv(4096)
            event, sock = gen.send(data)     # resumes: yields ('write', conn)
            gen.send(None)                   # resumes: sends response, returns

        Yields:
            ('read',  socket) — suspend until readable, then send(data_bytes)
            ('write', socket) — suspend until writable, then send(None)

        :param conn (socket): The client socket connection.
        :param addr (tuple): The client address.
        :param routes (dict): Route mapping for dispatching requests.
        """
        self.conn = conn
        self.connaddr = addr

        try:
            # Suspend and tell the event loop: "wait until conn is readable"
            data = yield ('read', conn)

            if not data:
                conn.close()
                return

            response_data = self._process_request(conn, addr, data)

            # Suspend and tell the event loop: "wait until conn is writable"
            yield ('write', conn)
            conn.sendall(response_data)

        except Exception as e:
            print("[HttpAdapter] handle_client_coroutine error: {}".format(e))
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Cookie / header helpers
    # ------------------------------------------------------------------

    def extract_cookies(self, req, resp):
        """
        Build cookies dict from the Cookie header of the request.

        :param req: :class:`Request <Request>` object.
        :param resp: :class:`Response <Response>` object.
        :rtype: dict
        """
        if hasattr(req, 'cookies') and req.cookies:
            return req.cookies

        cookies = {}
        cookie_str = req.headers.get("cookie") or req.headers.get("Cookie")

        if cookie_str and isinstance(cookie_str, str):
            try:
                for pair in cookie_str.split(";"):
                    if "=" in pair:
                        key, value = pair.strip().split("=", 1)
                        cookies[key] = value
            except Exception as e:
                print("[HttpAdapter] Cookie parse error: {}".format(e))

        return cookies

    def build_response(self, req, resp):
        """Builds a :class:`Response <Response>` object.

        :param req: The :class:`Request <Request>` used to generate the response.
        :param resp: The response object.
        :rtype: Response
        """
        response = Response()
        response.encoding = 'utf-8'
        response.raw = resp
        response.reason = response.raw.reason

        if isinstance(req.url, bytes):
            response.url = req.url.decode("utf-8")
        else:
            response.url = req.url

        response.cookies = self.extract_cookies(req, resp)
        response.request = req
        response.connection = self
        return response

    def build_json_response(self, req, resp):
        """Builds a :class:`Response <Response>` object from JSON data.

        :param req: The :class:`Request <Request>` used to generate the response.
        :param resp: The response object.
        :rtype: Response
        """
        response = Response(req)
        response.raw = resp

        if isinstance(req.url, bytes):
            response.url = req.url.decode("utf-8")
        else:
            response.url = req.url

        response.request = req
        response.connection = self
        return response

    def add_headers(self, request):
        """
        Add headers to the request. Override in subclasses to inject custom headers.

        :param request: :class:`Request <Request>` to add headers to.
        """
        pass

    def build_proxy_headers(self, proxy):
        """Returns headers to add to requests sent through a proxy.

        :param proxy: The proxy URL.
        :rtype: dict
        """
        headers = {}
        username, password = ("user1", "password")
        if username:
            headers["Proxy-Authorization"] = (username, password)
        return headers