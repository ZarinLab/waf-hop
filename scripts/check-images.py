"""Validate every image before supplying Trivy with registry trust data."""
import json
from pathlib import Path
import re
import sys

import yaml

PINS = Path(__file__).resolve().parents[1] / "chart/waf-hop/files/images.json"


def verify(documents, pins):
    if set(pins) != {"agent", "nginx"}:
        raise ValueError("expected the reviewed image pair")
    for role, image in pins.items():
        if not re.fullmatch(r"ghcr\.io/zarinlab/waf-hop-" + role + r"@sha256:[a-f0-9]{64}", image):
            raise ValueError("unexpected image origin or digest format")
    workloads = []
    for doc in documents:
        if doc["kind"] == "Deployment":
            workloads.append(doc["spec"]["template"]["spec"])
        elif doc["kind"] not in {"Service", "NetworkPolicy", "PodDisruptionBudget", "ConfigMap"}:
            raise ValueError("unreviewed resource")
    pod, = workloads
    if pod.get("initContainers") or pod.get("ephemeralContainers"):
        raise ValueError("unexpected additional containers")
    containers = pod["containers"]
    if len(containers) != len(pins) or {c["name"]: c["image"] for c in containers} != pins:
        raise ValueError("rendered images differ from the reviewed pair")


if __name__ == "__main__":
    rendered, output = map(Path, sys.argv[1:])
    reviewed = json.loads(PINS.read_text())
    for mode in ("offline", "hybrid", "install"):
        verify(yaml.safe_load_all((rendered / f"{mode}.yaml").read_text()), reviewed)
    # KSV-0125 only checks registry suffixes. Trust this host for this scan
    # after matching each complete reference, including role and digest.
    output.mkdir()
    (output / "data.json").write_text(json.dumps({"ksv0125": {"trusted_registries": ["ghcr.io"]}}))
    print(*reviewed.values(), sep="\n")
