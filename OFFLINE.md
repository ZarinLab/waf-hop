# Disconnected inspection preview

Use this opt-in path to evaluate the bundled local policy without internet
access, enrollment, shared learning or DNS. The default chart still uses
hybrid mode. Switching to offline changes the services that run in the pod.
It does not change the policy source or publish a new image.

**Preview limit.** The pinned agent installer warns that cloud contact is
needed at least every 45 days. This configuration runs only its local data
plane and has no way to refresh remotely. Long-term operation, support and
detection quality are unverified. Keep the existing inspected route in
service. Review the image advisories and the [admission limits](README.md#admission-and-failure-behavior)
before any evaluation.

## Prepare a disconnected lab

1. Stage the chart and both Linux amd64 images from
   [values.yaml](chart/waf-hop/values.yaml) on every eligible node.
   Use an approved offline transfer and verify the digests in the container
   runtime. The chart sets both pull policies to `Never`. Mirror names may
   change only if the digests match.
2. Follow the [TLS, ingress and gateway prerequisites](README.md#prepare-the-example).
   Use an existing private HTTP Service with a stable RFC 1918 IPv4 address.
   Label only its gateway pods `waf-hop-backend=edge` for release `edge`.
   Set `gateway.namespace` to their namespace. Set `gateway.port` to the
   Service port and `offline.gatewayTargetPort` to the destination pod port.
   Recheck the IP after Service recreation.
3. Use a dedicated namespace and an enforcing network plugin. Deny external
   egress independently at the network boundary, including IPv6, node and
   metadata paths. Check other policies for additive grants. The chart allows
   only TCP to the labeled pods in that namespace on the chosen target port.
   Test how your plugin handles Service translation. Verify both the intended
   gateway path and denial of unrelated destinations. No DNS egress is
   required. The pod resolver points to loopback.
4. Render with your private values and inspect the result before any install.
   Use the real Service address and target port in your environment.

```sh
helm template edge chart/waf-hop --namespace inspection \
  -f "$VALUES_FILE" --set offline.enabled=true \
  --set-string offline.gatewayIPv4="${GATEWAY_SERVICE_IP:?}" \
  --set offline.gatewayTargetPort="${GATEWAY_POD_PORT:?}"
```

The agent installs the local attachment registrar, cache and transaction
handler from the image. It starts a restricted watchdog without the cloud
orchestrator, updater or forwarder. Telemetry outputs are disabled. The
engine can still poll for optional tuning on loopback (`127.0.0.2`). Keep
that address unused. There is no SmartSync, shared storage, cloud logging
or automatic model update. Local events and temporary state need appropriate
retention controls. Replace the pod to clear its temporary volumes.

The readiness check verifies the source and native policy hashes, installed
sections, local service lists, offline identity and both attachment fail-open
flags. A fresh proxy still needs three paired HTTPS controls with matching
local Prevent events before admission. Loss of verification withdraws the
receipt. The sampled checks and existing stream limitations still apply.

## Run the cold-start test

Stage Docker with Linux amd64 support, OpenSSL with `-addext`, Helm, Python
with PyYAML, the two pinned images and a trusted local `python:3.12-slim`
test image. On a disposable Docker host run the following from the repository root.

```sh
python3 -B tests/check.py
python3 -B tests/cold_start.py
```

Each run uses fresh containers, temporary volumes and an ephemeral TLS
certificate. Docker pulls are forbidden. The shared network namespace
starts with `--network none`. A short-lived setup process uses `NET_ADMIN`
only there to route IPv4 and IPv6 attempts to a dummy interface with no
uplink. A separate test observer uses packet capture, verifies detection
with reserved test addresses before workload startup, then resets its
counters. Only the upstream address is replaced with a loopback HTTP fixture.
The agent and NGINX run the rendered commands and readiness probes.

Expect 503 before admission, blocked controls with 403 and fresh Prevent
events, allowed controls with 200, one successful backend request, a 403 for
an over-limit application URL, three renewals and 503 after corruption of the disposable policy. The observer
must see traffic and zero DNS, port 443 and non-loopback packets, with no capture drops. This
measures emitted packets during the run. It cannot prove future behavior,
in-process calls that emit no packets or Kubernetes policy enforcement.
Repeat the test and validate the actual cluster network independently.

## Reviewing policy changes

The source is `chart/waf-hop/files/policy.yaml`. The paired `offline.json`
is a native policy generated with the [upstream local policy generator](https://github.com/openappsec/openappsec/blob/c737e255c5f0c520cee99ab6b6df51c5f4e355a2/components/security_apps/local_policy_mgmt_gen/local_policy_mgmt_gen.cc).
An ordinary chart build uses the checked-in pair. Never edit just the YAML
and assume it will be recompiled at startup.

To refresh it, use a disposable, disconnected build of that source revision
with Ninja, the upstream parser dependencies and `yq` at `/etc/cp/bin/yq`.
Mount the source policy at `/ext/appsec/local_policy.yaml`. In that build only,
insert the following immediately after `pimpl->init();` inside
`LocalPolicyMgmtGenerator::init()` to emit a single policy and exit.

```cpp
pimpl->parseLinuxPolicy("1001", "/ext/appsec/local_policy.yaml");
std::_Exit(0);
```

Build with `ninja orchestration_comp` and run
`nodes/orchestration/orchestration_comp --orchestration-mode=offline_mode`
in the disposable environment with an empty `/etc/cp/conf`. Review
`/tmp/local_appsec.policy`, including generated identifiers, prevention,
limits, triggers and exceptions. Save it as `offline.json` with one trailing
newline. Update both SHA-256 constants in `offline.py` after review, run
the chart and cold-start tests and review the resulting manifests again.

For recovery, withdraw the preview and restore the last verified offline
chart, image digests, gateway configuration and TLS inputs together.
Requalify fresh pods before routing traffic. Reverting to hybrid mode
reintroduces external dependencies.
