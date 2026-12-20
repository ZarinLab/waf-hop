"""Disposable mTLS endpoints for the isolated startup test."""
import http.server
from pathlib import Path
import socketserver
import ssl
import threading


class Fixture(http.server.ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer looks up a reverse DNS name even for a literal bind address.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self):
        if "Authorization" in self.headers:
            Path("/tmp/leaked").touch()
            self.send_error(403)
            return
        if self.path == "/api/fixture":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_error(404)

    do_GET = do_PUT = do_POST = reply


ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
ctx.load_cert_chain("/test/tls.crt", "/test/tls.key")
ctx.load_verify_locations("/test/ca.crt")
ctx.verify_mode = ssl.CERT_REQUIRED
for addr in ("10.0.0.43", "10.0.0.44"):
    server = Fixture((addr, 8443), Handler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
Path("/tmp/test-peers").touch()
threading.Event().wait()
