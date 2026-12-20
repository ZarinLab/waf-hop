"""Use disposable identities, synthetic state and a local history tree."""
from pathlib import Path
import gzip
import io
import json
from unittest.mock import patch
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import learning as h

STAMP = "20300505T010203Z"
DATA = json.dumps({"confidence_levels": [{"key": "demo", "value": [{"key": "name", "value": 0.9}]}]}).encode()
FILES = {f"tenant/Any/{s}/Confidence/remote/confidence.data": gzip.compress(DATA) for s in h.STREAMS}


class History(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = h.Store(str(self.root))
        self.keys = []
        for i in ("one", "two"):
            key = self.root / i
            subprocess.run(["age-keygen", "-o", str(key)], check=True, capture_output=True)
            recipient = subprocess.check_output(["age-keygen", "-y", str(key)]).decode().strip()
            self.keys.append((key, recipient))

    def test_transfer_and_restore(self):
        (key, recipient), (other, dest) = self.keys
        pin = h.save(self.store, "a", STAMP, recipient, FILES)
        self.assertEqual(self.store.history("a"), [STAMP])
        with self.assertRaises(FileExistsError):
            h.save(self.store, "a", STAMP, recipient, FILES)
        with self.assertRaises(h.Invalid):
            h.load(self.store, "a", STAMP, key, "0" * 64)
        tool = str(ROOT / "tools/learning.py")
        result = subprocess.check_output(["python3", "-B", tool, "transfer", "--site", "a", "--store", str(self.root),
                             "--identity", str(key), "--at", STAMP, "--sha256", pin,
                             "--to-store", str(self.root), "--to-site", "b", "--recipient", dest])
        newpin = result.decode().split()[-1]
        self.assertNotEqual(pin, newpin)
        with self.assertRaises(h.Invalid):
            h.load(self.store, "b", STAMP, key, newpin)
        files = h.load(self.store, "b", STAMP, other, newpin)
        self.assertEqual(files, FILES)
        first = h.stage(self.root, "b", STAMP, files)
        self.assertEqual(h.collect(first), FILES)
        self.assertNotEqual(first, h.stage(self.root, "b", STAMP, files))
        self.assertEqual(h.load(self.store, "a", STAMP, key, pin), FILES)
        (self.root / h.scope("b", STAMP)[1]).write_bytes(b"bad")
        with self.assertRaises(h.Invalid):
            h.load(self.store, "b", STAMP, other, newpin)

    def test_capture_requires_stable_tenant(self):
        with patch.object(h, "collect", return_value=FILES), patch.object(h.time, "sleep"):
            self.assertEqual(h.stable_capture(self.root, "tenant"), FILES)
            with self.assertRaises(h.Invalid):
                h.stable_capture(self.root, "other")
        with patch.object(h, "collect", side_effect=[FILES, {}]), patch.object(h.time, "sleep"):
            with self.assertRaises(h.Invalid):
                h.stable_capture(self.root, "tenant")

    def test_bad_members_and_counts(self):
        for name in ("../remote/escape", "/root/processed/file", "tenant/window_1/remote/file",
                     "other/remote/state", "tenant/unexpected", "tenant/remote/../out"):
            with self.subTest(name=name), self.assertRaises(h.Invalid):
                h.pack({**FILES, name: DATA})
        with self.assertRaises(h.Invalid):
            h.unpack(h.pack(FILES), len(FILES) + 1)
        with self.assertRaises(h.Invalid):
            h.pack({next(iter(FILES)): DATA})
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            entry = tarfile.TarInfo("tenant/remote/link")
            entry.type = tarfile.SYMTYPE
            entry.linkname = "../elsewhere"
            tar.addfile(entry)
        with self.assertRaises(h.Invalid):
            h.unpack(buf.getvalue(), 1)

    def test_snapshot_excludes_open_windows(self):
        root = h.stage(self.root, "a", STAMP, FILES)
        raw = root / "tenant/window_1/remote/raw"
        raw.parent.mkdir(parents=True)
        raw.write_bytes(b"private")
        self.assertEqual(h.collect(root), FILES)
        (root / "link").symlink_to(raw)
        with self.assertRaises(h.Invalid):
            h.collect(root)
        with patch.object(Path, "lstat") as info:
            info.return_value.st_mode = 0o040755
            info.return_value.st_uid = root.stat().st_uid
            with self.assertRaises(h.Invalid):
                h.stage(root, "a", STAMP, FILES)


if __name__ == "__main__":
    unittest.main()
