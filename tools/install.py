"""Install one private, offline WAF Hop from a local chart and optional model."""
import argparse
import base64
import gzip
import hashlib
import io
import ipaddress
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tarfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def model_data(path):
    """Read only the root model, never unpack files to disk."""
    limit = 32 * 1024 * 1024
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, "Model input must be at most 32 MiB")
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            archive = stream.read(limit + 1)
        require(len(archive) <= limit, "Expanded archive exceeds 32 MiB")
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            models = []
            for i, member in enumerate(tar):
                require(i < 32 and member.isfile() and not member.sparse and
                        0 < member.size <= limit, "Unexpected model archive member")
                if member.name in ("waap.data", "./waap.data"):
                    models.append(member)
            require(len(models) == 1, "Expected exactly one root waap.data")
            raw = tar.extractfile(models[0]).read()
    data = json.loads(raw)
    require(isinstance(data, dict) and isinstance(data.get("model_version"), str)
            and all(isinstance(data.get(key), dict) and data[key]
                    for key in ("waap_signatures", "waap_scores", "waap_kw_type_map")),
            "Unrecognized waap.data")
    compressed = gzip.compress(raw, mtime=0)
    require(len(compressed) <= 1024 * 1024, "Compressed model exceeds Kubernetes Secret limit")
    return hashlib.sha256(raw).hexdigest(), base64.b64encode(compressed).decode("ascii")


def discover(service, slices, port):
    spec = service["spec"]
    ip = ipaddress.IPv4Address(spec["clusterIP"])
    require(spec["type"] == "ClusterIP" and not spec.get("externalIPs") and spec.get("selector")
            and any(ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8",
                    "172.16.0.0/12", "192.168.0.0/16")), "Expected a private, selector-backed ClusterIP")
    matches = [p for p in spec["ports"] if p["port"] == port and p["protocol"] == "TCP"]
    require(len(matches) == 1, "Choose a TCP Service port with --port")
    selected = matches[0]
    targets = set()
    for item in slices["items"]:
        if item["addressType"] != "IPv4":
            continue
        ready = [e for e in item["endpoints"] if e.get("conditions", {}).get("ready") is True]
        if not ready:
            continue
        require(any(ref["uid"] == service["metadata"]["uid"] for ref in item["metadata"].get("ownerReferences", []))
                and all(e.get("targetRef", {}).get("kind") == "Pod" for e in ready),
                "Expected only Service-owned pod endpoints")
        ports = [p["port"] for p in item["ports"] if p["protocol"] == "TCP"
                 and (p.get("name") or "") == (selected.get("name") or "")]
        require(len(ports) == 1 and type(ports[0]) is int, "Unresolved gateway target port")
        targets.update(ports)
    require(len(targets) == 1, "Expected ready gateway pods with one consistent TCP target port")
    target = targets.pop()
    require(isinstance(selected.get("targetPort"), str) or selected.get("targetPort", port) == target,
            "Service and EndpointSlice target ports disagree")
    return {"gatewayIPv4": str(ip), "gatewayTargetPort": target, "backendLabels": spec["selector"]}


def chart_path():
    here = Path(__file__).resolve().parent
    if here.name == "tools" and (here.parent / "chart/waf-hop/Chart.yaml").exists():
        return here.parent / "chart/waf-hop"
    packages = list(here.glob("waf-hop-*.tgz"))
    require(len(packages) == 1, "Place one verified waf-hop chart archive next to install.py")
    return packages[0]


def run(tool, *args, body=None, sensitive=False):
    options = dict(input=body, text=True, stdout=subprocess.PIPE,
                   stderr=subprocess.DEVNULL if sensitive else None, timeout=1000)
    if tool == "helm":
        result = subprocess.run(["helm", *args], **options)
    elif tool == "kubectl":
        result = subprocess.run(["kubectl", *args], **options)
    else:
        raise ValueError("Unsupported executable")
    require(result.returncode == 0, f"{tool} command failed")
    return result.stdout


