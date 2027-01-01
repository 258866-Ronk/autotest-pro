"""Dependency-free Mock API server using the standard library."""
import json, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .orders import KeyConflict, Orders

TOK = "mock-token-abc123"


class LocalHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128


class MockAPI:
    def __init__(self, port=0):
        self.orders = Orders()
        self.server = LocalHTTPServer(("127.0.0.1", port), self._handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True
            timeout = 10

            def log_message(self, *args):
                pass

            def _send(self, code, payload):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _json_body(self):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    if not 0 <= n <= 1048576 or self.headers.get("Transfer-Encoding"):
                        raise ValueError
                    return json.loads(self.rfile.read(n) or b"{}")
                except (ValueError, OSError):
                    self.close_connection = True
                    return {}

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/health":
                    return self._send(200, {"status": "UP"})
                if path == "/api/products":
                    return self._send(200, {"data": [{"id": 1, "name": "keyboard", "price": 199},
                                                      {"id": 2, "name": "mouse", "price": 99}]})
                if path.startswith("/api/orders/"):
                    oid = path.rsplit("/", 1)[-1]
                    order = outer.orders.get(oid)
                    return self._send(200, {"data": order}) if order else self._send(404, {"msg": "not found"})
                return self._send(404, {"msg": "not found"})

            def do_POST(self):
                path = urlparse(self.path).path
                body = self._json_body()
                if path == "/api/login":
                    if body.get("username") and body.get("password"):
                        return self._send(200, {"data": {"token": TOK, "user": body["username"]}})
                    return self._send(400, {"msg": "missing credentials"})
                if path == "/api/orders":
                    if self.headers.get("Authorization") != "Bearer " + TOK:
                        return self._send(401, {"msg": "unauthorized"})
                    amount = body.get("amount") if isinstance(body, dict) else None
                    if type(amount) is not int or not 1 <= amount <= 10000:
                        return self._send(400, {"msg": "invalid amount"})
                    keys = self.headers.get_all("Idempotency-Key", [])
                    if keys and (len(keys) != 1 or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", keys[0])):
                        return self._send(400, {"msg": "invalid idempotency key"})
                    try:
                        order = outer.orders.add(amount, keys[0] if keys else None)
                    except KeyConflict:
                        return self._send(409, {"msg": "key reused with different amount"})
                    return self._send(200, {"data": order})
                return self._send(404, {"msg": "not found"})

        return Handler

    @property
    def port(self):
        return self.server.server_address[1]

    @property
    def base_url(self):
        return "http://127.0.0.1:%d" % self.port

    def start(self):
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.orders.close()
