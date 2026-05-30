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
deamon.asynaprous
~~~~~~~~~~~~~~~~~

This module provides a AsynapRous object to deploy RESTful url web app with routing
"""

from .backend import create_backend
import inspect


class AsynapRous:
    """The fully mutable :class:`AsynapRous <AsynapRous>` object, which is a lightweight,
    mutable web application router for deploying RESTful URL endpoints.

    Usage::
      >>> import daemon.asynaprous
      >>> app = AsynapRous()
      >>> @app.route('/login', methods=['POST'])
      >>> def login(headers="guest", body="anonymous"):
      >>>     return {'message': 'Logged in'}

      >>> @app.route('/hello', methods=['GET'])
      >>> def hello(headers, body):
      >>>     return {'message': 'Hello, world!'}

      >>> app.run()
    """

    def __init__(self):
        """
        Initialize a new AsynapRous instance.

        Sets up an empty route registry and prepares placeholders for IP and port.
        """
        self.routes = {}
        self.ip = None
        self.port = None

    def prepare_address(self, ip, port):
        """
        Configure the IP address and port for the backend server.

        :param ip (str): The IP address to bind the server.
        :param port (str): The port number to listen on.
        """
        self.ip = ip
        self.port = port

    def route(self, path, methods=['GET']):
        """
        Decorator to register a route handler for a specific path and HTTP methods.

        Route handlers must be plain (synchronous) functions — async def is not
        supported since asyncio has been removed from this framework.

        :param path (str): The URL path to route.
        :param methods (list): A list of HTTP methods (e.g., ['GET', 'POST']) to bind.
        :rtype: function
        """
        def decorator(func):
            # Warn if developer accidentally marks a handler as async
            if inspect.iscoroutinefunction(func):
                print(
                    "[AsynapRous] WARNING: handler '{}' is defined as async def. "
                    "asyncio is not used in this framework — the handler will be "
                    "called synchronously. Remove 'async' from the definition.".format(
                        func.__name__
                    )
                )

            for method in methods:
                self.routes[(method.upper(), path)] = func

            # Attach route metadata to the function for introspection / logging
            func._route_path = path
            func._route_methods = methods

            def wrapper(*args, **kwargs):
                print("[AsynapRous] calling handler [{}] {}".format(methods, path))
                return func(*args, **kwargs)

            wrapper._route_path = path
            wrapper._route_methods = methods
            return wrapper

        return decorator

    def run(self):
        """
        Start the backend server and begin handling requests.

        :raise: Error if IP or port has not been configured via prepare_address().
        """
        if not self.ip or not self.port:
            print("[AsynapRous] ERROR: call app.prepare_address(ip, port) before app.run()")
            return

        create_backend(self.ip, self.port, self.routes)