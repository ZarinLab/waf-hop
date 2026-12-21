#!/bin/sh
set -eu
while ! pg_isready -q -h 127.0.0.1 -U tuning -d i2datatubeschemasecurityeventlogsv03; do sleep 2; done
export QUERY_DB_HOST=127.0.0.1 QUERY_DB_USER=tuning
QUERY_DB_PASSWORD=$(cat /auth/password)
export QUERY_DB_PASSWORD
export SERVER_PORT=8181 LOG_LEVEL=error SCHEDULER_TUNINGINTERVAL=5m
export SHARED_STORAGE_HOST=127.0.0.1:8091 RP_BASEURL=http://127.0.0.1:8091/api
export RP_POLICYURL=http://127.0.0.1:8091/policy
exec /usr/local/bin/tuning
