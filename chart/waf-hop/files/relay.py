"""Loopback-only adapter for the agent's local file and merge clients."""
import contextlib
import hmac
import http.client
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import ssl
import threading
from urllib.parse import unquote, urlsplit
import uuid

CONFIG = Path("/opt/hop/peers.json")
CERTS = Path("/opt/learning")
BEARER = Path("/etc/cp/data/data3.a")
LISTEN = ("127.0.0.2", 80)
MAX = 8 << 20


def config():
    values = json.loads(CONFIG.read_text())
    values["agent"] = Path("/opt/pod/uid").read_text().strip()
    for key in ("tenant", "agent"):
        if str(uuid.UUID(values[key])) != values[key]:
            raise ValueError("invalid learning identity")
    for role in ("storage", "merger"):
        ip, name = values[role]
        if not ip:
            # Services precede Deployments in the same Helm release. No DNS.
            variable = name.split(".")[0].upper().replace("-", "_") + "_SERVICE_HOST"
            ip = os.environ[variable]
            values[role][0] = ip
        if not any(ipaddress.IPv4Address(ip) in ipaddress.ip_network(net)
                   for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
            raise ValueError("private learning service required")
        if not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.svc", name):
            raise ValueError("invalid peer name")
    return values


def destination(method, target):
    uri = urlsplit(target)
    if (not target.startswith("/api/") or uri.netloc or uri.scheme or uri.fragment
            or re.search(r"\\|\.\.|%|[\x00-\x1f]", unquote(uri.path))):
        return None
    if method == "POST" and target == "/api/sync":
        return "merger"
    if method in ("GET", "PUT"):
        return "storage"
    return None


class Peer(http.client.HTTPSConnection):
    def __init__(self, endpoint):
        self.address, name = endpoint
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_verify_locations(cafile=str(CERTS / "ca.crt"))
        ctx.load_cert_chain(CERTS / "tls.crt", CERTS / "tls.key")
        super().__init__(name, 8443, timeout=8, context=ctx)

    def connect(self):
        with socket.create_connection((self.address, self.port), timeout=self.timeout) as raw:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


class Relay(http.server.ThreadingHTTPServer):
    slots = threading.BoundedSemaphore(24)
    request_queue_size = 64

    def server_bind(self):
        # HTTPServer looks up a reverse DNS name even for a literal bind address.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def process_request(self, request, address):
        self.slots.acquire()
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, request, address):
        print("learning request failed", flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass

    def route(self):
        auth = self.headers.get_all("Authorization", [])
        if (self.client_address[0] != "127.0.0.1" or len(auth) != 1
                or not hmac.compare_digest(auth[0].encode(), self.server.expected_header)):
            self.send_error(401)
            return
        role = destination(self.command, self.path)
        sizes = self.headers.get_all("Content-Length", ["0"])
        if (not role or "Transfer-Encoding" in self.headers or len(sizes) != 1
                or not re.fullmatch("[0-9]{1,8}", sizes[0]) or int(sizes[0]) > MAX):
            self.send_error(403)
            return
        size = int(sizes[0])
        payload = self.rfile.read(size) if size else None
        if size and len(payload) != size:
            self.send_error(400)
            return
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() in ("content-type", "content-encoding", "accept", "x-agent-id", "x-tenant-id")}
        with contextlib.closing(Peer(self.server.peers[role])) as peer:
            peer.request(self.command, self.path, payload, headers)
            response = peer.getresponse()
            data = response.read(MAX + 1)
            if len(data) > MAX or 300 <= response.status < 400:
                self.send_error(502)
                return
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() in ("content-type", "content-encoding", "last-modified", "etag"):
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    do_GET = do_PUT = do_POST = route


def serve():
    peers = config()
    # Allow time for a volume to attach and the initial certificates to issue.
    import time
    deadline = time.monotonic() + 180
    for role in ("storage", "merger"):
        while True:
            try:
                with contextlib.closing(Peer(peers[role])) as peer:
                    peer.connect()
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(2)
    with Relay(LISTEN, Handler) as server:
        server.peers = peers
        nonce = secrets.token_hex(32)
        server.expected_header = ("Bearer " + nonce).encode()
        tmp = BEARER.with_suffix(".new")
        tmp.unlink(missing_ok=True)
        with tmp.open("x") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(nonce)
        tmp.replace(BEARER)
        Path("/tmp/relay-ready").touch()
        if Path("/opt/observer/collect.py").is_file():
            import sys
            sys.path.insert(0, "/opt/observer")
            import collect
            collect.start(lambda: Peer(peers["storage"]), peers["tenant"], peers["agent"], 1)
        server.serve_forever()


if __name__ == "__main__":
    try:
        serve()
    except Exception:
        raise SystemExit("learning relay startup failed")
