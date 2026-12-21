"""Check the complete chart without cluster access."""
from pathlib import Path
import json
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "chart/waf-hop"


def render(*args, reject=False):
    result = subprocess.run(["helm", "template", "edge", str(CHART), "--namespace", "inspection",
                             "-f", "examples/values.yaml", "-f", "examples/platform.yaml",
                             *args], cwd=ROOT, text=True, capture_output=True)
    if reject:
        if not result.returncode:
            raise AssertionError("accepted invalid configuration")
        return
    if result.returncode:
        raise AssertionError(result.stderr)
    return {(d["kind"], d["metadata"]["name"]): d for d in yaml.safe_load_all(result.stdout)}


class Platform(unittest.TestCase):
    def test_peers(self):
        docs = render("-f", "examples/backup.yaml")
        self.assertFalse(any(kind in ("Secret", "Role", "RoleBinding") for kind, _ in docs))
        self.assertEqual(sum(kind == "Certificate" for kind, _ in docs), 4)
        claim = docs["PersistentVolumeClaim", "edge-data"]
        self.assertEqual(claim["metadata"]["annotations"]["helm.sh/resource-policy"], "keep")
        pins = json.loads((CHART / "files/images.json").read_text())
        peers = json.loads((CHART / "charts/platform/files.json").read_text())
        self.assertEqual(peers["proxy"], pins["nginx"])
        for role, repo in (("storage", "smartsync-shared-files"), ("merger", "smartsync")):
            name = "edge-" + role
            svc = docs["Service", name]["spec"]
            self.assertEqual(svc["ports"], [{"name": "mtls", "port": 8443, "targetPort": "mtls"}])
            policy = docs["NetworkPolicy", name]["spec"]
            self.assertEqual(policy["podSelector"]["matchLabels"], svc["selector"])
            self.assertEqual(policy["ingress"][0]["ports"], [{"protocol": "TCP", "port": 8443}])
            self.assertEqual(len(policy["egress"]), int(role == "merger"))
            deploy = docs["Deployment", name]["spec"]
            self.assertEqual((deploy["replicas"], deploy["strategy"]["type"]), (1, "Recreate"))
            pod = deploy["template"]["spec"]
            self.assertEqual(pod["dnsPolicy"], "None")
            self.assertFalse(pod["automountServiceAccountToken"])
            app, proxy = pod["containers"]
            self.assertRegex(peers[role], "^ghcr[.]io/zarinlab/" + repo + "@sha256:[a-f0-9]{64}$")
            self.assertEqual([app["image"], proxy["image"]], [peers[role], pins["nginx"]])
            self.assertNotIn("identity", str(app))
            self.assertNotIn("history-writer", str(pod))
            for container in (app, proxy):
                self.assertEqual(container["imagePullPolicy"], "Never")
                self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
            config = docs["ConfigMap", name]["data"]["nginx.conf"]
            for directive in ("ssl_verify_client on;", "ssl_protocols TLSv1.3;", "access_log off;",
                              'proxy_set_header Authorization "";'):
                self.assertIn(directive, config)
        waf = docs["Deployment", "hop-edge"]["spec"]["template"]["spec"]
        self.assertEqual({c["name"]: c["image"] for c in waf["containers"]}, pins)
        self.assertIn("edge-client", str(waf))
        self.assertNotIn("history-writer", str(waf))
        self.assertEqual(len(docs["NetworkPolicy", "hop-edge"]["spec"]["egress"]), 3)
        job = docs["CronJob", "edge-backup"]["spec"]
        self.assertEqual(job["concurrencyPolicy"], "Forbid")
        snapshot = job["jobTemplate"]["spec"]["template"]["spec"]
        self.assertFalse(snapshot["automountServiceAccountToken"])
        self.assertTrue(snapshot["volumes"][0]["persistentVolumeClaim"]["readOnly"])
        image = snapshot["containers"][0]["image"]
        self.assertEqual(image, "ghcr.io/zarinlab/waf-hop-history@sha256:" + "a" * 64)
        self.assertEqual(docs["NetworkPolicy", "edge-backup"]["spec"]["egress"][0]["to"],
                         [{"ipBlock": {"cidr": "10.0.0.70/32"}}])

    def test_external_inputs(self):
        docs = render("--set", "platform.storage.existingClaim=restored,platform.certificates=existing")
        self.assertFalse(any(kind in ("Issuer", "Certificate", "PersistentVolumeClaim", "CronJob")
                             for kind, _ in docs))
        self.assertIn("restored", str(docs["Deployment", "edge-storage"]))

    def test_bad_inputs(self):
        for option in ("offline.enabled=false", "localLearning.enabled=true", "platform.tenant=",
                       "platform.enabled=false", "platform.tenant=not-a-uuid", "tlsSecret=edge-client",
                       "platform.extra=true", "platform.certificates=plain", "platform.backup.enabled=true"):
            with self.subTest(option=option):
                render("--set", option, reject=True)
        for option in ("image=example:latest", "site=", "bucket=", "region=", "hourUTC=24", "recipient=private",
                       "endpointIPv4=169.254.169.254", "endpointHost=http://example.org",
                       "credentialsSecret=app-tls", "credentialsSecret=edge-client"):
            with self.subTest(option=option):
                render("-f", "examples/backup.yaml", "--set", "platform.backup." + option, reject=True)


if __name__ == "__main__":
    unittest.main()
