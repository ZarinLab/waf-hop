"""Install the pinned local engine and run its data plane only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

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


def load_policy():
    native = POLICY.read_bytes()
    if (hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA or
            hashlib.sha256(native).hexdigest() != POLICY_SHA):
        raise ValueError("offline policy and source must match the reviewed pair")
    return json.loads(native)


def installed():
    policy = load_policy()
    if json.loads((CONF / "agent_details.json").read_bytes()) != DETAILS:
        return False
    if (WD / "wd.services").read_text().splitlines() != SERVICES:
        return False
    # The watchdog consumes startup entries and adds the local handler dynamically.
    allowed = set(SERVICES + ["/etc/cp/HttpTransactionHandler/cp-nano-http-transaction-handler"])
    if any(set((WD / name).read_text().splitlines()) - allowed for name in LISTS[1:]):
        return False
    config = json.loads(Path("/dev/shm/cp_nano_http_attachment_conf").read_bytes())
    if any(config.get(key) != 0 for key in ("is_fail_open_mode_enabled", "is_fail_open_mode_hold_enabled")):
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


def main():
    Path("/state/verified").unlink(missing_ok=True)
    policy = load_policy()
    os.environ.clear()
    # Some releases still poll for tuning decisions in offline mode.
    # Keep those optional clients on an unused loopback address.
    os.environ.update(PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                      HOME="/root", registered_server="NGINX", OPENAPPSEC_NANO_AGENT="TRUE",
                      LOCAL_TUNING_ENABLED="false", TUNING_HOST="127.0.0.2",
                      SHARED_STORAGE_HOST="127.0.0.2", LEARNING_HOST="127.0.0.2")
    os.chdir("/nano-service-installers")
    subprocess.run(["./install-cp-nano-agent.sh", "--install", "--container_mode",
                    "--skip_registration", "--offline_mode", "--ignore", "all"], check=True)
    subprocess.run(["./install-cp-nano-attachment-registration-manager.sh", "--install"], check=True)
    subprocess.run(["./install-cp-nano-agent-cache.sh", "--install"], check=True)
    subprocess.run(["./install-cp-nano-service-http-transaction-handler.sh", "--install"], check=True)
    configure()
    (CONF / "agent_details.json").write_text(json.dumps(DETAILS))
    for name, section in policy.items():
        if name != "version":
            (CONF / name).mkdir(exist_ok=True)
            (CONF / name / (name + ".policy")).write_text(json.dumps(section))
    # The registration service launches the transaction handler for NGINX.
    # No orchestration, update, log forwarding or remote management processes.
    for name in LISTS:
        (WD / name).write_text("".join(s + "\n" for s in SERVICES))
    Path("/dev/shm").chmod(0o1777)
    (WD / "wd.services.stop").touch()
    (WD / "wd.startup").touch()
    os.execv("/etc/cp/watchdog/cp-nano-watchdog", ["cp-nano-watchdog"])


if __name__ == "__main__":
    main()
