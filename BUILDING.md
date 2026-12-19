# Build and check WAF Hop

Stage a clean checkout, Helm, Python 3.10 or newer with PyYAML and Node.js 22 or newer.
See [Contributing](CONTRIBUTING.md#run-the-checks) for setup.
The chart has no remote dependencies. The following steps run without a
cluster, a registry account or internet access.

```bash
set -euo pipefail
out=$(mktemp -d)
./scripts/check.sh
./scripts/check-package.sh "$out"
helm template edge "$out/waf-hop-0.1.0.tgz" \
  --namespace inspection -f examples/values.yaml > "$out/example.yaml"
printf 'Chart and example in %s\n' "$out"
```

The package check compares the archive with the source chart in default
offline mode, with the example and with hybrid enabled. The example contains
a synthetic private IP. Replace it with the real Service IP for deployment.
The default mode requires `offline.gatewayIPv4`. Use `--set offline.enabled=false`
only when you intend to enable hybrid services and their network dependencies.

For the real engine checks, stage both public images by digest before
disconnecting the test environment. Follow the [cold-start and elapsed-time
instructions](OFFLINE.md#run-the-cold-start-test). Review the image advisories,
network policy, gateway labels, TLS inputs and rollback procedure independently.
