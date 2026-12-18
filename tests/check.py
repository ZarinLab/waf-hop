"""Offline contract checks. Requires Helm, Python 3 and PyYAML."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "chart/waf-hop"
os.environ["HOP_HOST"] = "app.example.invalid"
spec = importlib.util.spec_from_file_location("probe", CHART / "files/check.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def render(*flags, release="edge", valid=True):
    r = subprocess.run(["helm", "template", release, str(CHART), "--namespace", "inspection", *flags],
                       capture_output=True, text=True)
    if (r.returncode == 0) != valid:
        raise AssertionError(r.stderr or "invalid settings rendered")
    if valid:
        return {o["kind"]: o for o in yaml.safe_load_all(r.stdout)}


class Chart(unittest.TestCase):
    def test_default(self):
        docs = render(release="1edge")
        self.assertEqual(set(docs), {"Deployment", "ConfigMap", "PodDisruptionBudget", "Service"})
        self.assertEqual({doc["metadata"]["namespace"] for doc in docs.values()}, {"inspection"})
        self.assertEqual(docs["Service"]["spec"]["type"], "ClusterIP")
        self.assertTrue(docs["Service"]["metadata"]["name"].startswith("hop-"))
        deployment = docs["Deployment"]["spec"]
        self.assertEqual(deployment["strategy"]["rollingUpdate"]["maxUnavailable"], 0)
        pod = deployment["template"]["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertEqual(deployment["replicas"], 2)
        for c in pod["containers"]:
            self.assertNotIn("hostPort", str(c))
            self.assertRegex(c["image"], "@sha256:[a-f0-9]{64}$")
            for m in c["volumeMounts"]:
                if m["name"] in {"runtime", "policy", "trust"}:
                    self.assertTrue(m["subPath"] and m["readOnly"])
                if c["name"] == "agent":
                    self.assertNotEqual(m["name"], "tls")
        conf = docs["ConfigMap"]["data"]["nginx.conf"]
        self.assertEqual(conf.count("proxy_pass "), 1)
        self.assertEqual(conf.count("if ($hop_admitted != yes)"), 2)
        self.assertLess(conf.rindex("if ($hop_admitted != yes)"), conf.index("proxy_pass "))
        self.assertIn("127.0.0.1:18080/ready", str(pod["containers"][0]["readinessProbe"]))
        self.assertIn("X-Forwarded-For $remote_addr;", conf)
        self.assertNotIn("$proxy_add_x_forwarded_for", conf)
        self.assertIn("ssl_reject_handshake on;", conf)
        self.assertIn('map $http_host $authority_allowed', conf)
        self.assertIn('if ($authority_allowed = 0) { return 421; }', conf)
        self.assertIn('"app.example.invalid:443" 1;', conf)
        self.assertIn('"app.example.invalid" 1;', conf)
        self.assertEqual(docs["ConfigMap"]["data"]["__hop_allow.txt"], "ok")

    def test_disconnected(self):
        docs = render("--set", "offline.enabled=true,offline.gatewayIPv4=10.0.0.42,offline.gatewayTargetPort=8080")
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        self.assertEqual(pod["dnsPolicy"], "None")
        self.assertEqual(pod["dnsConfig"], {"nameservers": ["127.0.0.1"]})
        for c in pod["containers"]:
            self.assertEqual(c["imagePullPolicy"], "Never")
            self.assertIn("/dev/shm", [m["mountPath"] for m in c["volumeMounts"]])
        agent = pod["containers"][1]
        self.assertIn("/opt/hop/offline.py", agent["args"][0])
        self.assertNotIn("hybrid", str(pod))
        self.assertEqual({e["name"]: e["value"] for e in agent["env"]},
                         {"HOP_OFFLINE": "true", "HOP_HOST": probe.HOST})
        egress = docs["NetworkPolicy"]["spec"]
        self.assertEqual(egress["podSelector"]["matchLabels"], docs["Service"]["spec"]["selector"])
        self.assertEqual(egress["policyTypes"], ["Egress"])
        rule, = egress["egress"]
        self.assertEqual(rule["ports"], [{"protocol": "TCP", "port": 8080}])
        peer, = rule["to"]
        self.assertEqual(peer["namespaceSelector"]["matchLabels"], {"kubernetes.io/metadata.name": "private-gateway"})
        self.assertEqual(peer["podSelector"]["matchLabels"], {"waf-hop-backend": "edge"})
        data = docs["ConfigMap"]["data"]
        self.assertIn("server 10.0.0.42:80;", data["nginx.conf"])
        self.assertNotIn(".svc", data["nginx.conf"])
        spec = importlib.util.spec_from_file_location("offline", CHART / "files/offline.py")
        offline = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(offline)
        with tempfile.TemporaryDirectory() as tmp:
            offline.POLICY = Path(tmp) / "policy"
            offline.SOURCE = Path(tmp) / "source"
            offline.POLICY.write_text(data["offline.json"])
            offline.SOURCE.write_text(data["local_policy.yaml"])
            policy = offline.load_policy()
            web, = policy["waap"]["WAAP"]["WebApplicationSecurity"]
            self.assertTrue(web["webAttackMitigation"])
            self.assertEqual(web["webAttackMitigationMode"], "Prevent")
            override, = web["overrides"]
            self.assertEqual(override["parsedMatch"]["value"], probe.BLOCK.replace(".", "[.]"))
            self.assertEqual(override["parsedBehavior"], [{"action": "reject"}])
            for trigger in policy["triggers"]["rulebase"]["log"]:
                self.assertFalse(trigger["logToCloud"])
            for path in (offline.POLICY, offline.SOURCE):
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    offline.load_policy()
                path.write_bytes(original)

    def test_disconnected_invalid(self):
        for address in ("", "1.1.1.1", "169.254.169.254", "10.0.0.999", "10.1.1.1:80",
                        "10.0.0.1;return 200", "127.0.0.1", "172.32.0.1", "::1", "backend.local"):
            with self.subTest(address=address):
                render("--set", "offline.enabled=true,offline.gatewayIPv4=" + address, valid=False)
        for v in ("offline.gatewayTargetPort=65536", "offline.gatewayTargetPort=0", "offline.cloud=true",
                  "images.agent=local/agent@sha256:" + "a"*64, "images.nginx=local/proxy@sha256:" + "a"*64):
            render("--set", "offline.enabled=true,offline.gatewayIPv4=192.168.1.2," + v, valid=False)
        render("--set-string", "offline.enabled=true", valid=False)

    def test_invalid(self):
        for v in ("host=*.invalid", "host=app.example.invalid;return 200", "gateway.port=0",
                  "gateway.port=65536", "gateway.service=a/b", "images.agent=vendor:latest",
                  "tlsSecret=../bad", "learning.storage=bad name", "unknown=true"):
            with self.subTest(v=v):
                render("--set", v, valid=False)
        render(release="demo.foo", valid=False)

    def test_example(self):
        doc = render("-f", str(ROOT/"examples/values.yaml"))
        policy, proxy, gateway, trust, route = yaml.safe_load_all((ROOT/"examples/envoy-gateway.yaml").read_text())
        self.assertEqual(proxy["spec"]["provider"]["kubernetes"]["envoyService"]["type"], "ClusterIP")
        self.assertEqual(policy["metadata"]["namespace"], "envoy-gateway-system")
        for key in ("name", "namespace"):
            label = "gateway.envoyproxy.io/owning-gateway-" + key
            self.assertEqual(policy["spec"]["podSelector"]["matchLabels"][label], gateway["metadata"][key])
        rule, = policy["spec"]["ingress"]
        peer, = rule["from"]
        self.assertEqual(peer["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"], "inspection")
        self.assertEqual(peer["podSelector"]["matchLabels"], doc["Service"]["spec"]["selector"])
        self.assertEqual(route["spec"]["hostnames"], [gateway["spec"]["listeners"][0]["hostname"]])
        self.assertEqual(trust["spec"]["targetRefs"][0]["name"], gateway["metadata"]["name"])
        def checksum(d):
            return d["Deployment"]["spec"]["template"]["metadata"]["annotations"]["checksum/config"]
        self.assertNotEqual(checksum(doc), checksum(render()))

    def test_event(self):
        ev = dict(sourceIP="127.1.2.3", httpHostName=probe.HOST, httpMethod="GET",
                  httpUriPath=probe.BLOCK, securityAction="Prevent")
        encode = lambda obj: json.dumps({"eventData": obj})
        self.assertTrue(probe.accepted(encode(ev), ev["sourceIP"]))
        for k in ev:
            self.assertFalse(probe.accepted(encode({**ev, k: "different"}), ev["sourceIP"]))
        self.assertFalse(probe.accepted(b"bad", ev["sourceIP"]))

    def test_proxy_readiness(self):
        pod = render()["Deployment"]["spec"]["template"]["spec"]
        command = pod["containers"][0]["readinessProbe"]["exec"]["command"]
        self.assertEqual(command[:2], ["sh", "-ec"])
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as sock:
            root = Path(tmp)
            script = command[2].replace("/state/", "./").replace("/run/", "./")
            script = script.replace("/dev/shm/check-point/cp-nano-http-transaction-handler-1", "./ipc")
            script = 'date() { echo 1000; }\ncurl() { echo "$RESPONSE"; }\n' + script
            generation = "01234567-1234-5678-1234-0123456789ab"
            (root / "generation").write_text(generation + "\n")
            admitted = root / "hop-admitted"

            def attempt(value, response="204", ok=False):
                (root / "verified").write_text(value + "\n")
                result = subprocess.run(["sh", "-ec", script], cwd=root, timeout=3,
                                        env={"PATH": "/usr/bin:/bin", "RESPONSE": response})
                self.assertEqual(result.returncode == 0, ok)
                self.assertEqual(admitted.exists(), ok)
                if ok:
                    self.assertEqual(admitted.read_text().strip(), generation)

            current = generation + " 1000000"
            attempt(current)
            sock.bind(str(root / "ipc"))
            for invalid in ["other 1000000", generation + " 925000", generation + " 1001000"]:
                attempt(current, ok=True)
                attempt(invalid)
            attempt(current, ok=True)
            attempt(current, response="503")

    def test_policy_and_pod_contract(self):
        docs = render()
        data = docs["ConfigMap"]["data"]
        policy = yaml.safe_load(data["local_policy.yaml"])
        exception, = policy["exceptions"]
        self.assertEqual(policy["policies"]["default"]["exceptions"], [exception["name"]])
        self.assertEqual(exception["action"], "drop")
        self.assertEqual(exception["url"], [probe.BLOCK.replace(".", "[.]")])
        for path in (probe.BLOCK, probe.ALLOW):
            self.assertIn("location = " + path + " {", data["nginx.conf"])
            self.assertIn(path[1:], data)
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        proxy, agent = pod["containers"]
        for container in (proxy, agent):
            self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
            self.assertEqual(container["readinessProbe"]["failureThreshold"], 1)
        self.assertEqual(proxy["securityContext"]["capabilities"]["drop"], ["ALL"])
        self.assertIn("NET_RAW", agent["securityContext"]["capabilities"]["drop"])
        self.assertEqual(agent["readinessProbe"]["periodSeconds"], 30)

    def test_renewal_and_revocation(self):
        policy = b'{"WAAP":{"WebApplicationSecurity":[{"webAttackMitigationMode":"Prevent"}]}}'
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe, "STATE", Path(tmp)), \
             patch.object(Path, "read_bytes", return_value=policy), \
             patch.object(probe.subprocess, "check_output", return_value=b"Policy load status: Success"), \
             patch.object(probe.time, "sleep"), patch.object(probe, "sample", return_value=True) as sample, \
             patch.object(probe.time, "time_ns", return_value=100000 * 1000000) as clock:
            (probe.STATE / "generation").write_text("one")
            receipt = probe.STATE / "verified"
            for value, count in (("one 25001", 1), ("one 25000", 3), ("one 100001", 3),
                                 ("one +99999", 3), ("one bad", 3), ("old 99999", 3)):
                with self.subTest(value=value):
                    sample.reset_mock()
                    receipt.write_text(value)
                    self.assertTrue(probe.verify())
                    self.assertEqual(sample.call_count, count)
            clock.side_effect = [100000 * 1000000, 175000 * 1000000]
            self.assertFalse(probe.verify())
            self.assertFalse(receipt.exists())
            clock.side_effect = None
            receipt.write_text("one 99999")
            sample.return_value = False
            self.assertFalse(probe.verify())
            self.assertFalse(receipt.exists())
            receipt.write_text("one 99999")
            sample.side_effect = OSError()
            self.assertFalse(probe.verify())
            self.assertFalse(receipt.exists())

    def test_sample_after_rotation(self):
        event = dict(sourceIP="127.1.1.1", httpHostName=probe.HOST, httpMethod="GET",
                     httpUriPath=probe.BLOCK, securityAction="Prevent")
        line = json.dumps({"eventData": event}) + "\n"
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe.secrets, "randbelow", return_value=0), \
             patch.object(probe, "logs", side_effect=lambda: Path(tmp).glob("events*")), \
             patch.object(probe, "request") as request, patch.object(probe.time, "monotonic") as clock, \
             patch.object(probe.time, "sleep"):
            log = Path(tmp) / "events"
            log.write_text(line)
            request.return_value = (403, b"")
            clock.side_effect = [0, 1, 7]
            self.assertFalse(probe.sample())
            self.assertEqual(request.call_count, 1)

            def rotate(path, source):
                if path == probe.BLOCK:
                    log.rename(Path(tmp) / "events.1")
                    log.write_text(line)
                    return 403, b""
                self.assertEqual(path, probe.ALLOW)
                return 200, b"ok"

            request.side_effect = rotate
            clock.side_effect = [0, 1]
            self.assertTrue(probe.sample())

    def test_generation_changed(self):
        policy = b'{"WAAP":{"WebApplicationSecurity":[{"webAttackMitigationMode":"Prevent"}]}}'
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe, "STATE", Path(tmp)), \
             patch.object(Path, "read_bytes", return_value=policy), \
             patch.object(probe.subprocess, "check_output", return_value=b"Policy load status: Success"), \
             patch.object(probe.time, "sleep"), patch.object(probe, "sample") as sample:
            g = probe.STATE / "generation"
            g.write_text("one")
            sample.return_value = True
            self.assertTrue(probe.check())
            self.assertEqual(sample.call_count, 3)
            receipt = probe.STATE / "verified"
            self.assertEqual(receipt.read_text().split()[0], "one")
            receipt.unlink()
            sample.side_effect = lambda: bool(g.write_text("two"))
            self.assertFalse(probe.check())
            self.assertFalse(receipt.exists())


if __name__ == "__main__":
    unittest.main()
