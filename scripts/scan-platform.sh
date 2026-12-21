#!/usr/bin/env bash
# Validate exact origins before adding GHCR to Trivy's registry allow list.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/rendered" "$work/trust"
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml -f examples/platform.yaml \
    -f examples/backup.yaml -f examples/tuning.yaml --set tuning.cilium=true >"$work/rendered/platform.yaml"
python3 -B tests/test_platform.py
printf '%s\n' '{"ksv0125":{"trusted_registries":["ghcr.io"]}}' >"$work/trust/data.json"
trivy config --skip-check-update --config-data "$work/trust" --format json -o "$work/report.json" "$work/rendered"
jq -c '.Results[].Misconfigurations[]? | {ID,Severity,Message}' "$work/report.json"
jq -e '(.Results|length)==1 and all(.Results[]; .Type=="kubernetes" and .MisconfSummary.Successes>0
  and .MisconfSummary.Failures==0 and (.Misconfigurations|length)==0)' "$work/report.json"
for role in merger storage; do
    image=$(jq -r --arg key "$role" '.[$key]' chart/waf-hop/charts/platform/files.json)
    docker pull --platform linux/amd64 "$image"
    trivy image --platform linux/amd64 --image-src docker --scanners vuln --format json -o "$work/$role.json" "$image"
    jq -e 'any(.Results[]; .Type=="alpine") and any(.Results[]; .Type=="gobinary") and
        all(.Results[].Vulnerabilities[]?; .Severity!="MEDIUM" and .Severity!="HIGH" and .Severity!="CRITICAL")' "$work/$role.json"
done
