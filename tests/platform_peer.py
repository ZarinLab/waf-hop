"""Run inside the disposable WAF agent only. Exercise the real mTLS relay."""
import gzip
import http.client
import json
import os
import socket
import ssl
from pathlib import Path
import time

peers = json.loads(Path("/opt/hop/peers.json").read_text())
tenant = peers["tenant"]
headers = {"Authorization": "Bearer " + Path("/etc/cp/data/data3.a").read_text(),
           "Content-Type": "application/json", "X-Tenant-Id": tenant}


def request(method, path, payload=None, expected=(200,)):
    conn = http.client.HTTPConnection("127.0.0.2", 80, timeout=12)
    try:
        conn.request(method, path, None if payload is None else json.dumps(payload), headers)
        response = conn.getresponse()
        data = response.read()
        if response.status not in expected:
            raise RuntimeError(f"unexpected {method} status {response.status}")
        if data.startswith(b"\x1f\x8b"):
            data = gzip.decompress(data)
        return data if response.status == 200 else None
    finally:
        conn.close()


def check_identity_required(role):
    _, name = peers[role]
    address = os.environ[name.split(".")[0].upper().replace("-", "_") + "_SERVICE_HOST"]
    # Trust the server, deliberately omit the client chain.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_verify_locations(cafile="/opt/learning/ca.crt")
    with socket.create_connection((address, 8443), timeout=5) as raw:
        with ctx.wrap_socket(raw, server_hostname=name) as sock:
            sock.sendall(b"GET /api/ HTTP/1.1\r\nHost: fixture\r\nConnection: close\r\n\r\n")
            if sock.recv(128).split()[1] != b"400":
                raise RuntimeError("missing client certificate was not rejected")


for role in ("merger", "storage"):
    check_identity_required(role)
request("GET", "/api/another/tenant", expected=(403,))
request("GET", f"/api/?list-type=2&prefix=another/", expected=(403,))
request("POST", "/api/admin", {}, (403,))
# Two sources and one window, with enough unique observations for both streams.
base = f"/api/{tenant}/Any"
window = "window_10_1"
for stream in ("Type", "Indicators"):
    request("PUT", f"{base}/{stream}/Confidence/remote/confidence.data",
            {"version": 1, "confidence_set": [], "confidence_levels": [
                {"key": "field", "value": [{"key": "value", "value": 10.0}]}]})
for index in range(2):
    sources = [f"source-{index}-{n}" for n in range(6)]
    row = {"totalSources": sources, "indicators": {"value": sources}, "types": {"value": sources}}
    request("PUT", f"{base}/CentralizedData/{window}/{index}/data.data",
            {"unifiedIndicators": {"trustedSources": [], "logger": {"field": row}}})
request("POST", "/api/sync", {"assetId": "Any", "windowId": window, "type": "CentralizedData"})
for stream in ("Type", "Indicators"):
    for _ in range(40):
        data = request("GET", f"{base}/{stream}/Confidence/remote/confidence.data")
        if any(item["value"] > 10 for row in json.loads(data)["confidence_levels"]
               if row["key"] == "field" for item in row["value"] if item["key"] == "value"):
            break
        time.sleep(0.5)
    else:
        raise RuntimeError(f"{stream} did not advance")
print("Verified tenant isolation and both merged learning streams.")
