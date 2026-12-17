#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
helm lint chart/waf-hop --strict
helm lint chart/waf-hop --strict -f examples/values.yaml
python3 -B tests/check.py
node tests/gate.mjs
