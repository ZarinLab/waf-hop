"""Tiny TLS object fixture for the disposable cluster, no real credentials."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import ssl


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def respond(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def object_path(self):
        if not re.fullmatch(r"/example-history/(_manifests/waf-learning/east/[0-9TZ]+\.json|east/[0-9TZ]+/waf-learning\.tar\.gz\.age)", self.path):
            raise ValueError("unexpected object")
        if not self.headers.get("Authorization", "").startswith("AWS4-HMAC-SHA256 "):
            raise ValueError("expected signed request")
        return Path("/tmp") / self.path.lstrip("/")

    def do_PUT(self):
        path = self.object_path()
        if self.headers.get("If-None-Match") != "*" or path.exists():
            return self.respond(412)
        if self.headers.get("Transfer-Encoding") == "chunked":
            data = bytearray()
            while True:
                size = int(self.rfile.readline(256).split(b";")[0], 16)
                if not size:
                    while self.rfile.readline(1024).strip():
                        continue
                    break
                data += self.rfile.read(size)
                self.rfile.read(2)
        else:
            data = self.rfile.read(int(self.headers["Content-Length"]))
        if "aws-chunked" in self.headers.get("Content-Encoding", ""):
            decoded = bytearray()
            while data:
                head, data = data.split(b"\r\n", 1)
                count = int(head.split(b";")[0], 16)
                if count == 0:
                    break
                decoded += data[:count]
                data = data[count + 2:]
            data = decoded
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.respond(200)

    def do_GET(self):
        path = self.object_path()
        if path.exists():
            self.respond(200, path.read_bytes())
        else:
            self.respond(404)


ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain("/tls/tls.crt", "/tls/tls.key")
server = HTTPServer(("", 9443), Handler)
server.socket = ctx.wrap_socket(server.socket, server_side=True)
server.serve_forever()
