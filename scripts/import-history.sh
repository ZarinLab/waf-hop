#!/usr/bin/env bash
# On an eligible containerd node, after verifying the release checksums.
set -euo pipefail
archive=${1:?provide the verified history.tar}
values=${2:?provide the matching history.yaml}
ref=$(awk '$1 == "image:" {print $2}' "$values")
[[ "$ref" =~ ^ghcr\.io/zarinlab/waf-hop-(history|tuning)@sha256:[a-f0-9]{64}$ ]]
digest=${ref#*@}
# An implicit import-YYYY-MM-DD alias can be absent from the CRI image store
# even when inspecti resolves the manifest. Use the repository for every name.
flags=(--base-name "${ref%@*}" --digests)
if ctr -n k8s.io images import --help | grep -F -- '--local' >/dev/null; then
    flags+=(--local)
fi
ctr -n k8s.io images import "${flags[@]}" "$archive" >/dev/null
# Some containerd versions register only a tag and a bare content digest.
# Give CRI the exact fully qualified name used by Kubernetes.
source_name=$(ctr -n k8s.io images ls | awk -v digest="$digest" '$3==digest && !found {print $1; found=1}')
if [[ -z "$source_name" ]]; then
    echo "Imported image does not match $digest" >&2
    ctr -n k8s.io images ls | awk '/waf-hop-(history|tuning)/ {print $1, $3}' >&2
    exit 1
fi
if ! ctr -n k8s.io images ls -q | grep -Fx "$ref" >/dev/null; then
    ctr -n k8s.io images tag "$source_name" "$ref" >/dev/null
fi
for attempt in {1..20}; do
    if crictl inspecti "$ref" >/dev/null 2>&1; then
        echo "Image available through CRI: $ref"
        exit 0
    fi
    sleep 1
done
echo "CRI did not register $ref after $attempt checks" >&2
exit 1
