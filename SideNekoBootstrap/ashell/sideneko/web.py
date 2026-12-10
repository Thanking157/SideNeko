"""Serve the installer on a-Shell's private loopback URL."""
import json
import pkgutil
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import app as app_mod
from .log import line as log, summary

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "img-src 'self'; media-src blob: mediastream:; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")
HEAD_WAIT = 15
BODY_WAIT = 15
ASSETS = {
    "/": ("web.html", "text/html; charset=utf-8"),
    "/assets/SideNeko.png": ("assets/SideNeko.png", "image/png"),
    "/installer.css": ("installer.css", "text/css"),
    "/installer.js": ("installer.js", "text/javascript"),
}

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        # a-Shell's browser drops a request it no longer needs (a poll cut
        # short when a-Shell goes to the background): no traceback for that.
        import sys
        e = sys.exc_info()[1]
        if not isinstance(e, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout,
                              TimeoutError)):
            log("web: %s" % e)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    timeout = HEAD_WAIT

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body=b"", kind="text/plain", cache="no-store", extra=()):
        body = body.encode() if isinstance(body, str) else body
        try:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout, TimeoutError):
            pass

    def _json(self, value):
        self._send(200, json.dumps(value), "application/json")

    def _ours(self):
        port = self.server.web.port
        return ("127.0.0.1:%d" % port, "localhost:%d" % port)

    def _route(self):
        """(route, query) for a request with the page's key, else None (and
        the answer sent)."""
        web = self.server.web
        if (self.headers.get("Host") or "") not in self._ours():
            self._send(403)
            return None
        rest = self.path.lstrip("/")
        key, slash, route = rest.partition("/")
        if key != web.key:
            self._send(404)
            return None
        if not slash:
            # The page's address without its last '/': the page's own
            # addresses are relative to it.
            self._send(301, extra=[("Location", "/%s/" % web.key)])
            return None
        route, _, query = ("/" + route).partition("?")
        return route, query

    def _body(self, most):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = most + 1
        if not 0 <= n <= most:
            self._send(413)
            return None
        self.connection.settimeout(BODY_WAIT)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        target = self._route()
        if target is None:
            return
        route, _ = target
        app = self.server.web.app
        if route in ASSETS:
            name, mime = ASSETS[route]
            return self._send(200, pkgutil.get_data(__package__, name), mime)
        if route == "/api/state":
            return self._json(app.snapshot())
        if route == "/api/diagnostics":
            return self._send(200, summary(), "text/plain; charset=utf-8")
        if route == "/api/ping":
            return self._json({"sideneko": True})
        self._send(404)

    def do_POST(self):
        target = self._route()
        if target is None:
            return
        if self.headers.get("Origin") not in ("http://" + host for host in self._ours()):
            return self._send(403)
        if target[0] != "/api/action":
            return self._send(404)
        if self.headers.get_content_type() != "application/json":
            return self._send(415)
        data = self._body(16 << 10)
        if data is None:
            return
        try:
            request = json.loads(data)
        except ValueError:
            return self._send(400)
        if not isinstance(request, dict):
            return self._send(400)
        self._json(action(self.server.web.app, request))


def action(app, request):
    name = request.get("action")
    try:
        if name == "install":
            app.start_install()
        elif name == "install-mobile":
            app.start_install(mobile_data=True)
        elif name == "check":
            app.check_network()
        elif name == "cancel":
            app.cancel_install()
        elif name == "answer" and type(request.get("id")) is int:
            return {"ok": app.answer(request["id"], request.get("value"))}
        else:
            return {"ok": False, "message": "無法辨識這項安裝操作。"}
    except app_mod.Failure as error:
        return {"ok": False, "message": str(error)}
    return {"ok": True}


class Web:
    """The page's server at 127.0.0.1:`port`, under `key`."""

    every, late = 3, 8      # watch: seconds between checks; a check this late means a-Shell was stopped

    def __init__(self, app, port, key):
        self.app, self.port, self.key = app, port, key
        self.server = None
        self.stopped = threading.Event()

    def start(self):
        """Raises OSError when the port can't be taken."""
        self.server = Server(("127.0.0.1", self.port), Handler)
        self.server.web = self
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True,
                         name="web").start()

    def stop(self):
        self.stopped.set()
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()

    def answers(self):
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=3) as s:
                s.sendall(("GET /%s/api/ping HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n" % (self.key, self.port)).encode())
                return s.recv(16).startswith(b"HTTP/1.0 200")
        except OSError:
            return False

    def watch(self):
        """Asks its own address every 3 s; two misses in a row make the
        listener again (iOS takes a suspended app's sockets). Gaps from a
        stopped a-Shell don't count."""
        misses, last = 0, time.time()
        while not self.stopped.wait(self.every):
            if time.time() - last > self.late:
                misses = 0          # late by far: a-Shell was stopped; judge from now on
            answered = self.answers()
            last = time.time()      # after the check: one that hung is not a gap
            if answered:
                misses = 0
                continue
            misses += 1
            log("web: the page's address didn't answer (%d)" % misses)
            if misses >= 2:
                log("web: making the page's listener again")
                try:
                    self.server.shutdown()
                    self.server.server_close()
                except OSError:
                    pass
                for _ in range(20):
                    try:
                        self.start()
                        break
                    except OSError:
                        time.sleep(0.5)
                misses = 0
