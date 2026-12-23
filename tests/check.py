"""Offline contract checks. Requires Helm, Python 3 and PyYAML."""
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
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
        objects = {}
        for obj in yaml.safe_load_all(r.stdout):
            kind = obj["kind"]
            if kind in objects:
                raise AssertionError(f"expected a single {kind} in this release")
            objects[kind] = obj
        return objects


class Chart(unittest.TestCase):
    def test_ordered_shutdown(self):
        for mode in ("offline.enabled=false", "offline.gatewayIPv4=10.0.0.42"):
            for withdraw, workers in ((5, 55), (1, 1), (30, 60), (60, 300)):
                with self.subTest(mode=mode, withdraw=withdraw, workers=workers):
                    settings = mode
                    if (withdraw, workers) != (5, 55):
                        settings += f",shutdown.endpointRemovalSeconds={withdraw},shutdown.workerTimeoutSeconds={workers}"
                    docs = render("--set", settings)
                    deployment = docs["Deployment"]["spec"]
                    pod = deployment["template"]["spec"]
                    hooks = {c["name"]: c["lifecycle"]["preStop"]["exec"]["command"]
                             for c in pod["containers"]}
                    self.assertEqual(hooks["nginx"][:2], ["sh", "-ec"])
                    self.assertTrue(hooks["nginx"][2].startswith(f"sleep {withdraw}; kill -QUIT 1;"))
                    conf = docs["ConfigMap"]["data"]["nginx.conf"]
                    self.assertEqual(re.findall(r"worker_shutdown_timeout (.+);", conf), [f"{workers}s"])
                    self.assertEqual(hooks["agent"], ["sh", "-ec", f"sleep {withdraw + workers + 20}"])
                    grace = withdraw + workers + 50
                    self.assertEqual(pod["terminationGracePeriodSeconds"], grace)
                    self.assertGreaterEqual(deployment["minReadySeconds"], grace)

    def test_reject_invalid_shutdown(self):
        for setting in ("endpointRemovalSeconds=0", "endpointRemovalSeconds=61",
                        "workerTimeoutSeconds=-1", "workerTimeoutSeconds=301",
                        "workerTimeoutSeconds=5s", "workerTimeoutSeconds=true", "extra=1"):
            with self.subTest(setting=setting):
                render("--set", "offline.enabled=false,shutdown." + setting, valid=False)

    def test_local_learning_is_explicit_and_limited(self):
        settings = ("offline.gatewayIPv4=10.0.0.42,localLearning.enabled=true,"
                    "localLearning.storageIPv4=10.0.0.43,localLearning.mergerIPv4=10.0.0.44,"
                    "localLearning.tenant=0bdf4536-f410-4502-96d4-e25957ec5726,"
                    "localLearning.clientSecret=learning-client")
        docs = render("--set", settings)
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        nginx, agent = pod["containers"]
        self.assertNotIn("learning-client", str(nginx))
        self.assertIn("learning-client", str(agent))
        self.assertNotIn("AWS_", str(pod))
        self.assertEqual(pod["dnsPolicy"], "None")
        rules = docs["NetworkPolicy"]["spec"]["egress"]
        self.assertEqual(len(rules), 3)
        for role, rule in zip(("merger", "storage"), rules[1:]):
            self.assertEqual(rule["ports"], [{"protocol": "TCP", "port": 8443}])
            self.assertEqual(rule["to"], [{"podSelector":{"matchLabels":{
                "waf-hop-role":role, "waf-hop-learning":"edge"}}}])
        for flag in ("offline.enabled=false", "localLearning.tenant=", "localLearning.storageIPv4=8.8.8.8",
                     "localLearning.storageIPv4=10.0.0.44", "localLearning.clientSecret=app-tls",
                     "localLearning.enabled=false", "localLearning.unknown=true"):
            render("--set", settings + "," + flag, valid=False)

    def test_filesystem_boundary(self):
        for flags in ("offline.enabled=false", "offline.gatewayIPv4=10.0.0.42"):
            pod = render("--set", flags)["Deployment"]["spec"]["template"]["spec"]
            self.assertEqual(pod["securityContext"]["seccompProfile"], {"type": "RuntimeDefault"})
            self.assertEqual(pod["securityContext"]["fsGroup"], 10003)
            tls, = [v["secret"] for v in pod["volumes"] if v["name"] == "tls"]
            self.assertEqual(tls["defaultMode"], 0o440)
            for container in pod["containers"]:
                identity, cpu = {"nginx": (10002, "1"), "agent": (10001, "2")}[container["name"]]
                context = container["securityContext"]
                self.assertTrue(context["runAsNonRoot"])
                self.assertEqual(context["runAsUser"], identity)
                self.assertEqual(context["runAsGroup"], identity)
                self.assertEqual(context["capabilities"], {"drop": ["ALL"]})
                self.assertEqual(container["resources"]["limits"]["cpu"], cpu)
                keys = [m for m in container["volumeMounts"] if m["name"] == "tls"]
                self.assertEqual(keys, [{"name": "tls", "mountPath": "/tls", "readOnly": True}]
                                 if container["name"] == "nginx" else [])
                self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
                self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
                for mount in container["volumeMounts"]:
                    if not mount.get("readOnly"):
                        self.assertIn(mount["mountPath"], {
                            "/dev/shm", "/dev/shm/check-point", "/state", "/var/log/nano_agent",
                            "/etc/cp/conf", "/etc/cp/data", "/etc/cp/watchdog", "/etc/cp/certs",
                            "/tmp", "/var/waf2_engine", "/run", "/var/cache/nginx",
                        })

    def test_default(self):
        docs = render("--set", "offline.gatewayIPv4=10.0.0.42", release="1edge")
        self.assertEqual(set(docs), {"Deployment", "ConfigMap", "PodDisruptionBudget", "Service", "NetworkPolicy"})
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

    def test_service_and_availability(self):
        docs = render("--set", "offline.gatewayIPv4=10.0.0.42")
        self.assertEqual({obj["metadata"]["name"] for obj in docs.values()}, {"hop-edge"})
        deployment = docs["Deployment"]["spec"]
        template = deployment["template"]
        labels = template["metadata"]["labels"]
        service = docs["Service"]["spec"]
        budget = docs["PodDisruptionBudget"]["spec"]
        self.assertEqual(service["selector"], labels)
        self.assertEqual(deployment["selector"]["matchLabels"], labels)
        self.assertEqual(budget["selector"]["matchLabels"], labels)
        self.assertEqual(budget["minAvailable"], 1)
        self.assertEqual(deployment["strategy"]["rollingUpdate"]["maxSurge"], 1)
        pod = template["spec"]
        anti = pod["affinity"]["podAntiAffinity"]
        rule, = anti["requiredDuringSchedulingIgnoredDuringExecution"]
        self.assertEqual(rule["topologyKey"], "kubernetes.io/hostname")
        self.assertEqual(rule["labelSelector"]["matchLabels"], labels)
        port, = service["ports"]
        self.assertEqual(port["port"], 443)
        nginx = next(c for c in pod["containers"] if c["name"] == "nginx")
        listener, = nginx["ports"]
        self.assertEqual(listener["name"], port["targetPort"])
        self.assertEqual(listener["containerPort"], 8443)
        self.assertIn("listen 8443 ssl;", docs["ConfigMap"]["data"]["nginx.conf"])

    def test_offline_requires_gateway(self):
        render(valid=False)
        render("--set", "learning.storage=store", valid=False)
        render("--set", "offline.enabled=null,offline.gatewayIPv4=10.0.0.42", valid=False)
        render("--set-string", "offline.enabled=false,offline.gatewayIPv4=10.0.0.42", valid=False)

    def test_hybrid_learning_and_trust(self):
        docs = render("--set", "offline.enabled=false,learning.merger=merge,learning.storage=store,trustBundle=public-roots")
        self.assertNotIn("NetworkPolicy", docs)
        self.assertNotIn("offline.json", docs["ConfigMap"]["data"])
        self.assertIn("private-ingress.private-gateway.svc:80", docs["ConfigMap"]["data"]["nginx.conf"])
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        agent = next(c for c in pod["containers"] if c["name"] == "agent")
        env = {item["name"]: item["value"] for item in agent["env"]}
        self.assertIn("/opt/seed/hybrid/", agent["args"][0])
        self.assertNotIn("HOP_OFFLINE", env)
        self.assertNotIn("dnsConfig", pod)
        self.assertEqual(env["LEARNING_HOST"], "merge")
        self.assertEqual(env["SHARED_STORAGE_HOST"], "store")
        trust, = [v["configMap"] for v in pod["volumes"] if v["name"] == "trust"]
        self.assertEqual(trust["name"], "public-roots")
        self.assertEqual(trust["items"], [{"key": "ca.crt", "path": "ca.crt"}])
        mount, = [m for m in agent["volumeMounts"] if m["name"] == "trust"]
        self.assertEqual(mount["mountPath"], "/opt/hop/ca.crt")
        self.assertTrue(mount["readOnly"])

    def test_disconnected(self):
        docs = render("--set", "offline.gatewayIPv4=10.0.0.42,offline.gatewayTargetPort=8080")
        pod = docs["Deployment"]["spec"]["template"]["spec"]
        self.assertEqual(pod["dnsPolicy"], "None")
        self.assertEqual(pod["dnsConfig"], {"nameservers": ["127.0.0.1"]})
        for c in pod["containers"]:
            self.assertEqual(c["imagePullPolicy"], "Never")
            self.assertIn("/dev/shm", [m["mountPath"] for m in c["volumeMounts"]])
        startup = pod["containers"][0]["args"][0]
        self.assertLess(startup.index("cp-nano-attachment-registration"), startup.index("mktemp /dev/shm/"))
        self.assertLess(startup.index("mktemp /dev/shm/"), startup.index("exec nginx"))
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

    def test_offline_inspection_limits(self):
        data = render("--set", "offline.gatewayIPv4=10.0.0.42")["ConfigMap"]["data"]
        self.assertNotIn("inspection.py", render("--set", "offline.enabled=false")["ConfigMap"]["data"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            helper = root / "inspection.py"
            helper.write_text(data["inspection.py"])
            spec = importlib.util.spec_from_file_location("inspection", helper)
            limits = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(limits)
            settings = root / "cp-nano-http-transaction-handler-conf.json"
            settings.write_text('{"HTTP manager":{"Fail Open Mode state":[{"value":true}],"other":123}}')
            limits.configure(root)
            manager = json.loads(settings.read_bytes())["HTTP manager"]
            self.assertEqual(manager["other"], 123)
            self.assertIs(manager["Fail Open Mode state"][0]["value"], False)
            actual = dict(fail_open_timeout=350, req_header_thread_timeout_msec=750, req_body_thread_timeout_msec=1000,
                          req_proccessing_timeout_msec=30000, is_fail_open_mode_enabled=0,
                          is_fail_open_mode_hold_enabled=0, nginx_inspection_mode=0, is_async_mode_enabled=0, min_retries_for_verdict=3)
            self.assertTrue(limits.matches(actual))
            for key in actual:
                self.assertFalse(limits.matches({k: v for k, v in actual.items() if k != key}))
                for value in (1, False, str(actual[key]), float(actual[key])):
                    self.assertFalse(limits.matches({**actual, key: value}))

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
                render("--set", "offline.gatewayIPv4=10.0.0.42," + v, valid=False)
        render("--set", "offline.gatewayIPv4=10.0.0.42", release="demo.foo", valid=False)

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
        self.assertEqual(rule["ports"], [{"protocol": "TCP", "port": 10080}])
        values = yaml.safe_load((ROOT / "examples/values.yaml").read_text())
        upstream = values["gateway"]
        self.assertEqual(upstream["namespace"], policy["metadata"]["namespace"])
        offline = values["offline"]
        self.assertNotIn("enabled", offline)
        self.assertIn(f"server {offline['gatewayIPv4']}:{upstream['port']};", doc["ConfigMap"]["data"]["nginx.conf"])
        self.assertEqual(doc["NetworkPolicy"]["spec"]["egress"][0]["ports"], rule["ports"])
        self.assertEqual(offline["gatewayTargetPort"], rule["ports"][0]["port"])
        for obj in (proxy, trust, route):
            self.assertEqual(obj["metadata"]["namespace"], gateway["metadata"]["namespace"])
        ref = gateway["spec"]["infrastructure"]["parametersRef"]
        self.assertEqual((ref["kind"], ref["name"]), ("EnvoyProxy", proxy["metadata"]["name"]))
        listener, = gateway["spec"]["listeners"]
        self.assertEqual(listener["protocol"], "HTTP")
        self.assertEqual(listener["port"], upstream["port"])
        self.assertEqual(listener["hostname"], values["host"])
        self.assertEqual(listener["allowedRoutes"]["namespaces"]["from"], "Same")
        self.assertEqual(route["spec"]["hostnames"], [listener["hostname"]])
        name = gateway["metadata"]["name"]
        self.assertEqual(route["spec"]["parentRefs"], [{"name": name, "sectionName": listener["name"]}])
        self.assertEqual(trust["spec"]["targetRefs"], [
            {"group": "gateway.networking.k8s.io", "kind": "Gateway", "name": name}
        ])

        def checksum(d):
            return d["Deployment"]["spec"]["template"]["metadata"]["annotations"]["checksum/config"]
        self.assertNotEqual(checksum(doc), checksum(render("--set", "offline.gatewayIPv4=10.0.0.43")))

    def test_model_contract(self):
        for option in ("offline.modelSecret=only-name", "offline.modelSHA256=" + "a" * 64,
                       "offline.modelSecret=app-tls,offline.modelSHA256=" + "a" * 64,
                       "offline.modelSecret=model,offline.modelSHA256=bad",
                       "offline.enabled=false,offline.pullImages=true",
                       "offline.enabled=false,offline.modelSecret=model,offline.modelSHA256=" + "b" * 64):
            render("--set", "offline.gatewayIPv4=10.0.0.42," + option, valid=False)

    def test_values_reference(self):
        def keys(mapping, prefix=""):
            for key, value in mapping.items():
                if isinstance(value, dict) and value:
                    yield from keys(value, prefix + key + ".")
                else:
                    yield prefix + key

        defaults = yaml.safe_load((CHART / "values.yaml").read_text())
        reference = (CHART / "README.md").read_text()
        documented = re.findall(r"^\| \`([^\`]+)\` \|", reference, re.MULTILINE)
        self.assertCountEqual(documented, list(keys(defaults)))

    def test_registry_trust(self):
        verify = runpy.run_path(str(ROOT / "scripts/check-images.py"))["verify"]
        pins = json.loads((CHART / "files/images.json").read_text())
        for mode in ("offline.enabled=false", "offline.gatewayIPv4=10.0.0.42"):
            docs = render("--set", mode)
            verify(docs.values(), pins)
            pod = docs["Deployment"]["spec"]["template"]["spec"]
            agent = pod["containers"][1]
            for bad in ("lookalike" + pins["agent"], pins["agent"].replace("zarinlab", "unknown"),
                        pins["nginx"], pins["agent"].split("@")[0] + "@sha256:" + "0" * 64):
                agent["image"] = bad
                with self.assertRaises(ValueError):
                    verify(docs.values(), pins)
                render("--set", mode + ",images.agent=" + bad,
                       valid=mode.startswith("offline.gateway") and bad.endswith(pins["agent"].split("@")[1]))
            agent["image"] = pins["agent"]
            pod["initContainers"] = [agent]
            with self.assertRaises(ValueError):
                verify(docs.values(), pins)

    def test_ci_images_match_chart(self):
        defaults = yaml.safe_load((CHART / "values.yaml").read_text())
        workflow = yaml.safe_load((ROOT / ".github/workflows/inspection.yml").read_text())
        pulls = []
        for step in workflow["jobs"]["verify"]["steps"]:
            pulls.extend(re.findall(r"^docker pull --platform linux/amd64 (\S+)$",
                                    step.get("run", ""), re.MULTILINE))
        self.assertCountEqual(pulls, defaults["images"].values())

    def test_relative_links(self):
        pages = [*ROOT.glob("*.md"), CHART / "README.md", *(ROOT / "docs").rglob("*.md")]
        # These guides use fenced examples and plain, unique ATX headings.
        prose = {p: re.sub(r"^```.*?^``` *$", "", p.read_text(), flags=re.M | re.S)
                 for p in pages}
        anchors = {}
        for page, body in prose.items():
            headings = re.findall(r"^#{1,6} +(.+)$", body, re.MULTILINE)
            anchors[page] = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                             for h in headings}

        for page, body in prose.items():
            for link in re.findall(r"\]\(([^)]+)\)", body):
                if link.startswith("https://"):
                    continue
                with self.subTest(page=page.relative_to(ROOT), link=link):
                    path, _, fragment = link.partition("#")
                    target = (page.parent / path).resolve() if path else page
                    self.assertTrue(target.is_relative_to(ROOT) and target.is_file())
                    if fragment:
                        self.assertIn(fragment, anchors.get(target, set()))

    def test_event(self):
        ev = dict(sourceIP="127.1.2.3", httpHostName=probe.HOST, httpMethod="GET",
                  httpUriPath=probe.BLOCK, securityAction="Prevent")
        encode = lambda obj: json.dumps({"eventData": obj})
        self.assertTrue(probe.accepted(encode(ev), ev["sourceIP"]))
        for k in ev:
            self.assertFalse(probe.accepted(encode({**ev, k: "different"}), ev["sourceIP"]))
        self.assertFalse(probe.accepted(b"bad", ev["sourceIP"]))

    def test_proxy_readiness(self):
        pod = render("--set", "offline.gatewayIPv4=10.0.0.42")["Deployment"]["spec"]["template"]["spec"]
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
        docs = render("--set", "offline.gatewayIPv4=10.0.0.42")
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
            sample.reset_mock()
            sample.side_effect = lambda: bool(g.write_text("two"))
            self.assertFalse(probe.verify())
            sample.assert_called_once_with()
            self.assertFalse(receipt.exists())


if __name__ == "__main__":
    unittest.main()
