#!/bin/sh
set -eu
set -o pipefail
umask 077
s3() {
  printf 'user = "%s:%s"\n' "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" |
    curl -q -K - --silent --show-error --fail --proto '=https' --retry 3 --connect-timeout 10 \
      --max-time 150 --aws-sigv4 "aws:amz:$REGION:s3" --resolve "$ENDPOINT:443:$ADDRESS" "$@"
}
cd /tmp
src=/outbox/history.age
[ -s "$src" ] && [ "$(( $(date +%s) - $(stat -c %Y "$src") ))" -lt 7500 ] || exit 1
cp "$src" snapshot.age
[ "$(head -n1 snapshot.age)" = age-encryption.org/v1 ]
stamp=$(date -u +%Y%m%dT%H%M%SZ)
object_path="$SITE/tuning/$stamp/history.tar.age"
manifest="_manifests/waf-tuning/$SITE/$stamp.json"
base="https://$ENDPOINT/$BUCKET"
digest=$(sha256sum snapshot.age | cut -d' ' -f1)
s3 -T snapshot.age "$base/$object_path" >/dev/null
[ "$(s3 "$base/$object_path" | sha256sum | cut -d' ' -f1)" = "$digest" ]
printf '{"mechanism":"waf-tuning","cluster":"%s","ts":"%s","objects":[{"key":"%s","bytes":%s,"sha256":"%s"}]}\n' \
  "$SITE" "$stamp" "$object_path" "$(stat -c %s snapshot.age)" "$digest" > manifest.json
s3 -T manifest.json "$base/$manifest" >/dev/null
s3 "$base/$manifest" | cmp - manifest.json
echo "Verified encrypted tuning backup and manifest"
