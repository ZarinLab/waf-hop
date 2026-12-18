# Build and check the chart locally

The output is a Helm chart archive. You can inspect it without a Kubernetes
cluster, a registry account or access to any gateway.

Use a clean checkout with Helm 4.3.3, Python 3.12 with PyYAML 6.0.3, and
Node.js 24 on your path. Stage these tools and the repository before going
offline. The chart has no dependencies to fetch. For the initial preview,
the source revision is `e3a80b0cf33b808300f6b67152c51e4bad1ffee9`.

From the root of the source tree, run the following in Bash.

```bash
set -euo pipefail
out=$(mktemp -d)
helm lint chart/waf-hop --strict
helm template edge chart/waf-hop --namespace inspection \
  -f examples/values.yaml > "$out/example.yaml"
python3 -B tests/check.py
node tests/gate.mjs
helm package chart/waf-hop -d "$out"
helm template edge "$out/waf-hop-0.1.0-alpha.1.tgz" \
  --namespace inspection > "$out/defaults.yaml"
printf 'Chart and rendered manifests in %s\n' "$out"
```

If any check fails, stop before installing. Inspect the rendered image
digests, routes, policy and readiness checks. The example names are for
rendering only. Creating a chart archive does not download the container
images or start the agent.

## Restricted networks

For a disconnected runtime use the [offline preview](OFFLINE.md) and run
its isolated cold-start test. Use a revision containing that feature.
The initial revision above only supports the original hybrid runtime.

A disconnected build is possible with the inputs above. The default
hybrid preview starts the agent with `--hybrid-mode --no-upgrade`. Local policy
and disabled upgrades do not guarantee that the process never initiates
an external connection.

Before relying on a disconnected deployment, use a disposable environment
with external egress denied and observe DNS and connection attempts.
Check startup with empty state, local policy loading, both the allowed
and blocked controls and a cold restart. Check learning synchronization
only in hybrid mode.
A blocked connection is still an attempted connection. Keep the gateway
out of service if the required inspection checks fail.
