"""Check fresh local decisions. No request or event contents leave this process."""
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import time

STATE = Path("/state")
HOST = os.environ["HOP_HOST"]
BLOCK = "/__hop_block.txt"
ALLOW = "/__hop_allow.txt"


def request(path, source):
    context = ssl.create_default_context()
    if Path("/opt/hop/ca.crt").is_file():
        context.load_verify_locations("/opt/hop/ca.crt")
    with socket.create_connection(("127.0.0.1", 8443), 3, (source, 0)) as raw:
        with context.wrap_socket(raw, server_hostname=HOST) as conn:
            conn.sendall(f"GET {path} HTTP/1.1\r\nHost: {HOST}\r\nConnection: close\r\n\r\n".encode("ascii"))
            response = http.client.HTTPResponse(conn)
            response.begin()
            return response.status, response.read(20)


def accepted(line, source):
    expected = dict(sourceIP=source, httpHostName=HOST, httpMethod="GET",
                    httpUriPath=BLOCK, securityAction="Prevent")
    try:
        event = json.loads(line)["eventData"]
    except (KeyError, ValueError, TypeError, RecursionError):
        return False
    return isinstance(event, dict) and all(event.get(k) == v for k, v in expected.items())


def logs():
    return Path("/var/log/nano_agent").glob("cp-nano-http-transaction-handler.log*")


def sample():
    source = "127." + ".".join(str(secrets.randbelow(254) + 1) for _ in range(3))
    offsets = {}
    for path in logs():
        st = path.stat()
        offsets[st.st_ino] = st.st_size
    if request(BLOCK, source)[0] != 403:
        return False
    until = time.monotonic() + 6
    while time.monotonic() < until:
        for path in logs():
            with path.open("rb") as reader:
                st = os.fstat(reader.fileno())
                reader.seek(max(0, offsets.get(st.st_ino, 0), st.st_size - 524288))
                for row in reader.read(524288).splitlines():
                    if source.encode() in row and accepted(row, source):
                        return request(ALLOW, source) == (200, b"ok")
        time.sleep(0.25)
    return False


def fresh(receipt, generation, now_ms):
    try:
        token, stamp = receipt.read_text().strip().split(" ")
        if token != generation or not stamp.isascii() or not stamp.isdecimal():
            return False
        return 0 <= now_ms - int(stamp) < 75_000
    except (FileNotFoundError, ValueError):
        return False


def check():
    generation = (STATE / "generation").read_text().strip()
    if not generation:
        return False
    if os.environ.get("HOP_OFFLINE") == "true":
        from offline import installed
        if not installed():
            return False
    else:
        status = subprocess.check_output(["open-appsec-ctl", "-s"], timeout=12,
                                         stderr=subprocess.DEVNULL)
        if b"Policy load status: Success" not in status:
            return False
    policy = json.loads(Path("/etc/cp/conf/waap/waap.policy").read_bytes())
    rules = policy["WAAP"]["WebApplicationSecurity"]
    if len(rules) != 1 or rules[0].get("webAttackMitigationMode") != "Prevent":
        return False
    receipt = STATE / "verified"
    warm = fresh(receipt, generation, time.time_ns() // 1_000_000)
    for n in range(1 if warm else 3):
        if n:
            time.sleep(2)
        if not sample() or (STATE / "generation").read_text().strip() != generation:
            return False
    # A renewal that crossed expiry cannot reopen admission on one sample.
    now_ms = time.time_ns() // 1_000_000
    if warm and not fresh(receipt, generation, now_ms):
        return False
    tmp = STATE / "pending"
    tmp.write_text(f"{generation} {now_ms}\n")
    tmp.chmod(0o644)
    tmp.replace(receipt)
    return True


def verify():
    ok = False
    try:
        ok = check()
    except (ImportError, OSError, ValueError, TypeError, KeyError, IndexError,
            subprocess.SubprocessError, http.client.HTTPException):
        pass
    finally:
        if not ok:
            (STATE / "verified").unlink(missing_ok=True)
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if verify() else 1)
