#!/bin/sh
# No S3 credentials here. Only ciphertext crosses into the uploader volume.
set -eu
set -o pipefail
umask 077
export PGHOST=127.0.0.1 PGUSER=tuning PGDATABASE=i2datatubeschemasecurityeventlogsv03
export PGPASSFILE=/tmp/pgpass
while [ ! -s /auth/password ] || [ ! -s /state/cursor.json ]; do sleep 5; done
printf '%s:5432:%s:tuning:%s\n' "$PGHOST" "$PGDATABASE" "$(cat /auth/password)" > "$PGPASSFILE"
while :; do
  if [ -s /state/cursor.json ] && grep -q ':' /state/cursor.json && ls /state/*.data >/dev/null 2>&1; then
    mkdir -p /tmp/export
    pg_dump --no-acl --no-owner -Fc -f /tmp/export/history.dump
    pg_restore --list /tmp/export/history.dump | grep 'TABLE DATA' >/dev/null
    cp /state/*.data /state/cursor.json /tmp/export/
    tar -C /tmp/export -cf - . | age -r "$RECIPIENT" > /outbox/pending
    mv /outbox/pending /outbox/history.age
    rm -f /tmp/export/*.data /tmp/export/cursor.json /tmp/export/history.dump
    echo "Encrypted snapshot complete"
    [ "${1:-}" != once ] || exit 0
    sleep 3600
  else
    sleep 60
  fi
done
