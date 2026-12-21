"""Offline and authorization invariants of the optional chart profile."""
import json
from pathlib import Path
import runpy
import unittest
import unittest.mock

from test_platform import render as platform_render

ROOT = Path("chart/waf-hop")


def render(*flags, invalid=False):
    return platform_render("-f", "examples/tuning.yaml", *flags, reject=invalid)


class Tuning(unittest.TestCase):
    def test_storage_tenant(self):
        send = runpy.run_path(str(ROOT / "tuning/collect.py"))["send"]
        conn = unittest.mock.Mock()
        response = conn.getresponse.return_value
        response.status = 200
        tenant = "aaaaaaaa-2222-4333-8444-555555555555"
        agent = "11111111-2222-4333-8444-555555555555"
        window = [[1234, {"example.org": [10, 1, 0]}]]
        send(lambda: conn, tenant.upper(), agent, window)
        conn.request.assert_called_once_with("PUT", f"/api/{tenant}/observer/{agent}.json",
                                             json.dumps(window), {"Content-Type": "application/json",
                                                                  "X-Tenant-Id": tenant})
        response.status = 400
        with self.assertRaises(ValueError):
            send(lambda: conn, tenant, agent, window)
        with self.assertRaises(ValueError):
            send(lambda: conn, "bad", agent, window)
        self.assertEqual(conn.close.call_count, 2)

    def test_shared_volume_label(self):
        level = "s0:c10,c123,c1001"
        objects = render("--set-string", "tuning.seLinuxLevel=" + level.replace(",", r"\,"))
        tune = objects["Deployment", "edge-tuning"]["spec"]
        upload = objects["CronJob", "edge-tuning-upload"]["spec"]["jobTemplate"]["spec"]
        for controller in (tune, upload):
            context = controller["template"]["spec"]["securityContext"]
            self.assertEqual(context["seLinuxOptions"], {"level": level})
        for bad in ["s0", "unconfined_t", r"s0:c1\,c1", r"s0:c4\,c1024"]:
            render("--set-string", "tuning.seLinuxLevel=" + bad, invalid=True)

    def test_guardrails(self):
        for flag in ("tuning.enabled=false", "tuning.image=latest", "tuning.unknown=true",
                     "tuning.dashboard.viewerSHA256=", "tuning.dashboard.gatewayNamespace=",
                     "tuning.backup.recipient=", "tuning.backup.endpointIPv4=999.0.0.1",
                     "tuning.sourceClaim=other", "platform.enabled=false", "offline.enabled=false"):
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

    def test_projection(self):
        import subprocess
        import yaml
        output = subprocess.check_output(["helm", "template", "edge", str(ROOT), "-f", "examples/site.yaml",
            "-f", "examples/tuning.yaml", "--set", "tuning.tenant=11111111-2222-4333-8444-555555555555,tuning.sourceClaim=projection"])
        pod, = [obj["spec"]["template"]["spec"] for obj in yaml.safe_load_all(output)
                if obj["kind"] == "Deployment" and obj["metadata"]["name"] == "edge-tuning"]
        claim, = [v["persistentVolumeClaim"] for v in pod["volumes"] if v["name"] == "learning"]
        self.assertEqual(claim, dict(claimName="projection", readOnly=True))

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
