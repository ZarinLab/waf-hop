#!/usr/bin/env bash
# Build an importable OCI archive and a matching Helm override, without pushing.
set -euo pipefail
out=${1:?output directory required}
component=${2:-history}
case "$component" in
    history) build=(-f images/history.Dockerfile .) ;;
    tuning) build=(images/tuning) ;;
    *) exit 2 ;;
esac
name=ghcr.io/zarinlab/waf-hop-$component
docker build --platform linux/amd64 --provenance=false -t "$name:local" "${build[@]}"
if [[ "$component" == tuning ]]; then scripts/test-tuning.sh "$name:local"; fi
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
if [[ "$component" == tuning ]]; then
    printf 'tuning:\n  image: %s@%s\n' "$name" "$digest" > "$out/tuning.yaml"
else
    printf 'platform:\n  backup:\n    image: %s@%s\n' "$name" "$digest" > "$out/history.yaml"
fi
trivy image --input "$tmp" --scanners vuln --format json -o "$tmp/report.json"
jq -e 'any(.Results[]; .Type=="alpine") and all(.Results[].Vulnerabilities[]?;
  .Severity!="MEDIUM" and .Severity!="HIGH" and .Severity!="CRITICAL")' "$tmp/report.json"
if [[ "$component" == tuning ]]; then
    jq -e 'any(.Results[]; .Type=="gobinary")' "$tmp/report.json"
fi
tar -cf "$out/$component.tar" -C "$tmp" index.json oci-layout blobs
