#!/usr/bin/env bash
# Build an importable OCI archive and a matching Helm override, without pushing.
set -euo pipefail
out=${1:?output directory required}
name=ghcr.io/zarinlab/waf-hop-history
docker build --platform linux/amd64 --provenance=false -t "$name:local" -f images/history.Dockerfile .
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
skopeo copy "docker-daemon:$name:local" "oci:$tmp:$name:local"
digest=$(jq -er 'if (.manifests|length)==1 then .manifests[0].digest else error("expected one manifest") end' "$tmp/index.json")
jq --arg name "$name" --arg tag "sha-${digest#sha256:}" '
  .manifests[0].annotations = {
    "org.opencontainers.image.ref.name": $tag,
    "io.containerd.image.name": ($name + ":" + $tag)
  }' "$tmp/index.json" >"$tmp/index.new"
mv "$tmp/index.new" "$tmp/index.json"
[[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]
printf 'platform:\n  backup:\n    image: %s@%s\n' "$name" "$digest" > "$out/history.yaml"
trivy image --input "$tmp" --scanners vuln --format json -o "$tmp/report.json"
jq -e 'any(.Results[]; .Type=="alpine") and all(.Results[].Vulnerabilities[]?;
  .Severity!="MEDIUM" and .Severity!="HIGH" and .Severity!="CRITICAL")' "$tmp/report.json"
tar -cf "$out/history.tar" -C "$tmp" index.json oci-layout blobs
