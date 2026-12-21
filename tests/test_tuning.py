"""Offline and authorization invariants of the optional chart profile."""
import json
from pathlib import Path
import runpy
import subprocess
import unittest
import unittest.mock

import yaml

ROOT = Path("chart/waf-hop")


def render(*flags, invalid=False):
    cmd = ["helm", "template", "edge", str(ROOT), "-n", "inspection",
           "-f", "examples/values.yaml", "-f", "examples/platform.yaml", "-f", "examples/tuning.yaml"]
    result = subprocess.run(cmd + list(flags), capture_output=True, check=False)
    if (result.returncode != 0) != invalid:
        raise AssertionError((flags, result.stderr.decode()))
    return {(item["kind"], item["metadata"]["name"]): item for item in yaml.safe_load_all(result.stdout)}


class Tuning(unittest.TestCase):
    def test_guardrails(self):
        for flag in ("tuning.enabled=false", "tuning.image=latest", "tuning.unknown=true",
                     "tuning.dashboard.viewerSHA256=", "tuning.dashboard.gatewayNamespace=",
                     "tuning.backup.recipient=", "tuning.backup.endpointIPv4=999.0.0.1",
                     "platform.enabled=false", "offline.enabled=false"):
            render("--set", flag, invalid=True)

    def test_access(self):
        objects = render("--set", "tuning.cilium=true")
        name = "edge-tuning"
        pod = objects["Deployment", name]["spec"]["template"]["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertEqual(pod["dnsConfig"]["nameservers"], ["127.0.0.1"])
        self.assertNotIn("secret", json.dumps(pod).lower())
        self.assertEqual(objects["NetworkPolicy", name]["spec"]["egress"], [])
        self.assertEqual(objects["CiliumNetworkPolicy", name]["spec"]["egressDeny"], [{"toEntities": ["all"]}])
        self.assertEqual([p["port"] for p in objects["Service", name]["spec"]["ports"]], [9111])
        dashboard = next(c for c in pod["containers"] if c["name"] == "dashboard")
        self.assertEqual({m["name"] for m in dashboard["volumeMounts"]}, {"code", "view"})
        self.assertTrue(all(m["readOnly"] for m in dashboard["volumeMounts"]))
        job = objects["CronJob", name + "-upload"]["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        self.assertIn("secretKeyRef", json.dumps(job))
        self.assertEqual([m.get("subPath") for m in job["containers"][0]["volumeMounts"]
                          if m["name"] == "data" and m["readOnly"]], ["outbox"])
        self.assertNotIn(("Service", name), render("--set", "tuning.dashboard.enabled=false"))

    def test_local_only(self):
        import tempfile
        import os
        with tempfile.TemporaryDirectory() as directory, unittest.mock.patch.dict(os.environ):
            conf = Path(directory)
            settings = conf / "settings.json"
            settings.write_text('{"agentSettings":[]}')
            path = conf / "cp-nano-test-conf.json"
            path.write_text(json.dumps({"metric": {k: [{"value": False}] for k in
                ("genericMetricInitEnable", "fogMetricSendEnable", "aiopsMetricSendEnable")}}))
            runpy.run_path(str(ROOT / "tuning/settings.py"))["enable"](conf)
            metrics = json.loads(path.read_bytes())["metric"]
            self.assertTrue(metrics["genericMetricInitEnable"][0]["value"])
            self.assertFalse(metrics["fogMetricSendEnable"][0]["value"])
            self.assertFalse(metrics["aiopsMetricSendEnable"][0]["value"])


if __name__ == "__main__":
    unittest.main()
