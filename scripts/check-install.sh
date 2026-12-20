#!/usr/bin/env bash
# Disposable amd64 cluster. Synthetic credentials and the public model only.
set -euo pipefail
umask 077
work=$(mktemp -d)
export KUBECONFIG="$work/kubeconfig"
name="waf-lab-$RANDOM-$RANDOM"
context="kind-$name"
cleanup() {
    if [[ $? -ne 0 && -s "$KUBECONFIG" ]]; then
        kubectl --context "$context" -n inspection get pods || true
        kubectl --context "$context" -n inspection get events --field-selector type=Warning || true
    fi
    if [[ -n "${forward:-}" ]]; then kill "$forward" 2>/dev/null || true; fi
    if [[ -s "$KUBECONFIG" ]]; then "$work/kind" delete cluster --name "$name" || true; fi
    rm -rf "$work"
}
trap cleanup EXIT
curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 \
    https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64 -o "$work/kind"
echo "aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d  $work/kind" | sha256sum -c -
chmod 0700 "$work/kind"
"$work/kind" create cluster --name "$name" --kubeconfig "$KUBECONFIG" --wait 150s \
    --image kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0 --config - <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
- role: control-plane
- role: worker
- role: worker
EOF
k() { kubectl --context "$context" "$@"; }
k create namespace inspection
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=app.example.org \
    -addext subjectAltName=DNS:app.example.org -keyout "$work/key" -out "$work/cert" 2>/dev/null
k -n inspection create secret tls site --cert="$work/cert" --key="$work/key"
k -n inspection create configmap lab-ca --from-file=ca.crt="$work/cert"
agent=$(jq -r .agent chart/waf-hop/files/images.json)
k -n default run gateway --image="$agent" --labels=app=gateway --port=8080 --command -- \
    python3 -I -c 'import http.server
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"fixture")
http.server.HTTPServer(("",8080),Handler).serve_forever()'
k -n default wait --for=condition=ready pod/gateway --timeout=120s
k -n default expose pod gateway --port=80 --target-port=8080
k -n default wait --for=jsonpath='{.endpoints[0].conditions.ready}'=true endpointslice \
    -l kubernetes.io/service-name=gateway --timeout=60s
if [[ "${1:-}" == platform ]]; then
    # shellcheck source=scripts/check-platform.sh
    source scripts/check-platform.sh
elif ! python3 "$RUNNER_TEMP/install.py" --context "$context" --namespace inspection \
    --host app.example.org --tls-secret site --ca lab-ca --gateway default/gateway \
    --model "$RUNNER_TEMP/waap.data" --pull-images --apply; then
    k -n inspection get pods
    k -n inspection get events --field-selector type=Warning
    exit 1
fi
k -n inspection port-forward service/hop-edge 10443:443 >"$work/forward" 2>&1 &
forward=$!
client=(curl -qfsS --noproxy '*' --cacert "$work/cert" --connect-to app.example.org:443:127.0.0.1:10443)
test "$("${client[@]}" --retry 6 --retry-connrefused https://app.example.org/)" = fixture
code=$("${client[@]}" --no-fail -o /dev/null -w '%{http_code}' "https://app.example.org/$(printf '%04200d' 0)")
test "$code" = 403
echo "Installed the packaged release and verified forwarding and blocking."
