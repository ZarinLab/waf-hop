#!/usr/bin/env python3
"""Encrypted, point-in-time SmartSync history. Never modifies a running store."""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit

LIMIT = 64 << 20
MEMBER = 8 << 20
STAMP = "%Y%m%dT%H%M%SZ"
STREAMS = {"Type", "Indicators"}


class Invalid(ValueError):
    pass


def require(ok, msg):
    if not ok:
        raise Invalid(msg)


def scope(site, stamp):
    require(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", site), "invalid site")
    require(dt.datetime.strptime(stamp, STAMP).strftime(STAMP) == stamp, "invalid UTC timestamp")
    return (f"_manifests/waf-learning/{site}/{stamp}.json",
            f"{site}/{stamp}/waf-learning.tar.gz.age")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(args, data=b""):
    program, *arguments = args
    if program == "age":
        proc = subprocess.run(["age", *arguments], input=data, capture_output=True, timeout=90)
    elif program == "aws":
        proc = subprocess.run(["aws", *arguments], input=data, capture_output=True, timeout=90)
    else:
        raise Invalid("unexpected command")
    require(proc.returncode == 0, "command failed: " + args[0])
    return proc.stdout


class Store:
    def __init__(self, uri):
        self.bucket = uri.removeprefix("s3://") if uri.startswith("s3://") else None
        if self.bucket is not None:
            require(re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", self.bucket),
                    "use s3://bucket without a path")
            for key in ("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_S3"):
                if os.getenv(key):
                    require(urlsplit(os.environ[key]).scheme == "https", "S3 requires HTTPS")
        else:
            self.root = Path(uri).resolve(strict=True)
            require(self.root.is_dir(), "history directory required")

    def aws(self, operation, *args):
        return run(["aws", "--no-cli-pager", "s3api", operation, "--bucket", self.bucket, *args])

    def path(self, key):
        path = self.root / key
        require(path.resolve() == path and path.is_relative_to(self.root), "unsafe history path")
        return path

    def history(self, site):
        scope(site, "20000101T000000Z")
        prefix = f"_manifests/waf-learning/{site}/"
        if self.bucket:
            keys = json.loads(self.aws("list-objects-v2", "--prefix", prefix, "--output", "json",
                                       "--query", "Contents[].Key")) or []
        else:
            keys = [prefix + p.name for p in self.path(prefix).glob("*.json")]
        stamps = []
        for key in keys:
            stamp = key.removeprefix(prefix).removesuffix(".json")
            require(scope(site, stamp)[0] == key, "invalid history key")
            stamps.append(stamp)
        return sorted(stamps, reverse=True)

    def get(self, key, limit):
        if self.bucket:
            with tempfile.TemporaryDirectory() as d:
                path = Path(d) / "object"
                self.aws("get-object", "--key", key, "--range", f"bytes=0-{limit}", str(path))
                return read(path, limit)
        return read(self.path(key), limit)

    def put(self, key, data):
        if self.bucket:
            with tempfile.TemporaryDirectory() as d:
                path = Path(d) / "object"
                path.write_bytes(data)
                self.aws("put-object", "--key", key, "--body", str(path), "--if-none-match", "*")
        else:
            path = self.path(key)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(data)
        require(self.get(key, len(data)) == data, "history readback mismatch")


def read(path, limit):
    require(stat.S_ISREG(path.lstat().st_mode), "regular file required")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    require(0 < len(data) <= limit, "invalid object size")
    return data


def expand(data, limit):
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
        out = f.read(limit + 1)
    require(0 < len(out) <= limit, "expanded size exceeded")
    return out


def durable(parts):
    return len(parts) >= 2 and (parts[-1] == "attributes.data" or
                                bool({"remote", "processed", "tuning"} & set(parts[1:-1])))


def validate(files):
    require(0 < len(files) <= 4096, "invalid file count")
    tenants, streams = set(), set()
    left = LIMIT
    for name, data in files.items():
        parts = name.split("/")
        require(len(parts) <= 16 and all(re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.:-]{0,199}", p)
                and not p.startswith("window_") for p in parts) and durable(parts), "invalid learning path")
        tenants.add(parts[0])
        require(0 < len(data) <= MEMBER, "invalid member size")
        body = expand(data, min(left, MEMBER)) if data.startswith(b"\x1f\x8b") else data
        left -= len(body)
        require(left >= 0, "expanded state too large")
        if parts[-3:] == ["Confidence", "remote", "confidence.data"]:
            require(len(parts) == 6 and parts[2] in STREAMS, "unknown confidence stream")
            levels = json.loads(body)["confidence_levels"]
            require(isinstance(levels, list), "invalid confidence data")
            for row in levels:
                require(isinstance(row["key"], str) and isinstance(row["value"], list), "invalid row")
                for item in row["value"]:
                    v = item["value"]
                    require(isinstance(item["key"], str) and type(v) in (float, int)
                            and math.isfinite(v), "invalid learned value")
                    if parts[1] == "Any":
                        streams.add(parts[2])
    require(len(tenants) == 1 and streams == STREAMS, "need one tenant and both populated streams")
    require(not any(str(p) in files for name in files for p in Path(name).parents), "path conflict")


def collect(root):
    require(root.is_dir() and not root.is_symlink(), "read-only snapshot directory required")
    files = {}
    total = 0
    # os.walk reports permission and I/O errors instead of silently skipping
    # an unreadable subtree. Do not traverse temporary upload windows.
    def fail(error):
        raise error

    for directory, folders, names in os.walk(root, onerror=fail):
        base = Path(directory)
        require(not any((base / name).is_symlink() for name in folders), "links are forbidden")
        folders[:] = [name for name in folders if not name.startswith("window_")]
        for name in names:
            path = base / name
            require(not path.is_symlink(), "links are forbidden")
            rel = path.relative_to(root)
            if path.is_dir() or not durable(rel.parts) or any(p.startswith("window_") for p in rel.parts):
                continue
            data = read(path, MEMBER)
            total += len(data)
            require(total <= LIMIT and len(files) < 4096, "snapshot too large")
            files[rel.as_posix()] = data
    validate(files)
    return files


