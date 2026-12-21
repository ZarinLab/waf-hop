"""Read aggregate windows, feed the standalone engine and project a safe view."""
import contextlib
import datetime
import html
import http.client
import http.server
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

STATE = Path("/state")
VIEW = Path("/view/index.html")
ASSET = r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}"
TENANT = str(uuid.UUID(os.environ["TENANT"]))
ROOT = Path("/learning") / TENANT
ASSETS = set(json.loads(os.environ["ASSETS"]))
if not ASSETS or any(not re.fullmatch(ASSET, key) or ".." in key for key in ASSETS):
    raise ValueError("invalid asset list")


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


class Files(http.server.BaseHTTPRequestHandler):
    """The engine has its own attributes. Learning state is strictly read-only."""
    timeout = 5

    def log_message(self, *args):
        pass

    def route(self):
        attr = re.fullmatch(r"/api/svc/([0-9a-f]{40})/attributes[.]data", self.path)
        conf = re.fullmatch(r"/api/[^/]+/([^/]+)/Indicators/Confidence/processed/confidence[.]data", self.path)
        result = b""
        if attr:
            path = STATE / (attr[1] + ".data")
            if self.command == "PUT":
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4 << 20:
                    return self.send_error(400)
                data = self.rfile.read(size)
                if len(data) != size or not isinstance(json.loads(data), dict):
                    return self.send_error(400)
                write(path, data)
            elif path.is_file():
                result = path.read_bytes()
            else:
                return self.send_error(404)
        elif self.command == "GET" and conf and conf[1] in ASSETS:
            path = ROOT / conf[1] / "Indicators/Confidence/processed/confidence.data"
            if not path.is_file() or path.stat().st_size > 8 << 20:
                return self.send_error(404)
            result = path.read_bytes()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Length", str(len(result)))
        self.end_headers()
        self.wfile.write(result)

    do_GET = do_PUT = route


def request(path, payload=None):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", 8181, timeout=10)) as conn:
        conn.request("GET" if payload is None else "POST", "/api/" + path,
                     json.dumps(payload) if payload is not None else None,
                     {"X-Tenant-Id": "local", "Content-Type": "application/json"})
        reply = conn.getresponse()
        data = reply.read(1 << 20)
        if reply.status != 200:
            raise ValueError("local tuning API unavailable")
        return json.loads(data) if data else {}


def ingest(now, cursor):
    changed = False
    latest = {}
    for path in (ROOT / "observer").glob("*.json"):
        if path.is_symlink() or path.stat().st_mtime < now - 1000 or path.stat().st_size > 1 << 20:
            continue
        agent = str(uuid.UUID(path.stem))
        samples = json.loads(path.read_bytes())
        if not isinstance(samples, list) or len(samples) > 15:
            raise ValueError("invalid sample series")
        for stamp, values in samples:
            if type(stamp) is not int or not now - 1000 <= stamp <= now + 10:
                continue
            latest[agent] = max(latest.get(agent, 0), stamp)
            if stamp <= cursor.get(agent, 0):
                continue
            for asset, counts in values.items():
                if asset not in ASSETS:
                    continue
                if (not isinstance(counts, list) or len(counts) != 3 or
                        any(type(c) is not int or not 0 <= c <= 100000000 for c in counts)
                        or sum(counts[1:]) > counts[0]):
                    raise ValueError("invalid counters")
                event = {
                    "eventTime": datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000"),
                    "eventName": "WAAP telemetry",
                    "eventSource": {"agentId": agent, "assetId": asset},
                    "eventData": dict(logIndex=1, reservedNgenA=counts[0],
                                      reservedNgenI=counts[1], reservedNgenJ=counts[2]),
                }
                request("v1/agents/events", {"tenantId": "local", "log": event})
                changed = True
            cursor[agent] = stamp
    write(STATE / "cursor.json", json.dumps(latest).encode())
    return changed, sum(t >= now - 180 for t in latest.values())


def render(active):
    title = "WAF learning"
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    rows = []
    for asset in sorted(ASSETS):
        stats = request(f"v2/assets/{asset}/statistics")["statistics"]
        fields = [asset, stats["readinessDisplayName"], stats["requestsFromStart"],
                  stats["recommendationDisplayName"], stats["readinessToolTip"]]
        rows.append("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in fields) + "</tr>")
    status = f"{active} active collectors" if active else "Stale · no recent collectors"
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>body{{font:1rem/1.5 system-ui;color:#163349;background:#f4f7f8;margin:5%}}
main{{overflow:auto}}table{{background:white;border-collapse:collapse;text-align:left}}
th,td{{padding:1rem;border-bottom:1px solid #dae3e7}}th{{color:white;background:#14536b}}
td:nth-child(2){{font-weight:bold;color:#13685a}}</style>
<main><h1>{title}</h1><p>{status} · {stamp}</p>
<table><thead><tr><th>Asset</th><th>Stage</th><th>Observed requests</th><th>Advice</th>
<th>Next milestone</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<p>open-appsec standalone tuning · Read only. Counts include inspection probes.
The stage estimates learning progress from local observations. It does not certify protection or change enforcement.</p></main></html>"""
    write(VIEW, page.encode())


def main():
    files = http.server.HTTPServer(("127.0.0.1", 8091), Files)
    threading.Thread(target=files.serve_forever, daemon=True).start()
    cursor = STATE / "cursor.json"
    while True:
        try:
            changed, active = ingest(int(time.time()), json.loads(cursor.read_bytes()) if cursor.exists() else {})
            # The engine creates its event table on first ingestion.
            if changed and not list(STATE.glob("*.data")):
                request("v2/process-table", [{"mgmtId": "*", "intelligenceId": "*"}])
                time.sleep(4)
            render(active)
        except (KeyError, ValueError, OSError, TypeError, http.client.HTTPException):
            print("Local observations unavailable", flush=True)
        time.sleep(30)


if __name__ == "__main__":
    main()
