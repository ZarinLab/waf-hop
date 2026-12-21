#!/usr/bin/env bash
# Disposable Linux test, no service ports, API credentials or network.
set -euo pipefail
name="tune-$RANDOM-$$"
image=${1:?image required}
root=chart/waf-hop/tuning
tenant=11111111-2222-4333-8444-555555555555
reader=viewer@example.invalid
viewer=$(printf %s "$reader" | sha256sum | cut -d' ' -f1)
options=()
for dir in tmp data auth state view outbox learning; do
    options+=(--tmpfs "/$dir:uid=10070")
done
trap 'docker rm -f "$name" >/dev/null' EXIT
docker run -d --platform linux/amd64 --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --name "$name" "${options[@]}" \
    -e TENANT="$tenant" -e ASSETS='["example.org"]' -e VIEWER_SHA256="$viewer" \
    --entrypoint sh "$image" -ec 'sleep 600' >/dev/null
run() { docker exec "$name" "$@"; }
tar cf - -C "$root" . | docker exec -i "$name" tar xf - -C /tmp
for script in database engine; do
    docker exec -d "$name" sh "/tmp/$script.sh"
done
for script in observer dashboard; do
    docker exec -d "$name" python3 -I "/tmp/$script.py"
done
url=http://127.0.0.1:9111/waf-learning/
# A fresh install has no event table until the first collector window.
for _ in {1..60}; do
    if run grep -q 'Stale' /view/index.html 2>/dev/null; then break; fi
    sleep 2
done
run grep -q 'Stale' /view/index.html
run sh -ec 'mkdir -p "/learning/$TENANT/observer"
  echo "[[$(date +%s),{\"example.org\":[280,0,0]}]]" > "/learning/$TENANT/observer/$TENANT.json"'
for _ in {1..60}; do
    if run grep -q Kindergarten /view/index.html 2>/dev/null; then break; fi
    sleep 2
done
run curl -fsS 127.0.0.1:8181/health/ready >/dev/null
[[ $(run curl -sS -o /dev/null -w '%{http_code}' "$url") == 403 ]]
auth=(-H X-GW-Sub:abc -H "X-GW-Email:$reader")
[[ $(run curl -sS -o /dev/null -w '%{http_code}' "${auth[@]}" -H X-GW-Email:extra "$url") == 403 ]]
[[ $(run curl -sS -o /dev/null -w '%{http_code}' "${auth[@]}" -X PUT "$url") == 501 ]]
run curl -fsS "${auth[@]}" "$url" | grep -q '<td>Kindergarten</td><td>280</td>'
run sh -ec '
  age-keygen -o /tmp/key 2>/dev/null
  RECIPIENT=$(age-keygen -y /tmp/key) sh /tmp/snapshot.sh once
  mkdir /tmp/check
  age -d -i /tmp/key /outbox/history.age | tar xf - -C /tmp/check
  export PGHOST=/tmp PGUSER=postgres
  createdb verify
  pg_restore --exit-on-error --no-owner -d verify /tmp/check/history.dump
  test "$(psql -At -d verify -c "select sum(reservedngena) from appsec")" = 280
  cmp /state/cursor.json /tmp/check/cursor.json
'
echo 'Local grading, read-only access and encrypted restore passed'
