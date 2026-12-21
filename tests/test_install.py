"""Exercise discovery, real Helm rendering and model admission without a cluster."""
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "chart/waf-hop/files")]
import install
import offline


class Install(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.model = self.root / "model.tgz"
        self.raw = json.dumps(dict(model_version="fixture", waap_scores={"a": 1},
                                   waap_signatures={"s": 1}, waap_kw_type_map={"k": 1})).encode()
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.pack(["waap.data", "README"])
        self.selector = {"app.kubernetes.io/name": "proxy", "tier": "edge"}
        self.svc = {"metadata": {"uid": "fixture"}, "spec": {
            "type": "ClusterIP", "clusterIP": "10.0.0.42", "selector": self.selector,
            "ports": [{"name": "web", "port": 80, "protocol": "TCP", "targetPort": "http"}]}}
        self.slices = {"items": [{"addressType": "IPv4", "metadata": {"ownerReferences": [{"uid": "fixture"}]},
            "endpoints": [{"conditions": {"ready": True}, "targetRef": {"kind": "Pod"}}],
            "ports": [{"name": "web", "protocol": "TCP", "port": 10080}]}]}
        self.commands = []
        self.runner = install.run

    def pack(self, names):
        with tarfile.open(self.model, "w:gz") as tar:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = len(self.raw)
                tar.addfile(info, io.BytesIO(self.raw))

    def run_tool(self, *cmd, body=None, sensitive=False):
        self.commands.append(cmd)
        if cmd[:2] == ("helm", "template"):
            self.values = json.loads(body)
            self.rendered = self.runner(*cmd, body=body)
            return self.rendered
        if cmd[:2] == ("helm", "version"):
            return "v4.3.3"
        if cmd[:2] == ("helm", "list"):
            return ""
        if cmd[:2] == ("helm", "install"):
            self.assertEqual(self.values, json.loads(body))
            self.assertIn("--rollback-on-failure", cmd)
            self.assertIn("--wait", cmd)
            self.assertIn("lab", cmd)
            return ""
        self.assertIn("--context=lab", cmd)
        if "get" in cmd:
            return json.dumps(self.svc if "service" in cmd else self.slices)
        if "create" in cmd:
            self.assertTrue(sensitive)
            self.secret = json.loads(body)
            return "created"
        self.assertIn("rollout", cmd)
        return ""

    def invoke(self, *args):
        argv = ["install.py", "--context", "lab", "--namespace", "inspection", "--gateway", "gateway/proxy",
                "--host", "app.example.org", "--tls-secret", "app-tls", *args]
        with patch.object(install, "run", self.run_tool), patch.object(sys, "argv", argv), patch("sys.stdout", io.StringIO()):
            install.main()
        return {d["kind"]: d for d in yaml.safe_load_all(self.rendered)}

    def test_preview(self):
        docs = self.invoke()
        self.assertEqual(len(self.commands), 3)
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        self.assertTrue(all(c["imagePullPolicy"] == "Never" for c in pod["containers"]))
        self.assertNotIn("model", [v["name"] for v in pod["volumes"]])
        rule, = docs["NetworkPolicy"]["spec"]["egress"]
        self.assertEqual(rule["ports"][0]["port"], 10080)
        self.assertEqual(rule["to"][0]["podSelector"]["matchLabels"], self.selector)
        self.assertIn("server 10.0.0.42:80;", docs["ConfigMap"]["data"]["nginx.conf"])

    def test_platform(self):
        tenant = "0bdf4536-f410-4502-96d4-e25957ec5726"
        with patch("builtins.input", side_effect=[tenant, ""]):
            self.invoke("--interactive", "--pull-images", "-f", str(ROOT / "examples/backup.yaml"))
        self.assertIn("kind: CronJob", self.rendered)
        self.assertEqual(self.rendered.count("kind: Deployment"), 3)
        self.assertEqual(self.values["platform"]["tenant"], tenant)
        self.assertEqual(len(self.commands), 3)

    def test_install(self):
        docs = self.invoke("--model", str(self.model), "--pull-images", "--apply")
        self.assertIn("rollout", self.commands[-1])
        self.assertTrue(self.secret["immutable"])
        encoded = self.secret["data"]["waap.data.gz"]
        self.assertEqual(gzip.decompress(base64.b64decode(encoded)), self.raw)
        self.assertNotIn(encoded, self.rendered + str(self.values) + str(self.commands))
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        volume, = [v for v in pod["volumes"] if v["name"] == "model"]
        self.assertEqual(volume["secret"]["secretName"], self.secret["metadata"]["name"])
        self.assertEqual(volume["secret"]["defaultMode"], 0o440)
        nginx, agent = pod["containers"]
        for c in (nginx, agent):
            self.assertEqual(c["imagePullPolicy"], "IfNotPresent")
            self.assertEqual(any(m["name"] == "model" and m["readOnly"] for m in c["volumeMounts"]), c is agent)
        self.assertIn({"name": "HOP_MODEL_SHA256", "value": self.digest}, agent["env"])

    def test_invalid_gateway(self):
        for key, value in [("type", "LoadBalancer"), ("selector", {}), ("clusterIP", "None"),
                           ("clusterIP", "8.8.8.8"), ("externalIPs", ["10.0.0.1"])]:
            with patch.dict(self.svc["spec"], {key: value}), self.assertRaises(ValueError):
                install.discover(self.svc, self.slices, 80)
        item, = self.slices["items"]
        for key, value in [("metadata", {}), ("endpoints", []), ("ports", [])]:
            with patch.dict(item, {key: value}), self.assertRaises(ValueError):
                install.discover(self.svc, self.slices, 80)
        self.slices["items"].append(dict(item, ports=[dict(item["ports"][0], port=8080)]))
        with self.assertRaises(ValueError):
            install.discover(self.svc, self.slices, 80)

    def test_model_integrity(self):
        for names in (["../waap.data"], ["waap.data", "waap.data"]):
            self.pack(names)
            with self.assertRaises(ValueError):
                install.model_data(self.model)
        self.model.write_bytes(self.raw)
        sha, encoded = install.model_data(self.model)
        target = self.root / "installed"
        source = self.root / "model.gz"
        with patch.object(offline, "MODEL", target), patch.object(offline, "SUPPLIED", source), \
             patch.dict(os.environ, HOP_MODEL_SHA256=sha):
            with self.assertRaises(FileNotFoundError):
                offline.prepare_model()
            source.write_bytes(gzip.compress(b"wrong"))
            with self.assertRaises(ValueError):
                offline.prepare_model()
            source.write_bytes(base64.b64decode(encoded))
            offline.prepare_model()
            self.assertTrue(offline.model_valid())
            target.write_bytes(b"tampered")
            self.assertFalse(offline.model_valid())


if __name__ == "__main__":
    unittest.main()
