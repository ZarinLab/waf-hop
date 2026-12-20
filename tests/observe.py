"""Run inside an isolated Linux network namespace. Record counts, never payloads."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import ipaddress
import json
from pathlib import Path
import socket
import struct
import threading
import time

hits = []


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        hits.append(self.path[:32])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"gateway-ok")


def observe():
    counts = dict(packets=0, dns=0, external=0, https=0)
    while not Path("/tmp/routes").exists():
        time.sleep(0.1)
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as capture:
        # Leave room for bursts while the host schedules the observer.
        capture.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        capture.settimeout(0.1)
        # Confirm that attempted connections are visible before starting the workloads.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as canary:
            canary.sendto(b"test", ("192.0.2.1", 53))
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as canary:
            canary.sendto(b"test", ("2001:db8::1", 443))
        while True:
            try:
                frame = capture.recv(65536)
            except TimeoutError:
                ready = Path("/tmp/ready")
                if not ready.exists():
                    if not (counts["dns"] and counts["https"] and counts["external"] >= 2):
                        raise RuntimeError("packet capture self-test failed")
                    counts = dict.fromkeys(counts, 0)
                    ready.touch()
                if Path("/tmp/finish").exists():
                    # Linux SOL_PACKET / PACKET_STATISTICS returns packets and drops.
                    _, drops = struct.unpack("II", capture.getsockopt(263, 6, 8))
                    print(json.dumps(dict(counts, hits=hits, drops=drops)))
                    return
                continue
            ip = frame[14:]
            if frame[12:14] == b"\x08\x00":
                addr, proto, offset = ip[16:20], ip[9], 4 * (ip[0] & 15)
            elif frame[12:14] == b"\x86\xdd":
                addr, proto, offset = ip[24:40], ip[6], 40
            else:
                continue
            counts["packets"] += 1
            if Path("/tmp/local-test").exists() and proto == 6 and len(ip) >= offset + 4:
                # Only the two in-namespace mTLS fixtures are additional destinations.
                # DNS, HTTPS on 443 and all off-namespace traffic remain forbidden.
                if str(ipaddress.ip_address(addr)) in ("10.0.0.43", "10.0.0.44") and 8443 in struct.unpack_from("!HH", ip, offset):
                    continue
            if not ipaddress.ip_address(addr).is_loopback:
                counts["external"] += 1
            if proto in (6, 17):
                port, = struct.unpack_from("!H", ip, offset + 2)
                counts["dns"] += port == 53
                counts["https"] += port == 443


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 80), Gateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    observe()
