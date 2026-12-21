#!/bin/sh
set -eu

out=$(cd "${1:?provide an output directory}" && pwd)
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
chart=chart/waf-hop
version=$(awk '/^version:/ {print $2}' "$chart/Chart.yaml")
helm package "$chart" -d "$out"
archive="$out/waf-hop-$version.tgz"
tar -tzf "$archive" > "$work/contents"
if grep -Eq '/(tests|scripts)/|clock\.(c|so)$' "$work/contents"; then
    echo "unexpected test files in package" >&2
    exit 1
fi

compare_render() {
    helm template edge "$chart" --namespace inspection "$@" > "$work/source.yaml"
    helm template edge "$archive" --namespace inspection "$@" > "$work/packaged.yaml"
    cmp "$work/source.yaml" "$work/packaged.yaml"
}
compare_render --set offline.gatewayIPv4=10.0.0.42
compare_render -f examples/values.yaml
compare_render -f examples/site.yaml
compare_render -f examples/values.yaml -f examples/platform.yaml -f examples/tuning.yaml
compare_render -f examples/site.yaml --set ciliumDenyWorld=true
compare_render --set offline.enabled=false
compare_render -f examples/values.yaml -f examples/platform.yaml -f examples/backup.yaml
compare_render -f examples/values.yaml -f examples/platform.yaml --set platform.certificates=existing
compare_render --set offline.gatewayIPv4=10.0.0.42,localLearning.enabled=true,localLearning.clientSecret=learning-client,localLearning.storageIPv4=10.0.0.43,localLearning.mergerIPv4=10.0.0.44,localLearning.tenant=1ec3662c-7e14-4817-a38c-f1386174e008
compare_render --set offline.gatewayIPv4=10.0.0.42,offline.modelSecret=private-model \
    --set-string offline.modelSHA256=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
cp scripts/import-history.sh "$out/import-history.sh"
cp tools/learning.py "$out/learning.py"
cp tools/install.py "$out/install.py"
python3 -B "$out/install.py" --help >/dev/null
