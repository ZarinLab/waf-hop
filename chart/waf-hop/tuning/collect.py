"""Loopback samples only. Never forward metric labels or raw request data."""
import collections
import contextlib
import http.client
import json
import re
import threading
import time
import uuid


def sample(workers):
    counts = collections.defaultdict(lambda: [0, 0, 0])
    for port in range(12000, 12000 + workers):
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
            conn.request("GET", "/service-metrics")
            reply = conn.getresponse()
            if reply.status != 200:
                raise ValueError("worker unavailable")
            metrics = json.loads(reply.read(4 << 20))["metrics"]
        for metric in metrics:
            match = re.fullmatch(r"reservedNgen([AIJ])_WAAP telemetry", metric["unique_name"])
            if not match:
                continue
            asset = re.search(r'(?:^|[,{])assetId="([a-zA-Z0-9][a-zA-Z0-9_.-]{0,252})"[,}]', metric["labels"])
            if asset:
                counts[asset[1]]["AIJ".index(match[1])] += int(float(metric["value"]))
    return {asset: value for asset, value in counts.items() if value[0] > 0}


def send(peer, tenant, agent, recent):
    tenant = str(uuid.UUID(tenant))
    path = f"/api/{tenant}/observer/{uuid.UUID(agent)}.json"
    with contextlib.closing(peer()) as conn:
        conn.request("PUT", path, json.dumps(list(recent)), {
            "Content-Type": "application/json", "X-Tenant-Id": tenant,
        })
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError("storage refused counters")
        reply.read(4096)


def publish(peer, tenant, agent, workers):
    recent = collections.deque(maxlen=15)
    while True:
        time.sleep(60)
        try:
            recent.append([int(time.time()), sample(workers)])
            send(peer, tenant, agent, recent)
        except (ValueError, KeyError, OSError, TypeError, http.client.HTTPException):
            print("Learning counters unavailable", flush=True)


def start(*args):
    threading.Thread(target=publish, args=args, daemon=True).start()
