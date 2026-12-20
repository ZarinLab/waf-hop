"""Require complete Trivy reports and enforce runtime severity thresholds."""
import json
from pathlib import Path
import sys


def check(manifests, agent, nginx):
    configs = manifests["Results"]
    if sorted(r["Target"] for r in configs) != ["hybrid.yaml", "install.yaml", "offline.yaml"]:
        raise ValueError("expected all three rendered configurations")
    failures = 0
    for result in configs:
        if result["Type"] != "kubernetes" or not result.get("MisconfSummary", {}).get("Successes"):
            raise ValueError("missing Kubernetes checks")
        failures += max(result["MisconfSummary"]["Failures"], len(result.get("Misconfigurations", [])))
    print(f"Kubernetes findings across all rendered configurations: {failures}")
    for report in (agent, nginx):
        if not any(r["Type"] == "alpine" for r in report["Results"]):
            raise ValueError("missing Alpine scan")
    if not any(r["Type"] == "gobinary" and r["Target"] == "etc/cp/bin/yq" for r in agent["Results"]):
        raise ValueError("missing agent CLI scan")
    blocked = 0
    medium_images = 0
    for report in (manifests, agent, nginx):
        for result in report["Results"]:
            for key in ("Misconfigurations", "Vulnerabilities"):
                for item in result.get(key, []):
                    if item["Severity"] in ("HIGH", "CRITICAL"):
                        blocked += 1
                    elif report is not manifests and item["Severity"] == "MEDIUM":
                        medium_images += 1
    print(f"Medium vulnerabilities in runtime images: {medium_images}")
    print(f"High or Critical findings in both workloads and images: {blocked}")
    return failures == 0 and blocked == 0 and medium_images == 0


if __name__ == "__main__":
    sys.exit(0 if check(*(json.loads(Path(arg).read_text()) for arg in sys.argv[1:])) else 1)
