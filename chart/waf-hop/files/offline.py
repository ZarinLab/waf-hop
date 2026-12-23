"""Configure the preinstalled engine and run its data plane only."""
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path

# The isolated interpreter skips the script directory. Load only the
# sibling module from the same read-only configuration volume.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspection

CONF = Path("/etc/cp/conf")
WD = Path("/etc/cp/watchdog")
POLICY = Path("/opt/hop/offline.json")
SOURCE = Path("/ext/appsec/local_policy.yaml")
SOURCE_SHA = "4ae3e491bc0e8ae5d6b1fd09ff60e2af3def885b0d639fb0d3b4bb687b6c558c"
POLICY_SHA = "28fcec03e27674cc9e65706a14ea86b8f1ba3b45ae3978706ddc83535a0d4630"
LISTS = ("wd.services", "wd.container_services_startup", "wd.services.startup")
SERVICES = [
    "/etc/cp/attachmentRegistrator/cp-nano-attachment-registrator",
    "/etc/cp/agentCache/cp-nano-agent-cache",
]
DETAILS = {
    "Fog domain": "", "Agent ID": "", "Fog port": 0, "Tenant ID": "",
    "Profile ID": "", "Encrypted connection": False, "OpenSSL certificates directory": "",
    "Proxy": "", "Cluster ID": "", "Orchestration mode": "offline_mode", "Is Offline Mode": True,
}


PEERS = Path("/opt/hop/peers.json")
MODEL = CONF / "waap/waap.data"
SUPPLIED = Path("/opt/model/waap.data.gz")
BASIC_SHA = "fa59e952a0559376ba3b5a90211881a4b0bfd15f47dbb30101587c8365064e87"
MODEL_LIMIT = 32 * 1024 * 1024


def model_valid():
    expected = os.environ.get("HOP_MODEL_SHA256", BASIC_SHA)
    return MODEL.stat().st_size <= MODEL_LIMIT and hashlib.sha256(MODEL.read_bytes()).hexdigest() == expected


def prepare_model():
    # The seed has just been recopied, including on a container restart.
    if "HOP_MODEL_SHA256" in os.environ:
        with gzip.open(SUPPLIED, "rb") as stream:
            raw = stream.read(MODEL_LIMIT + 1)
        if len(raw) > MODEL_LIMIT or hashlib.sha256(raw).hexdigest() != os.environ["HOP_MODEL_SHA256"]:
            raise ValueError("model exceeds size limit or does not match the pinned digest")
        model = json.loads(raw)
        if not isinstance(model, dict) or not all(isinstance(model.get(k), dict) and model[k]
                for k in ("waap_signatures", "waap_scores", "waap_kw_type_map")):
            raise ValueError("invalid model format")
        MODEL.write_bytes(raw)
    if not model_valid():
        raise ValueError("installed model mismatch")


def learning(start=False):
    if not PEERS.is_file():
        return
    import socket
    import subprocess
    import sys
    import time
    sys.path.insert(0, "/opt/hop")
    import relay
    peers = relay.config()
    # The file protocol needs local IDs. No orchestrator is started.
    DETAILS.update({"Agent ID": peers["agent"], "Tenant ID": peers["tenant"],
                    "Orchestration mode": "hybrid_mode", "Is Offline Mode": False})
    if start:
        marker = Path("/tmp/relay-ready")
        marker.unlink(missing_ok=True)
        proc = subprocess.Popen(["python3", "-I", "/opt/hop/relay.py"])
        for _ in range(2100):
            if proc.poll() is not None:
                raise RuntimeError("learning relay exited")
            if marker.is_file():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("learning relay timed out")
    with socket.create_connection(relay.LISTEN, 2):
        pass


def load_policy():
    native = POLICY.read_bytes()
    if (hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA or
            hashlib.sha256(native).hexdigest() != POLICY_SHA):
        raise ValueError("offline policy and source must match the reviewed pair")
    return json.loads(native)


def installed():
    if not model_valid():
        return False
    learning()
    policy = load_policy()
    if json.loads((CONF / "agent_details.json").read_bytes()) != DETAILS:
        return False
    if (WD / "wd.services").read_text().splitlines() != SERVICES:
        return False
    # The watchdog consumes startup entries and adds the local handler dynamically.
    allowed = set(SERVICES + ["/etc/cp/HttpTransactionHandler/cp-nano-http-transaction-handler"])
    if any(set((WD / name).read_text().splitlines()) - allowed for name in LISTS[1:]):
        return False
    if not inspection.verified():
        return False
    return all(json.loads((CONF / name / (name + ".policy")).read_bytes()) == section
               for name, section in policy.items() if name != "version")


def configure():
    for path in CONF.glob("cp-nano-*-conf.json"):
        config = json.loads(path.read_bytes())
        if "Debug" in config:
            for group in config["Debug"]:
                group["Streams"] = [s for s in group["Streams"] if s.get("Output") != "FOG"]
        else:
            config["Mainloop"] = {"Report Startup Event": [{"value": False}]}
            config["Config Component"] = {"Periodic Registration Refresh": [{"value": False}]}
            config["metric"] = {k: [{"value": False}] for k in (
                "genericMetricInitEnable", "fogMetricSendEnable", "aiopsMetricSendEnable")}
            if "HTTP manager" in config:
                config["HTTP manager"].update({
                    "Attachment debug level": [{"value": "error"}],
                    "Fail Open Mode state": [{"value": False}],
                    "NGINX registration thread timeout msec": [{"value": 1000}],
                })
        path.write_text(json.dumps(config))
    inspection.configure(CONF)


def main():
    Path("/state/verified").unlink(missing_ok=True)
    policy = load_policy()
    prepare_model()
    # Keep only the two service links through relay startup.
    links = {}
    if PEERS.is_file():
        for role in ("merger", "storage"):
            ip, name = json.loads(PEERS.read_bytes())[role]
            if not ip:
                variable = name.split(".")[0].upper().replace("-", "_") + "_SERVICE_HOST"
                links[variable] = os.environ[variable]
    os.environ.clear()
    os.environ.update(links)
    # Some releases still poll for tuning decisions in offline mode.
    # Keep those optional clients on an unused loopback address.
    os.environ.update(PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                      HOME="/tmp", registered_server="NGINX", OPENAPPSEC_NANO_AGENT="TRUE",
                      LOCAL_TUNING_ENABLED="false", TUNING_HOST="127.0.0.2",
                      SHARED_STORAGE_HOST="127.0.0.2", LEARNING_HOST="127.0.0.2")
    learning(start=True)
    for key in links:
        del os.environ[key]
    configure()
    if Path("/opt/observer/settings.py").is_file():
        import sys
        sys.path.insert(0, "/opt/observer")
        import settings
        settings.enable(CONF)
    (CONF / "agent_details.json").write_text(json.dumps(DETAILS))
    for name, section in policy.items():
        if name != "version":
            (CONF / name).mkdir(exist_ok=True)
            (CONF / name / (name + ".policy")).write_text(json.dumps(section))
    # The registration service launches the transaction handler for NGINX.
    # No orchestration, update, log forwarding or remote management processes.
    for name in LISTS:
        (WD / name).write_text("".join(s + "\n" for s in SERVICES))
    if not os.access("/dev/shm", os.W_OK):
        raise PermissionError("shared memory is not writable")
    (WD / "wd.services.stop").touch()
    (WD / "wd.startup").touch()
    os.execv("/bin/sh", ["sh", str(WD / "cp-nano-watchdog")])


if __name__ == "__main__":
    main()
