#!/usr/bin/env bash
# Stage the same verified scanner in each disposable job.
set -euo pipefail
cd "${RUNNER_TEMP:?}"
curl --proto '=https' --proto-redir '=https' --retry 3 -fsSL \
    https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz -o trivy.tgz
echo 'c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6  trivy.tgz' | sha256sum -c -
mkdir -p security-bin
tar xzf trivy.tgz -C security-bin trivy
echo "$RUNNER_TEMP/security-bin" >> "${GITHUB_PATH:?}"