def stable_capture(root, tenant):
    """Reject mixed tenants and changes observed between two full reads."""
    first = collect(root)
    require(all(name.startswith(tenant + "/") for name in first), "different tenant")
    time.sleep(5)
    require(collect(root) == first, "learning changed during backup")
    return first


def pack(files):
    validate(files)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        for name in sorted(files):
            member = tarfile.TarInfo(name)
            member.size = len(files[name])
            member.mode = 0o600
            archive.addfile(member, io.BytesIO(files[name]))
    require(buf.tell() <= LIMIT, "archive too large")
    return gzip.compress(buf.getvalue(), mtime=0)


def unpack(data, count):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(expand(data, LIMIT)), mode="r:") as archive:
        for entry in archive:
            if entry.isdir():
                continue
            name = entry.name.removeprefix("./")
            require(entry.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not entry.issparse()
                    and 0 < entry.size <= MEMBER and len(files) < count and name not in files,
                    "invalid archive member")
            files[name] = archive.extractfile(entry).read()
    require(len(files) == count, "member count mismatch")
    validate(files)
    return files


def save(store, site, stamp, recipient, files):
    manifest, key = scope(site, stamp)
    require(re.fullmatch("age1[a-z0-9]{58}", recipient), "expected an age public recipient")
    cipher = run(["age", "-r", recipient], pack(files))
    require(0 < len(cipher) <= LIMIT, "invalid ciphertext size")
    pin = digest(cipher)
    info = dict(mechanism="waf-learning", cluster=site, ts=stamp, file_count=len(files),
                objects=[dict(key=key, bytes=len(cipher), sha256=pin)])
    store.put(key, cipher)
    store.put(manifest, json.dumps(info).encode())
    return pin


def descriptor(store, site, stamp):
    manifest, key = scope(site, stamp)
    info = json.loads(store.get(manifest, 16384))
    obj, = info["objects"]
    require(info["mechanism"] == "waf-learning" and info["cluster"] == site and info["ts"] == stamp
            and type(info["file_count"]) is int and 0 < info["file_count"] <= 4096
            and obj["key"] == key and type(obj["bytes"]) is int and 0 < obj["bytes"] <= LIMIT
            and re.fullmatch("[0-9a-f]{64}", obj["sha256"]), "manifest scope or object mismatch")
    return obj, info["file_count"]


def load(store, site, stamp, identity, pin):
    obj, count = descriptor(store, site, stamp)
    require(pin == obj["sha256"], "different snapshot digest")
    cipher = store.get(obj["key"], obj["bytes"])
    require(len(cipher) == obj["bytes"] and digest(cipher) == pin, "corrupt snapshot")
    return unpack(run(["age", "-d", "-i", str(identity)], cipher), count)


def stage(parent, site, stamp, files):
    scope(site, stamp)
    validate(files)
    info = parent.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            "use a private staging directory owned by the operator")
    target = Path(tempfile.mkdtemp(dir=parent, prefix=f"{site}-{stamp}-"))
    try:
        for name, data in files.items():
            path = target / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as f:
                os.fchmod(f.fileno(), 0o600)
                f.write(data)
        require(collect(target) == files, "staged data mismatch")
    except BaseException:
        shutil.rmtree(target)
        raise
    return target


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("snapshot", "history", "verify", "transfer", "restore"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--store", required=True)
        sub.add_argument("--site", required=True)
        if name in ("snapshot", "transfer"):
            sub.add_argument("--recipient", required=True)
        if name == "snapshot":
            sub.add_argument("--from-snapshot", type=Path, required=True)
            sub.add_argument("--stable-tenant", help="Require a matching tenant and two identical reads")
        elif name != "history":
            sub.add_argument("--at", required=True)
            sub.add_argument("--sha256", required=True)
            sub.add_argument("--identity", type=Path, required=True)
        if name == "transfer":
            sub.add_argument("--to-store", required=True)
            sub.add_argument("--to-site", required=True)
        if name == "restore":
            sub.add_argument("--stage-under", type=Path, required=True)
    a = parser.parse_args()
    store = Store(a.store)
    if a.action == "history":
        for stamp in store.history(a.site):
            obj, count = descriptor(store, a.site, stamp)
            print(stamp, count, obj["sha256"])
        return
    if a.action == "snapshot":
        stamp = dt.datetime.now(dt.timezone.utc).strftime(STAMP)
        scope(a.site, stamp)
        files = (stable_capture(a.from_snapshot, a.stable_tenant)
                 if a.stable_tenant else collect(a.from_snapshot))
        pin = save(store, a.site, stamp, a.recipient, files)
        print(stamp, len(files), pin)
        return
    files = load(store, a.site, a.at, a.identity, a.sha256)
    if a.action == "restore":
        print(stage(a.stage_under, a.site, a.at, files))
    elif a.action == "transfer":
        require(a.to_site != a.site, "choose a different destination site")
        pin = save(Store(a.to_store), a.to_site, a.at, a.recipient, files)
        print(a.at, len(files), pin)
    else:
        print(a.at, len(files), "verified")


if __name__ == "__main__":
    try:
        main()
    except Invalid as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit("Operation failed. Check the snapshot, access and identity.")
