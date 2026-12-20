#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/rendered"
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml > "$work/rendered/offline.yaml"
helm template edge chart/waf-hop --namespace inspection --set offline.enabled=false > "$work/rendered/hybrid.yaml"
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml \
    --set offline.modelSecret=private-model,offline.pullImages=true,offline.backendLabels.app=gateway \
    --set-string offline.modelSHA256=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
    > "$work/rendered/install.yaml"
python3 scripts/check-images.py "$work/rendered" "$work/trust" > "$work/images"
trivy config --skip-check-update --config-data "$work/trust" --format json -o "$work/manifests.json" "$work/rendered"
jq -e '([.Results[].Target] | sort) == ["hybrid.yaml","install.yaml","offline.yaml"]' "$work/manifests.json"
jq -c '.Results[] | .Target as $file | .Misconfigurations[]? | {file:$file,ID,Severity,Message}' "$work/manifests.json"
jq -c '.Results[] | {Target,MisconfSummary}' "$work/manifests.json"
test "$(wc -l < "$work/images")" -eq 2
while IFS= read -r image; do
    [[ "$image" =~ ^ghcr\.io/zarinlab/waf-hop-(agent|nginx)@sha256:[a-f0-9]{64}$ ]]
    report="$work/${BASH_REMATCH[1]}.json"
    docker pull --platform linux/amd64 "$image"
    trivy image --platform linux/amd64 --image-src docker --scanners vuln --format json -o "$report" "$image"
    jq -e 'any(.Results[]; .Type == "alpine")' "$report"
    jq -c '.Results[].Vulnerabilities[]? | {Severity,VulnerabilityID,PkgName,InstalledVersion,FixedVersion}' "$report"
done < "$work/images"
trivy version
python3 scripts/check-findings.py "$work/manifests.json" "$work/agent.json" "$work/nginx.json"
