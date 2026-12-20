"""Exercise the rendered offline pod with only loopback and preloaded images."""
import argparse
import base64
import runpy
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

import clock_check
from check import render


def docker(*args, ok=True):
    result = subprocess.run(["docker", *args], text=True, stdout=subprocess.PIPE,
                            check=ok, timeout=100)
    return result.stdout.strip() if ok else result.returncode


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait_for(test, timeout, message):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if test():
            return
        time.sleep(1)
    raise TimeoutError(message)


def restrictions(container, group):
    context = container["securityContext"]
    require(context["runAsNonRoot"] and context["runAsUser"] > 10000, "invalid runtime user")
    require(context["capabilities"] == {"drop": ["ALL"]}, "unexpected capabilities")
    require(context["readOnlyRootFilesystem"] and not context["allowPrivilegeEscalation"],
            "insecure runtime")
    return ["--read-only", "--security-opt=no-new-privileges", "--cap-drop=ALL",
            f"--user={context['runAsUser']}:{context['runAsGroup']}", f"--group-add={group}",
            "--cpus=" + container["resources"]["limits"]["cpu"]]


def check_restart(agent, group, entrypoint):
    # Run only the rendered initialization commands, twice on the same volumes.
    # A fresh pod alone cannot detect attempts to overwrite the watchdog link.
    setup, start, rest = agent["args"][0].partition(entrypoint)
    require(start and not rest.strip(), "review agent restart fixture")
    volumes = [m["mountPath"] for m in agent["volumeMounts"] if not m.get("readOnly")]
    docker("run", "--rm", "--pull=never", "--network=none", "--platform=linux/amd64",
           *restrictions(agent, group),
           *(f"--tmpfs={path}:gid={group},mode=2770" for path in volumes),
           "--entrypoint", "/bin/sh", agent["image"],
           "-ec", setup + setup + "test -x /etc/cp/watchdog/cp-nano-watchdog")
    print("Repeated initialization verified on reused volumes", flush=True)


def check_readonly_ipc(nginx, prefix, group):
    # The registrar socket exists, but a late mount denied the worker writes.
    # Use separate scratch space so the negative test cannot change admission.
    result = subprocess.run([
        "docker", "run", "--rm", "--pull=never", "--network=none", "--platform=linux/amd64",
        *restrictions(nginx, group), "--ipc=none",
        "--mount", f"type=volume,src={prefix}-ipc,dst=/dev/shm,readonly,volume-nocopy",
        "--tmpfs", f"/state:gid={group},mode=2770", "--tmpfs", f"/run:gid={group},mode=2770",
        "--entrypoint", nginx["command"][0], nginx["image"], *nginx["command"][1:], *nginx["args"]
    ], capture_output=True, text=True, timeout=15)
    require(result.returncode == 1 and "shared memory is not writable" in result.stderr,
            f"unexpected IPC check result {result.returncode} {result.stderr[-500:]}")
    print("Unwritable shared memory rejected before NGINX startup", flush=True)


