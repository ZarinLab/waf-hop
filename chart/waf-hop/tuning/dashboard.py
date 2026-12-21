"""Only the authenticated gateway can reach this static view."""
import hashlib
import hmac
import http.server
import os
from pathlib import Path
import time

PAGE = Path("/view/index.html")


class Dashboard(http.server.BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_GET(self):
        emails = self.headers.get_all("X-GW-Email", [])
        subs = self.headers.get_all("X-GW-Sub", [])
        if (len(subs) != 1 or not subs[0].strip() or len(emails) != 1 or
                not hmac.compare_digest(hashlib.sha256(emails[0].lower().encode()).hexdigest(),
                                        os.environ["VIEWER_SHA256"])):
            return self.send_error(403)
        if self.path not in ("/waf-learning", "/waf-learning/"):
            return self.send_error(404)
        if not PAGE.exists() or time.time() - PAGE.stat().st_mtime > 150:
            return self.send_error(503)
        data = PAGE.read_bytes()
        self.send_response(200)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    http.server.HTTPServer(("", 9111), Dashboard).serve_forever()
