#!/usr/bin/env bash
set -euo pipefail
envdir=$(mktemp -d)
trap 'rm -rf "$envdir"' EXIT
python3 -m venv "$envdir"
"$envdir/bin/python" -m pip install --only-binary=:all: --require-hashes -r site/requirements.txt
"$envdir/bin/python" -B site/build.py "$1"
