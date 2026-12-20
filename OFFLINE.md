# Offline inspection

Offline mode is the default. The pod uses the bundled policy without internet
access, enrollment, shared learning or DNS. Set `offline.enabled=false` only
for the optional hybrid workflow. Check [upgrade instructions](docs/operations.md#upgrade-to-013)
before reusing existing values.

These defaults keep learning local to each pod. The optional
[private learning mode](docs/learning.md) adds two authenticated
destinations and requires a separate test of the shared store.

## What happens at 45 days?

The pinned [installer](https://github.com/openappsec/openappsec/blob/c737e255c5f0c520cee99ab6b6df51c5f4e355a2/nodes/orchestration/package/orchestration_package.sh#L1294)
prints a 45-day cloud warning unconditionally. We found no corresponding
expiry in the local inspection path. The [messaging component](https://github.com/openappsec/openappsec/blob/c737e255c5f0c520cee99ab6b6df51c5f4e355a2/core/messaging/messaging_comp/messaging_comp.cc#L352)
skips cloud connection setup in offline mode. The tests below exercise
the transition without a cloud connection. [Upstream](https://github.com/openappsec/openappsec/issues/411#issuecomment-4280663431)
does not guarantee fully disconnected operation. The simulations cannot
prove indefinite uptime or detection quality. Maintain independent egress
controls, rotate local certificates and plan offline engine and policy updates.
Review the image advisories and [admission limits](docs/operations.md#what-readiness-measures).

## Prepare a disconnected lab

1. Stage the chart and both Linux amd64 images from
   [values.yaml](chart/waf-hop/values.yaml) on every eligible node.
   Use an approved offline transfer and verify the digests in the container
   runtime. By default the chart sets both pull policies to `Never`. Mirror names may
   change only if the digests match.
2. Follow the [TLS, ingress and gateway prerequisites](docs/getting-started.md#what-you-need-for-a-lab).
   Use an existing private HTTP Service with a stable RFC 1918 IPv4 address.
   For manual installs using the default selector, label only its gateway pods `waf-hop-backend=edge` for release `edge`.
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

## Runtime behavior

The [image build](BUILDING.md#rebuild-the-runtime-images) installs the local
attachment registrar, cache and transaction handler. At startup the agent
copies configuration from the read-only image to pod-local volumes. It
starts a restricted watchdog without the cloud orchestrator, updater or
forwarder. Telemetry outputs are disabled. The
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
with PyYAML and the two pinned images. Run the clock test on Linux amd64 with
a C compiler. On a disposable Docker host run the following from the repository root.

```sh
python3 -B tests/check.py
python3 -B tests/cold_start.py
python3 -B tests/cold_start.py --mode clock
```

Each run uses fresh containers, temporary volumes and an ephemeral TLS
certificate. Docker pulls are forbidden. The shared network namespace
starts with `--network none`. A short-lived setup process uses `NET_ADMIN`
only there to route IPv4 and IPv6 attempts to a dummy interface with no
uplink. A separate Python process in the pinned agent image uses packet capture, verifies detection
with reserved test addresses before workload startup, then resets its
counters. The upstream address is replaced with a loopback HTTP fixture.
The agent and NGINX run the rendered commands and readiness probes.

The cold test waits for the registrar, checks that a read-only shared
mount stops startup and then starts NGINX with the correct permissions. The clock test starts both
services concurrently. Both use root-owned, group-writable shared volumes
and require fresh attachment metadata. The harness checks the effective
UIDs, GIDs and capability sets, key isolation and access to shared memory.
A separate setup container prepares the disposable volumes and synthetic
Secret. Neither workload changes permissions on the mount points.

Expect 503 before admission, blocked controls with 403 and fresh Prevent
events, allowed controls with 200, one successful backend request, a 403 for
an over-limit application URL, three renewals and 503 after corruption of the disposable policy. The observer
must see traffic and zero DNS, port 443 and non-loopback packets, with no capture drops. This
measures emitted packets during the run. It cannot prove future behavior,
in-process calls that emit no packets or Kubernetes policy enforcement.
Repeat the test and validate the actual cluster network independently.

### Clock regression test

The run with `--mode clock` starts fresh, with a synthetic 4,000-day certificate.
It builds a test-only library from `tests/clock.c`, loads it in the isolated
workloads and preserves it across the temporary agent’s environment reset.
The host clock and packaged chart are unchanged. On other build hosts use
`--clock-library` with a trusted Linux amd64 build of that file.

At days 0, 44, 45, 46, 365 and 3,650 the test checks the wall clock in both
containers and actual elapsed-time reads in the registrar and handler.
Each jump invalidates the old receipt. The same services must requalify
with fresh dated Prevent events, allow the normal request and block the
over-limit URL. The final policy loss must close admission. Both runs reject
non-loopback packets, DNS, port 443 and dropped captures. Time jumps skip
intervening timer cycles. They complement real uptime monitoring.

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

## Recovery

For recovery, withdraw traffic and restore the last verified offline
chart, image digests, gateway configuration and TLS inputs together.
Requalify fresh pods before routing traffic. Reverting to hybrid mode
reintroduces external dependencies.

## Test your own model

Use an isolated operator workstation with the pinned images already staged.
Only use trusted files. Keep the model outside your checkout and CI.

```sh
python3 -B tests/cold_start.py --model /secure/open-appsec-advanced-model.tgz
```

This exercises the offline data plane, TLS admission, Allow and Prevent
controls, and loss of the installed model. The test creates a temporary
compressed copy and mounts it only in the agent. It does not evaluate
detection quality. The public CI import test uses the bundled basic
model. Its disposable Kubernetes lab checks the packaged installer and
the request path. Test your network plugin and isolation separately.
