#!/usr/bin/env bash
# Sourced only by check-install.sh on a new disposable kind cluster.
set -euo pipefail
: "${context:?}" "${name:?}" "${work:?}" "${agent:?}" "${RUNNER_TEMP:?}"
[[ "$context" == kind-waf-lab-* && "$KUBECONFIG" == "$work/kubeconfig" ]]
curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 \
  https://github.com/cert-manager/cert-manager/releases/download/v1.22.0/cert-manager.yaml -o "$work/pki.yaml"
echo "31988d40b809e2a07393c3fbcb954601bc262fb50e2c6bfb394f8acf57a348fd  $work/pki.yaml" | sha256sum -c -
k apply --server-side -f "$work/pki.yaml" >/dev/null
k -n cert-manager rollout status deployment/cert-manager-webhook --timeout=180s
for node in $("$work/kind" get nodes --name "$name"); do
    # Write inside the node's mount namespace. Its /tmp can be a tmpfs.
    docker exec -i "$node" sh -ec 'cat > /tmp/history.tar' <"$RUNNER_TEMP/history.tar"
    docker exec -i "$node" sh -ec 'cat > /tmp/history.yaml' <"$RUNNER_TEMP/history.yaml"
    docker exec -i "$node" bash -s -- /tmp/history.tar /tmp/history.yaml <scripts/import-history.sh
done
# Start a real container through CRI before provisioning the learning services.
history_image=$(awk '$1=="image:" {print $2}' "$RUNNER_TEMP/history.yaml")
k -n inspection run history-check --restart=Never --image="$history_image" --image-pull-policy=Never -- --help
k -n inspection wait --for=jsonpath='{.status.phase}'=Succeeded pod/history-check --timeout=45s
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=objects.inspection.svc \
    -addext subjectAltName=DNS:objects.inspection.svc -keyout "$work/objects.key" -out "$work/objects.crt" 2>/dev/null
k -n inspection create secret tls objects --cert="$work/objects.crt" --key="$work/objects.key"
k -n inspection create configmap objects --from-file=ca.crt="$work/objects.crt"
k -n inspection create secret generic history-writer --from-literal="credentials=[default]
aws_access_key_id = fixture
aws_secret_access_key = $(openssl rand -hex 20)"
k -n inspection run objects --image="$agent" --labels=app=objects --overrides='{
  "apiVersion":"v1","spec":{"automountServiceAccountToken":false,
  "securityContext":{"sysctls":[{"name":"net.ipv4.ip_unprivileged_port_start","value":"443"}]},"volumes":[{"name":"tls","secret":{"secretName":"objects"}}],
  "containers":[{"name":"objects","volumeMounts":[{"name":"tls","mountPath":"/tls","readOnly":true}]}]}}' \
  --override-type=strategic --command -- python3 -I -c "$(cat tests/object_fixture.py)"
k -n inspection wait --for=condition=ready pod/objects --timeout=90s
# Keep the test endpoint's pod IP and port identical to the NetworkPolicy
# destination before and after routing, including on enforcing kind networks.
k -n inspection expose pod objects --cluster-ip=None --port=443 --target-port=443
age-keygen -o "$work/identity" 2>/dev/null
gateway_ip=$(k get service gateway -n default -o jsonpath='{.spec.clusterIP}')
objects_ip=$(k get pod objects -n inspection -o jsonpath='{.status.podIP}')
helm install edge "$RUNNER_TEMP"/waf-hop-*.tgz --kube-context "$context" -n inspection \
    -f examples/platform.yaml -f examples/backup.yaml -f "$RUNNER_TEMP/history.yaml" \
    --set host=app.example.org,tlsSecret=site,trustBundle=lab-ca \
    --set gateway.namespace=default,gateway.service=gateway,offline.backendLabels.app=gateway \
    --set offline.gatewayIPv4="$gateway_ip",offline.gatewayTargetPort=8080,offline.pullImages=true \
    --set platform.pullImages=true,platform.backup.trustBundle=objects \
    --set platform.backup.endpointHost=objects.inspection.svc,platform.backup.endpointIPv4="$objects_ip" \
    --set-string platform.backup.recipient="$(age-keygen -y "$work/identity")" --wait --timeout 6m
k -n inspection rollout status deployment/hop-edge --timeout=180s
k -n inspection exec -i deploy/hop-edge -c agent -- python3 -I - < tests/platform_peer.py
k -n inspection create job snapshot --from=cronjob/edge-backup
for _ in {1..20}; do
    if [[ -n $(k -n inspection get pod -l job-name=snapshot -o name) ]]; then break; fi
    sleep 1
done
k -n inspection wait --for=condition=ready pod -l job-name=snapshot --timeout=40s
k -n inspection exec -i job/snapshot -- python3 -I - "$objects_ip" <<'PYTHON'
import socket
import ssl
import sys

name = "objects.inspection.svc"
if socket.gethostbyname(name) != sys.argv[1]:
    raise RuntimeError("object fixture address mismatch")
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.load_verify_locations(cafile="/trust/ca.crt")
with socket.create_connection((name, 443), timeout=5) as raw:
    with ctx.wrap_socket(raw, server_hostname=name) as sock:
        print("Verified private endpoint", sock.version())
PYTHON
if ! k -n inspection wait --for=condition=complete job/snapshot --timeout=120s; then
    k -n inspection get pods
    k -n inspection logs -l job-name=snapshot --tail=4 || true
    exit 1
fi
read -r stamp count pin < <(k -n inspection logs job/snapshot)
[[ "$stamp" =~ ^[0-9]{8}T[0-9]{6}Z$ && "$count" -ge 2 && "$pin" =~ ^[a-f0-9]{64}$ ]]
for key in "_manifests/waf-learning/east/$stamp.json" "east/$stamp/waf-learning.tar.gz.age"; do
    mkdir -p "$work/history/$(dirname "$key")"
    k -n inspection exec objects -- cat "/tmp/example-history/$key" > "$work/history/$key"
done
python3 "$RUNNER_TEMP/learning.py" verify --site east --at "$stamp" --store "$work/history" \
    --identity "$work/identity" --sha256 "$pin"