def run(root, prefix, mode, library, model):
    flags = "offline.gatewayIPv4=10.0.0.42,trustBundle=local-ca"
    if mode == "local":
        flags += (",localLearning.enabled=true,localLearning.clientSecret=learning-client,"
                  "localLearning.storageIPv4=10.0.0.43,localLearning.mergerIPv4=10.0.0.44,"
                  "localLearning.tenant=" + str(uuid.uuid4()))
    if model:
        installer = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/install.py"))
        digest, encoded = installer["model_data"](model)
        flags += ",offline.modelSecret=private-model,offline.modelSHA256=" + digest
        directory = root / "model"
        directory.mkdir()
        # Accessible only inside the private temp directory and read-only agent mount.
        (directory / "waap.data.gz").write_bytes(base64.b64decode(encoded))
        (directory / "waap.data.gz").chmod(0o444)
    docs = render("--set", flags)
    pod = docs["Deployment"]["spec"]["template"]["spec"]
    nginx, agent = pod["containers"]
    group = pod["securityContext"]["fsGroup"]
    check_restart(agent, group, "exec python3 -I /opt/hop/offline.py")
    hybrid = render("--set", "offline.enabled=false")["Deployment"]["spec"]["template"]["spec"]
    hybrid_agent = hybrid["containers"][1]
    require(hybrid_agent["image"] == agent["image"], "unexpected hybrid image")
    check_restart(hybrid_agent, hybrid["securityContext"]["fsGroup"], "exec /bin/sh /etc/cp/watchdog/cp-nano-watchdog")
    data = docs["ConfigMap"]["data"]
    # Substitute only the private Service address for the isolated test backend.
    require(data["nginx.conf"].count("10.0.0.42:80") == 1, "unexpected upstream")
    data["nginx.conf"] = data["nginx.conf"].replace("10.0.0.42:80", "127.0.0.1:80")
    if mode == "local":
        # Simulated peers share this network namespace. Give the proxy its own address.
        require(data["nginx.conf"].count("listen 8443 ") == 2, "unexpected listeners")
        data["nginx.conf"] = data["nginx.conf"].replace("listen 8443 ", "listen 127.0.0.1:8443 ")
    fixture = clock_check.prepare(root, data, library) if mode == 'clock' else []
    for name, contents in data.items():
        (root / name).write_text(contents)
    (root / "resolv.conf").write_text("nameserver " + pod["dnsConfig"]["nameservers"][0] + "\n")
    tls = root / "tls"
    tls.mkdir()
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-subj", "/CN=app.example.invalid", "-addext", "subjectAltName=DNS:app.example.invalid",
                    "-keyout", tls / "tls.key", "-out", tls / "tls.crt", "-days", "4000" if fixture else "1"],
                   check=True, stderr=subprocess.DEVNULL)
    (root / "ca.crt").write_bytes((tls / "tls.crt").read_bytes())
    # Linux bind mounts preserve the host runner's UID. Reproduce the chart's
    # root-owned Secret and writable emptyDir group before either workload runs.
    docker("run", "--rm", "--pull=never", "--platform=linux/amd64", "--network=none",
           "--security-opt=no-new-privileges", "--cap-drop=ALL", "--cap-add=DAC_OVERRIDE",
           "--user=0:0", "--cap-add=CHOWN", "-v", f"{prefix}-ipc:/ipc", "-v", f"{prefix}-state:/state",
           "-v", f"{tls}:/source:ro", "-v", f"{prefix}-tls:/tls", "--entrypoint", "sh",
           agent["image"], "-ec", "umask 077; cp /source/tls.crt /source/tls.key /tls/; "
           f"chgrp {group} /tls/tls.* /state /ipc; chmod 0440 /tls/tls.*; chmod 2770 /state /ipc")
    net = prefix + "-net"
    docker("run", "-d", "--pull=never", "--network=none", "--name", net,
           "--sysctl", "net.ipv6.conf.default.router_solicitations=0",
           "-v", f"{Path(__file__).resolve().with_name('observe.py')}:/observe.py:ro",
           "--platform=linux/amd64", "--cap-drop=ALL", "--user=0:0", "--cap-add=NET_RAW",
           "--cap-add=NET_BIND_SERVICE", "--security-opt=no-new-privileges",
           "--entrypoint", "python3", agent["image"], "/observe.py")
    # Route even hard-coded public destinations back to the packet observer.
    # Only this short-lived setup process can change the isolated namespace.
    docker("run", "--rm", "--pull=never", "--platform=linux/amd64", "--network=container:" + net,
           "--cap-drop=ALL", "--user=0:0", "--cap-add=NET_ADMIN", "--security-opt=no-new-privileges",
           "--entrypoint", "sh", agent["image"], "-ec",
           "ip link add sink type dummy; ip addr add 192.0.2.2/32 dev sink; "
           "ip -6 addr add 2001:db8::2/128 dev sink; ip link set sink up; "
           "ip route add default dev sink; ip -6 route add default dev sink; sleep 3")
    if mode == "local":
        client = root / "learning-client"
        client.mkdir()
        ident = root / "pod-identity"
        ident.mkdir()
        (ident / "uid").write_text(str(uuid.uuid4()))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-subj", "/CN=test", "-addext",
                        "subjectAltName=DNS:waf-learning-svc.inspection.svc,DNS:waf-shared-storage-svc.inspection.svc",
                        "-keyout", client / "tls.key", "-out", client / "tls.crt", "-days", "1"],
                       check=True, stderr=subprocess.DEVNULL)
        (client / "ca.crt").write_bytes((client / "tls.crt").read_bytes())
        # The parent is a private temporary directory. Give the disposable
        # test identity to the non-root test process through its bind mount.
        (client / "tls.key").chmod(0o444)
        docker("run", "--rm", "--pull=never", "--platform=linux/amd64", "--network=container:" + net,
               "--cap-drop=ALL", "--user=0:0", "--cap-add=NET_ADMIN", "--security-opt=no-new-privileges",
               "--entrypoint", "sh", agent["image"], "-ec",
               "ip addr add 10.0.0.43/32 dev lo; ip addr add 10.0.0.44/32 dev lo")
        docker("run", "-d", "--pull=never", "--platform=linux/amd64", "--name", prefix + "-peers",
               "--network=container:" + net, "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "-v", f"{client}:/test:ro", "-v", f"{Path(__file__).resolve().parents[1]}/tests/local_peers.py:/peers.py:ro",
               "--entrypoint", "python3", agent["image"], "/peers.py")
        wait_for(lambda: docker("exec", prefix + "-peers", "test", "-f", "/tmp/test-peers", ok=False) == 0,
                 15, "learning test peers failed")
        docker("exec", net, "touch", "/tmp/local-test")
    docker("exec", net, "touch", "/tmp/routes")
    wait_for(lambda: docker("exec", net, "test", "-f", "/tmp/ready", ok=False) == 0,
             10, "network observer not ready")
    start = time.monotonic()
    for container in (agent, nginx):
        if container is nginx and mode == "cold":
            # Start NGINX late against a root-owned, group-writable emptyDir.
            owner = prefix + "-agent"
            wait_for(lambda: docker("exec", owner, "test", "-S",
                                    "/dev/shm/check-point/cp-nano-attachment-registration", ok=False) == 0,
                     90, "registrar failed to start")
            check_readonly_ipc(nginx, prefix, group)
        args = ["run", "-d", "--pull=never", "--platform=linux/amd64", "--ipc=none",
                "--network=container:" + net, *restrictions(container, group),
                "--name", prefix + "-" + container["name"], "-v", f"{root}/resolv.conf:/etc/resolv.conf:ro"]
        args.extend(fixture)
        for var in container.get("env", []):
            args += ["-e", var["name"] + "=" + var["value"]]
        for mount in container["volumeMounts"]:
            name, path = mount["name"], mount["mountPath"]
            if name == "tls":
                args += ["-v", f"{prefix}-tls:{path}:ro"]
            elif mount.get("readOnly"):
                src = root / mount.get("subPath", name)
                args += ["-v", f"{src}:{path}:ro"]
            elif name in ("ipc", "state"):
                # Kubernetes emptyDir mounts never copy the image directory.
                args += ["--mount", f"type=volume,src={prefix}-{name},dst={path},volume-nocopy"]
            else:
                args += ["--tmpfs", f"{path}:gid={group},mode=2770"]
        entry, *command = container["command"]
        docker(*args, "--entrypoint", entry, container["image"], *command, *container["args"])

    def probe(container):
        return docker("exec", prefix + "-" + container["name"],
                      *container["readinessProbe"]["exec"]["command"], ok=False) == 0

    def status(path="/application"):
        return docker("exec", prefix + "-agent", "python3", "-B", "-c",
                      'import sys; sys.path.insert(0,"/opt/hop"); import check; '
                      'print(check.request(sys.argv[1],"127.1.1.1")[0])', path)

    def proxy_started():
        for role in ("nginx", "agent", "net"):
            name = prefix + "-" + role
            if docker("inspect", "--format", "{{.State.Running}}", name) != "true":
                # These containers only handle synthetic test data.
                if not model:
                    docker("logs", "--tail", "10", name, ok=False)
                raise RuntimeError(f"{role} exited during startup")
        return docker("exec", prefix + "-nginx", "test", "-f", "/run/nginx.pid", ok=False) == 0

    wait_for(proxy_started, 105, "proxy failed to start")
    if mode == "local":
        docker("exec", prefix + "-agent", "python3", "-I", "-c", """
import http.client
from pathlib import Path
token = Path('/etc/cp/data/data3.a').read_text()
for auth, code in [('', 401), ('Bearer ' + token, 200)]:
    conn = http.client.HTTPConnection('127.0.0.2', 80, timeout=5)
    conn.request('GET', '/api/fixture', headers={'Authorization':auth})
    response = conn.getresponse()
    assert response.status == code
    if code == 200:
        assert response.read() == b'ok'
    conn.close()
""")
        docker("exec", prefix + "-peers", "test", "!", "-e", "/tmp/leaked")
    require(not probe(nginx), "premature admission")
    proxy = prefix + "-nginx"
    for container in (agent, nginx):
        name = prefix + "-" + container["name"]
        fields = dict(line.split(":", 1) for line in docker("exec", name, "cat", "/proc/1/status").splitlines())
        for field, key in (("Uid", "runAsUser"), ("Gid", "runAsGroup")):
            require(fields[field].split() == [str(container["securityContext"][key])] * 4, field)
        require(all(int(fields[k], 16) == 0 for k in ("CapEff", "CapPrm", "CapBnd")), "capabilities")
        require(fields["NoNewPrivs"].strip() == "1", "privilege escalation")
        docker("exec", name, "test", "-w", "/dev/shm")
    docker("exec", prefix + "-agent", "test", "!", "-e", "/tls/tls.key")
    require(docker("exec", proxy, "stat", "-c", "%u:%g:%a", "/tls/tls.key") == f"0:{group}:440",
            "unexpected TLS key permissions")
    print("Non-root processes, zero capabilities and group-owned volumes verified", flush=True)
    wait_for(lambda: probe(agent), 100, "local inspection failed")
    docker("exec", proxy, "test", "-s", "/dev/shm/attachment-metadata")
    require(status() == "503", "gateway accessible before proxy qualification")
    require(probe(nginx), "proxy failed to qualify")
    def route_checks():
        require(status() == "200", "gateway unavailable")
        # Exercise the policy's 4096-byte URL limit on an ordinary application route.
        require(status("/application/" + "a" * 4200) == "403", "oversized URL reached gateway")

    def requalify():
        require(status() == "503", "stale proof survived clock advance")
        require(probe(agent) and probe(nginx), "requalification failed")
        route_checks()

    route_checks()
    print("Cold admission verified with three fresh Prevent events and allow controls", flush=True)
    if fixture:
        clock_check.exercise(root, prefix, docker, requalify)
    else:
        for _ in range(3):
            time.sleep(20)
            require(probe(agent) and probe(nginx), "renewal failed")
    target = "waap.data" if model else "waap.policy"
    docker("exec", prefix + "-agent", "sh", "-ec", "echo '{}' > /etc/cp/conf/waap/" + target)
    require(not probe(agent) and not probe(nginx) and status() == "503", f"{target} loss did not close admission")
    docker("exec", net, "touch", "/tmp/finish")
    require(docker("wait", net) == "0", "network observer failed")
    stats = json.loads(docker("logs", net))
    print(f"Observed {time.monotonic() - start:.1f}s", stats)
    expected = 1 + len(clock_check.DAYS) if fixture else 1
    require(stats["hits"] == ["/application"] * expected, "unexpected upstream requests")
    require(stats["packets"] > 0 and not any(stats[k] for k in ("dns", "external", "https", "drops")),
            "unexpected traffic or missing capture")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("cold", "clock", "local"), default="cold")
    parser.add_argument("--model", type=Path, help="Test a trusted local model in isolation")
    parser.add_argument("--clock-library", type=Path, help="Cross-compiled tests/clock.c for Linux amd64")
    options = parser.parse_args()
    if options.clock_library and options.mode != "clock":
        parser.error("--clock-library requires --mode clock")
    prefix = "hop-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
        try:
            for name in ("ipc", "state", "tls"):
                docker("volume", "create", prefix + "-" + name)
            run(Path(tmp).resolve(), prefix, options.mode, options.clock_library, options.model)
        finally:
            docker("rm", "-f", *(prefix + "-" + n for n in ("nginx", "agent", "peers", "net")), ok=False)
            docker("volume", "rm", prefix + "-ipc", prefix + "-state", prefix + "-tls", ok=False)
