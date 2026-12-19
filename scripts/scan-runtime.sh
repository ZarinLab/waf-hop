#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/rendered"
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml > "$work/rendered/offline.yaml"
helm template edge chart/waf-hop --namespace inspection --set offline.enabled=false > "$work/rendered/hybrid.yaml"
trivy config --skip-check-update --format json -o "$work/manifests.json" "$work/rendered"
jq -e '([.Results[].Target] | sort) == ["hybrid.yaml","offline.yaml"]' "$work/manifests.json"
jq -c '.Results[] | .Target as $file | .Misconfigurations[]? | {file:$file,ID,Severity,Message}' "$work/manifests.json"
jq -r '.Results[] | .Target as $file | .Misconfigurations[]? |
    select(.Severity == "HIGH" or .Severity == "CRITICAL") | [$file,.Severity,.ID,.Message] | @tsv' \
    "$work/manifests.json" > "$work/findings"

awk '$1 == "image:" {gsub(/"/,"",$2);print $2}' "$work"/rendered/*.yaml | LC_ALL=C sort -u > "$work/images"
test "$(wc -l < "$work/images")" -eq 2
while IFS= read -r image; do
    [[ "$image" =~ ^ghcr.io/openappsec/(agent|nginx-attachment)@sha256:[a-f0-9]{64}$ ]]
    docker pull --platform linux/amd64 "$image"
    trivy image --platform linux/amd64 --image-src docker --scanners vuln --format json -o "$work/image.json" "$image"
    jq -e 'any(.Results[]; .Type == "alpine")' "$work/image.json"
    jq -c '.Results[].Vulnerabilities[]? | {Severity,VulnerabilityID,PkgName,InstalledVersion,FixedVersion}' "$work/image.json"
    jq -r --arg img "$image" '.Results[].Vulnerabilities[]? |
        select(.Severity == "HIGH" or .Severity == "CRITICAL") |
        [$img,.Severity,.VulnerabilityID,.PkgName,.InstalledVersion] | @tsv' "$work/image.json" >> "$work/findings"
done < "$work/images"
trivy version
# Exact comparisons preserve duplicate findings. Critical findings always fail.
python3 scripts/check-findings.py "$work/findings"
