#!/bin/sh
# A private socket for administration. The engine gets only a database owner.
set -eu
umask 077
export PGDATA=/data/pg PGHOST=/tmp
db=i2datatubeschemasecurityeventlogsv03
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  initdb -U postgres --locale=C -E UTF8 --auth-local=trust --auth-host=reject >/dev/null
  printf '%s\n' "host $db tuning 127.0.0.1/32 scram-sha-256" > "$PGDATA/allowed"
  cat "$PGDATA/pg_hba.conf" >> "$PGDATA/allowed"
  mv "$PGDATA/allowed" "$PGDATA/pg_hba.conf"
fi
pg_ctl -o "-k /tmp -h ''" -w start >/dev/null
if [ ! -s /auth/password ]; then
  python3 -I -c 'import secrets; print(secrets.token_hex(32))' > /auth/password.tmp
  mv /auth/password.tmp /auth/password
fi
psql -Xq -v ON_ERROR_STOP=1 -U postgres > /dev/null <<SQL
SELECT 'CREATE ROLE tuning LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='tuning') \gexec
ALTER ROLE tuning PASSWORD '$(cat /auth/password)';
SELECT 'CREATE DATABASE $db OWNER tuning' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='$db') \gexec
SQL
pg_ctl -m fast -w stop >/dev/null
exec postgres -h 127.0.0.1 -k /tmp -c shared_buffers=32MB -c max_connections=30 -c log_min_error_statement=panic
