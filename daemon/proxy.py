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
daemon.proxy
~~~~~~~~~~~~~~~~~

This module implements a simple proxy server using Python's socket and threading libraries.
It routes incoming HTTP requests to backend services based on hostname mappings and returns
the corresponding responses to clients.

Requirement:
-----------------
- socket: provides socket networking interface.
- threading: enables concurrent client handling via threads.
- response: customized :class: `Response <Response>` utilities.
- httpadapter: :class: `HttpAdapter <HttpAdapter >` adapter for HTTP request processing.
- dictionary: :class: `CaseInsensitiveDict <CaseInsensitiveDict>` for managing headers and cookies.

"""
import socket
import threading
from .response import *
from .httpadapter import HttpAdapter
from .dictionary import CaseInsensitiveDict

#: A dictionary mapping hostnames to backend IP and port tuples.
#: Used to determine routing targets for incoming requests.
PROXY_PASS = {
    "localhost:8080": ('127.0.0.1:2026', 'round-robin'),
    "localhost:8081": ('127.0.0.1:2026', 'round-robin'),  
    "localhost:8082": ('127.0.0.1:2026', 'round-robin'),  
    "127.0.0.1:8080": ('127.0.0.1:2026', 'round-robin'),
}


def forward_request(host, port, request):
    """
    Forwards an HTTP request to a backend server and retrieves the response.

    :params host (str): IP address of the backend server.
    :params port (int): port number of the backend server.
    :params request (str): incoming HTTP request.

    :rtype bytes: Raw HTTP response from the backend server. If the connection
                  fails, returns a 404 Not Found response.
    """

    backend = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        backend.connect((host, port))
        backend.sendall(request.encode())
        response = b""
        while True:
            chunk = backend.recv(4096)
            if not chunk:
                break
            response += chunk
        return response
    except socket.error as e:
      print("Socket error: {}".format(e))
      return (
            "HTTP/1.1 404 Not Found\r\n"
            "Content-Type: text/plain\r\n"
            "Content-Length: 13\r\n"
            "Connection: close\r\n"
            "\r\n"
            "404 Not Found"
        ).encode('utf-8')


rr_counter = 0

def resolve_routing_policy(hostname, routes):
    global rr_counter
    route_info = routes.get(hostname, ('127.0.0.1:2026', 'round-robin'))
    proxy_map, policy = route_info
    proxy_host = '127.0.0.1'
    proxy_port = '2026'

    if isinstance(proxy_map, list):
        if len(proxy_map) == 0:
            return '127.0.0.1', '2026'
        
        elif len(proxy_map) == 1:
            proxy_host, proxy_port = proxy_map[0].split(":", 1)
        else:
            if policy == 'round-robin':
                selected_server = proxy_map[rr_counter % len(proxy_map)]
                rr_counter += 1
                proxy_host, proxy_port = selected_server.split(":", 1)
            else:
                proxy_host, proxy_port = proxy_map[0].split(":", 1)
    else:
        proxy_host, proxy_port = proxy_map.split(":", 1)

    return proxy_host, proxy_port

def handle_client(ip, port, conn, addr, routes):
    """
    Handles an individual client connection by parsing the request,
    determining the target backend, and forwarding the request.
    """
    try:
        raw_data = conn.recv(4096)
        if not raw_data:
            conn.close()
            return
    except socket.error as e:
        print(f"[Proxy] Connection error: {e}")
        conn.close()
        return

    request_text = raw_data.decode(errors='ignore')
    hostname = "localhost:8080"
    for line in request_text.splitlines():
        if line.lower().startswith('host:'):
            hostname = line.split(':', 1)[1].strip()

    print("[Proxy] {} at Host: {}".format(addr, hostname))

    resolved_host, resolved_port = resolve_routing_policy(hostname, routes)
    
    try:
        resolved_port = int(resolved_port)
    except (ValueError, TypeError):
        resolved_port = 2026
    if resolved_host:
        print("[Proxy] Host name {} is forwarded to {}:{}".format(hostname, resolved_host, resolved_port))
        response = forward_request(resolved_host, resolved_port, request_text)        
    else:
        response = (
            "HTTP/1.1 404 Not Found\r\n"
            "Content-Type: text/plain\r\n"
            "Content-Length: 13\r\n"
            "Connection: close\r\n"
            "\r\n"
            "404 Not Found"
        ).encode('utf-8')
    try:
        conn.sendall(response)
    except socket.error as e:
        print(f"[Proxy] Send error: {e}")
    finally:
        conn.close()

def run_proxy(ip, port, routes):
    """
    Starts the proxy server and listens for incoming connections. 

    The process dinds the proxy server to the specified IP and port.
    In each incomping connection, it accepts the connections and
    spawns a new thread for each client using `handle_client`.
 

    :params ip (str): IP address to bind the proxy server.
    :params port (int): port number to listen on.
    :params routes (dict): dictionary mapping hostnames and location.

    """

    proxy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        proxy.bind((ip, port))
        proxy.listen(50)
        print("[Proxy] Listening on IP {} port {}".format(ip,port))
        while True:
            conn, addr = proxy.accept()
            proxy_thread = threading.Thread(
                target=handle_client, 
                args=(ip, port, conn, addr, routes)
            )
            proxy_thread.daemon = True
            proxy_thread.start()
            
    except socket.error as e:
        print("Socket error: {}".format(e))

def create_proxy(ip, port, routes):
    """
    Entry point for launching the proxy server.

    :params ip (str): IP address to bind the proxy server.
    :params port (int): port number to listen on.
    :params routes (dict): dictionary mapping hostnames and location.
    """

    run_proxy(ip, port, routes)
