#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
helm lint chart/waf-hop --strict --set offline.gatewayIPv4=10.0.0.42
helm lint chart/waf-hop --strict --set offline.enabled=false
helm lint chart/waf-hop --strict -f examples/values.yaml
helm lint chart/waf-hop --strict -f examples/values.yaml -f examples/platform.yaml -f examples/backup.yaml
python3 -B tests/check.py
python3 -B tests/test_install.py
python3 -B tests/test_platform.py
helm lint chart/waf-hop --strict -f examples/site.yaml
python3 -B tests/test_site.py
python3 -B tests/test_drain.py
python3 -B tests/test_tuning.py
node tests/gate.mjs
