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
daemon.request
~~~~~~~~~~~~~~~~~

This module provides a Request object to manage and persist 
request settings (cookies, auth, proxies).
"""
from .dictionary import CaseInsensitiveDict

class Request():
    """The fully mutable "class" `Request <Request>` object,
    containing the exact bytes that will be sent to the server.

    Instances are generated from a "class" `Request <Request>` object, and
    should not be instantiated manually; doing so may produce undesirable
    effects.

    Usage::

      >>> import deamon.request
      >>> req = request.Request()
      ## Incoming message obtain aka. incoming_msg
      >>> r = req.prepare(incoming_msg)
      >>> r
      <Request>
    """
    __attrs__ = [
        "method",
        "url",
        "headers",
        "body",
        "_raw_headers",
        "_raw_body",
        "reason",
        "cookies",
        "body",
        "routes",
        "hook",
    ]

    def __init__(self):
        #: HTTP verb to send to the server.
        self.method = None
        #: HTTP URL to send the request to.
        self.url = None
        #: dictionary of HTTP headers.
        self.headers = None
        #: HTTP path
        self.path = None        
        # The cookies set used to create Cookie header
        self.cookies = None
        #: request body to send to the server.
        self.body = None
        # The raw header
        self._raw_headers = None
        #: The raw body
        self._raw_body = None
        #: Routes
        self.routes = {}
        #: Hook point for routed mapped-path
        self.hook = None

    def extract_request_line(self, request):
        try:
            lines = request.splitlines()
            first_line = lines[0]
            method, path, version = first_line.split()

            if path == '/':
                path = '/index.html'
        except Exception:
            return None, None

        return method, path, version
             
    def prepare_headers(self, request):
        """Prepares the given HTTP headers."""
        lines = request.split('\r\n')
        headers = {}
        for line in lines[1:]:
            if ': ' in line:
                key, val = line.split(': ', 1)
                headers[key.lower()] = val
        return headers

    def fetch_headers_body(self, request):
        """Prepares the given HTTP headers."""
        parts = request.split("\r\n\r\n", 1)

        _headers = parts[0]
        _body = parts[1] if len(parts) > 1 else ""
        return _headers, _body

    def prepare(self, request, routes=None):
        """Prepares the entire request with the given parameters."""
        print("[Request] prepare request missg {}".format(request))

        self._raw_headers, self._raw_body = self.fetch_headers_body(request)
        self.body = self._raw_body
        self.method, self.path, self.version = self.extract_request_line(self._raw_headers)

        self.full_path = self.path  
        if self.path and "?" in self.path:
            self.path = self.path.split("?", 1)[0]

        print("[Request] {} path {} version {}".format(self.method, self.path, self.version))

        # Parse Headers
        self.headers = CaseInsensitiveDict(self.prepare_headers(self._raw_headers))

        # Quản lý webapp hook 
        if routes and routes != {}:
                self.routes = routes
                print("[Request] Routing METHOD {} path {}".format(self.method, self.path))
                self.hook = routes.get((self.method, self.path))
            
        # Xử lý Cookie 
        cookie_header = self.headers.get('cookie', '')
        if cookie_header:
            self.prepare_cookies(cookie_header)
        return self

    def prepare_body(self, data, files=None, json=None):
        body = ""
        if json is not None:
            import json as json_lib
            body = json_lib.dumps(json)
            if self.headers:
                self.headers['Content-Type'] = 'application/json'
        elif data:
            body = data
        self.body = body
        self.prepare_content_length(self.body)
        
        return


    def prepare_content_length(self, body):
        """Tính toán và gán độ dài của phần Body vào Header"""
        if body:
            self.headers["Content-Length"] = str(len(body))
        else:
            self.headers["Content-Length"] = "0"


    def prepare_auth(self, auth, url=""):
        """Hiện thực HTTP Basic Authentication."""
        if auth and isinstance(auth, tuple) and len(auth) == 2:
            import base64
            username, password = auth
            auth_str = f"{username}:{password}"
            encoded_auth = base64.b64encode(auth_str.encode('utf-8')).decode('utf-8')
            if self.headers is not None:
                self.headers["Authorization"] = f"Basic {encoded_auth}"
        return

    def prepare_cookies(self, cookies):
        """Bóc tách chuỗi Cookie thành dictionary {key: value}"""
        self.headers["Cookie"] = cookies 
        cookie_dict = {}
        parts = cookies.split(';')
        for part in parts:
            if '=' in part:
                k, v = part.strip().split('=', 1)
                cookie_dict[k] = v

        self.cookies = cookie_dict