def install(args):
    gateway_ns, name = args.gateway.split("/")
    for value in (gateway_ns, name, args.namespace, args.tls_secret, args.release):
        require(re.fullmatch("[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?", value), "Invalid resource name")
    require(args.host != "app.example.invalid" and args.context.strip() and args.context == args.context.strip(), "Specify a host and explicit context")
    kube = ["kubectl", "--context=" + args.context, "--request-timeout=30s"]
    get = [*kube, "-n", gateway_ns, "get"]
    service = json.loads(run(*get, "service", name, "-o", "json"))
    slices = json.loads(run(*get, "endpointslices.discovery.k8s.io", "-l",
                            "kubernetes.io/service-name=" + name, "-o", "json"))
    offline = discover(service, slices, args.port)
    offline["pullImages"] = args.pull_images
    values = {"host": args.host, "tlsSecret": args.tls_secret, "trustBundle": args.ca or "",
              "gateway": {"namespace": gateway_ns, "service": name, "port": args.port}, "offline": offline}
    if args.model:
        digest, encoded = model_data(args.model)
        offline.update(modelSecret="hop-model-" + secrets.token_hex(8), modelSHA256=digest)
    chart = str(chart_path())
    flags = [args.release, chart, "--namespace", args.namespace]
    for path in args.values:
        require(path.is_file(), "Expected a local Helm values file")
        flags.extend(["-f", str(path.resolve())])
    if args.tenant:
        values["platform"] = {"enabled": True, "tenant": args.tenant, "pullImages": args.pull_images}
    flags.extend(["-f", "-"])
    body = json.dumps(values)
    run("helm", "template", *flags, body=body)
    print(f"Context {args.context}, namespace {args.namespace}, release {args.release}")
    print(f"Private HTTPS for {args.host} -> HTTP {args.gateway}:{args.port}")
    print(json.dumps(offline, indent=2), flush=True)
    if args.tenant:
        print("Shared learning tenant:", args.tenant)
    for path in args.values:
        print("Additional Helm values:", path)
    if not args.apply:
        print("Preview only. Use --apply to install.")
        return
    version = run("helm", "version", "--template", "{{.Version}}").strip()
    require(version.startswith(("v3.", "v4.")), "Helm 3 or 4 required")
    rollback = "--atomic" if version.startswith("v3.") else "--rollback-on-failure"
    if args.model:
        releases = run("helm", "list", "--kube-context", args.context, "--namespace", args.namespace,
                       "--filter", "^" + args.release + "$", "--short")
        require(not releases.strip(), "Release already exists. Review upgrades separately.")
        secret = {"apiVersion": "v1", "kind": "Secret", "immutable": True,
                  "metadata": {"name": offline["modelSecret"], "namespace": args.namespace},
                  "data": {"waap.data.gz": encoded}}
        run(*kube, "-n", args.namespace, "create", "-f", "-", "-o", "name",
            body=json.dumps(secret), sensitive=True)
        print("Keep this separate Secret until no deployment references it:", offline["modelSecret"], flush=True)
    run("helm", "install", *flags, "--kube-context", args.context, rollback, "--wait", "--timeout", "15m",
        body=body)
    run("kubectl", "--context=" + args.context, "-n", args.namespace, "rollout", "status",
        "deployment/hop-" + args.release, "--timeout=15m")
    print(f"Ready. Test hop-{args.release}.{args.namespace}.svc:443 before changing traffic.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    options = ("context", "namespace", "host", "tls-secret", "gateway")
    for option in options:
        parser.add_argument("--" + option)
    parser.add_argument("--interactive", action="store_true", help="Prompt for site settings and shared learning")
    parser.add_argument("--tenant", help="Install the included SmartSync services with this stable UUID")
    parser.add_argument("-f", "--values", action="append", type=Path, default=[],
                        help="Additional trusted local Helm values, e.g. backup settings. Repeatable.")
    parser.add_argument("--port", type=int, default=80, help="HTTP Service port")
    parser.add_argument("--release", default="edge")
    parser.add_argument("--ca", help="ConfigMap with the private TLS CA in ca.crt")
    parser.add_argument("--model", type=Path, help="Trusted local open-appsec .tgz or raw waap.data")
    parser.add_argument("--pull-images", action="store_true", help="Let nodes fetch missing pinned images")
    parser.add_argument("--apply", action="store_true", help="Create a new release after validation")
    args = parser.parse_args()
    try:
        for option in options:
            attr = option.replace("-", "_")
            if not getattr(args, attr) and args.interactive:
                setattr(args, attr, input(option + ": ").strip())
            require(getattr(args, attr), "Missing --" + option)
        if args.interactive:
            if not args.tenant:
                args.tenant = input("Shared learning tenant UUID (blank for chart settings): ").strip()
            if not args.model:
                model = input("Advanced model path (blank for bundled model): ").strip()
                args.model = Path(model) if model else None
        install(args)
    except (OSError, EOFError, subprocess.TimeoutExpired, tarfile.TarError, json.JSONDecodeError, KeyError, TypeError, UnicodeError):
        sys.exit("Could not read a required tool, gateway or model. Check the inputs.")
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
