# Inspection, recovery and rollback

Use synthetic traffic and isolated storage. Learning, registration and model download checks apply to hybrid mode only. For [offline mode](../OFFLINE.md), verify preloaded images, policy integrity, gateway IP and egress restrictions on every cold start. Keep the previous inspected path healthy throughout the evaluation. A successful Helm render or a Ready pod alone cannot establish application safety.

## What readiness measures

The [agent check](../chart/waf-hop/files/check.py) and [NGINX admission check](../chart/waf-hop/files/gate.js) share a small record of the last successful verification, called a receipt.

1. NGINX clears prior admission and creates a new generation ID on startup. The agent also clears the receipt at startup.
2. Hybrid mode checks the policy load status. Offline mode verifies the installed policy sections, service list, identity and attachment settings. Both look for one compiled web rule in `Prevent` mode. The chart's local policy uses `prevent-learn`.
3. Each sample uses a random loopback source. A local HTTPS request to `/__hop_block.txt` must return 403 and produce a fresh `Prevent` event matching the source, host, method and path. Then `/__hop_allow.txt` must return 200 and `ok`. The block uses an explicit URL drop exception. Neither request reaches the application.
4. A cold check requires three samples with the same generation ID. A renewal needs one sample if the receipt is still fresh for that generation at both ends of the check. The agent writes the ID and timestamp after success.
5. The proxy probe checks the receipt, generation and attachment socket, writes local admission and expects 204 on `127.0.0.1:18080/ready`. For each new application request, NGINX checks that the local ID matches the receipt and that the receipt is less than 75 seconds old.

| Signal | Timing | Failure behavior |
| --- | --- | --- |
| Agent readiness | 30 s period, 85 s timeout | A failed check removes the receipt. A stalled or killed check can leave it in place until expiry. |
| Proxy readiness | 3 s period, 2 s timeout | Normal check failure clears local admission. The pod can leave the ready endpoints after one failure. |
| Request admission | Checked on application requests | Missing, mismatched or expired proof returns 503 at the proxy. With no ready endpoints the client may instead see a connection failure. |

**Inspection is sampled.** An engine failure can allow requests through before withdrawal. Withdrawal does not close existing streams or WebSockets. Measure this window under load. The 75-second freshness check does not guarantee a maximum incident duration or continuous fail-closed operation.

## Lab acceptance checklist

Record the chart revision, both image digests, gateway versions, sanitized outcomes and timing for each replica. Stop if any required outcome is missing.

| Exercise | Evidence to collect |
| --- | --- |
| Cold start | No backend request before admission. Check both local controls and verify the selected engine's compiled policy and event fields. In hybrid mode check the status text. Repeat with registration and downloads unavailable. |
| Application traffic | Check expected responses, authentication boundaries, redirects, WebSockets, idle connections and upload checksums around the 10 MiB limit. Compare latency, error rates and throughput with the existing inspected path. |
| Detection | Use a separate, approved synthetic corpus with expected allowed and blocked outcomes. Confirm blocked requests stay out of the backend and sanitized events arrive. Record unexpected blocks and misses. |
| Isolation | Verify client identity and HTTPS scheme. Reject wrong hostnames, untrusted forwarded headers and direct gateway or backend access. See the [gateway walkthrough](envoy-gateway.md). |
| Hybrid learning | Observe two complete scheduled merge windows. Verify both agents contribute and consume updated state. Back up the isolated store, restore into a separate empty lab store and verify recovery with a single merger. |
| Failure and drain | Restart each component separately, then simulate loss of one replica or node. Measure withdrawal, recovery and the effect on long-lived connections. Check the remaining replica's capacity. |
| Rotation and rollback | Verify overlapping trust, a failed surge and restoration of the prior inspected version. Check admission, traffic and learning again after recovery. |

## When a replica stays unready

From the [example setup](envoy-gateway.md), check placement and ready endpoints in the lab. Keep pod events and logs private.

```sh
kubectl --context "${LAB_CONTEXT:?}" -n inspection get pods -o wide \
  -l 'app.kubernetes.io/name=waf-hop,app.kubernetes.io/instance=edge'
kubectl --context "${LAB_CONTEXT:?}" -n inspection get endpointslices \
  -l kubernetes.io/service-name=hop-edge -o yaml
```

- **Pending pod** — Check required anti-affinity, Linux amd64 placement and spare CPU and memory. A surge needs a third eligible node.
- **No initial receipt** — Check the selected mode’s prerequisites, certificate name, chain, expiry, time synchronization, local policy compilation and the attachment socket. The agent must trust the serving certificate.
- **Registered but unready offline** — Check that the pod-local `/dev/shm` is writable by group 10003 and the NGINX worker can create `attachment-metadata` there. A listening socket alone cannot prove inspection works. Check both containers share the same memory volume. Never mount host IPC.
- **Intermittent 503s** — Check event delay and rotation under load. The agent searches up to 512 KiB per log for the fresh block event. Check log growth and disk pressure. Never fabricate a receipt or relax enforcement to recover.
- **Ready but application unreachable** — Check the private listener, route, endpoints and network policies. The readiness probes never contact the backend. Hybrid mode resolves the Service at startup. Offline mode uses the configured Service IP. If its IP changed, plan a supervised proxy rollout.

The chart uses readiness probes only. A process exit triggers restart, while a hung process can remain unready indefinitely. Alert on sustained withdrawal, absent learning updates, certificate expiry and loss of event delivery. NGINX access logging is off. Arrange separate traffic measurements and review retention before collecting logs. Never send raw events to a public issue.

## Upgrade to 0.1.3

Preload the new agent digest on each offline node. NGINX is unchanged
from 0.1.2. Remove stale image overrides. Offline mirrors must preserve
the digests. Hybrid pulls require the exact reviewed GHCR references.
Keep the previous chart and both images available for [rollback](#roll-back-safely).

Check that admission permits UIDs and GIDs 10001 and 10002 and pod group
10003. Confirm both containers can write their volumes and only NGINX can
read the mounted TLS key. Keep all capabilities dropped. Test a local block,
an allowed request and readiness renewals under expected load. Monitor CPU
throttling against the new limits of one core for NGINX and two for the agent.
Check hybrid registration separately before routing traffic in that mode.

## Upgrade to 0.1.2

Preload the new NGINX digest on every eligible node before upgrading
offline. The reviewed agent digest is unchanged from 0.1.1. Update any
NGINX mirror override and render the chart with your intended values.
Replace one replica at a time. Verify a local block, an allowed request
and readiness renewal before shifting traffic. Keep the previous chart
and image pair available for [rollback](#roll-back-safely).

## Upgrade to 0.1.1

Stage the new chart and both pinned Linux amd64 images as a unit. The old
agent lacks the preinstalled files required for a read-only root. Remove
previous image overrides or update both mirrors to the new digests. Avoid
`--reuse-values`. Keep the previous images and matching chart for rollback.

Check that the runtime supports the default seccomp profile. Allow space
for pod-local configuration, logs, scratch files, watch state and NGINX
cache. Render both sets of values before upgrading. Require successful
admission, a local block and a normal gateway response on a test route
before moving traffic. For hybrid mode, separately verify registration
and learning in an authorized environment.

## Upgrade from 0.1.0-alpha.1

Version 0.1.0 defaults to offline inspection. A saved `offline.enabled=false` can survive an upgrade with `--reuse-values`. Review the effective values and choose the mode explicitly.

1. Save the working chart, private values, image digests, TLS references and routes. Keep the existing inspected path available.
2. For offline operation set `offline.enabled=true`, preload the images, label the destination pods and configure the [gateway IP and target port](../OFFLINE.md#prepare-a-disconnected-lab). Missing the private IP stops rendering.
3. To retain hybrid operation instead, set `offline.enabled=false`. Verify registration, learning storage, backups and network grants.
4. Test the replacement on a separate route. A rolling update can temporarily run both modes. Confirm all old pods have retired and remove obsolete egress grants before relying on offline isolation. [Roll back](#roll-back-safely) if any required check fails.

## Change one replica at a time

Before starting, save the previous chart, values, image digests, external resource versions, route configuration and a verified learning backup. Keep credentials outside version control. Pod-local agent configuration, data and logs can survive container restarts but disappear on pod replacement.

Use new names for rotated TLS Secrets and CA ConfigMaps and retain the old ones through rollback. The template checksum covers generated configuration only. File mounts using `subPath` need pod replacement. Confirm old and new trust chains overlap. A shared certificate expiry can withdraw both replicas.

### Graceful shutdown

On pod deletion, NGINX waits for endpoint withdrawal, then receives SIGQUIT.
Workers finish active requests up to the configured limit. The agent waits
for both intervals plus 20 seconds. The pod has 30 more seconds to exit.
The default intervals of 5 and 55 seconds give an 80-second agent wait
and a 110-second pod grace period.

For example, to allow slower endpoint withdrawal and one minute for requests,
set these [chart values](../chart/waf-hop/README.md) in either mode.

```yaml
shutdown:
  endpointRemovalSeconds: 15
  workerTimeoutSeconds: 60
```

This gives a 95-second agent wait and 125 seconds of pod grace. A replacement
must remain ready for that grace period before it counts as available.
When shortening the intervals, allow for the previous pods' longer settings.
Confirm spare scheduling capacity, watch both ready endpoints, and verify
a short transfer and a long-lived stream during a staged rollout. Streams
can be interrupted at the worker limit, including on NGINX reload.
A node shutdown can cut the pod grace period short. Check the effective
node budget and the gateway's own drain settings separately.

## Roll back safely

1. On unexpected blocks, bypass, learning loss or failed admission, stop the rollout. Withdraw traffic from the affected route and keep the previous verified inspection path serving. Never route around inspection.
2. Preserve healthy replicas, policies, certificates and learning volumes. A fresh rollback pod may hit the same registration or capacity failure as the failed upgrade. Resolve that dependency before replacing healthy pods.
3. Restore the previous reviewed configuration, image digests, trust references and routes. Confirm each replacement qualifies before proceeding. Keep the learning store intact. Investigate compatibility separately on a restored copy.
4. Repeat the acceptance checks, including learning and event delivery. Remove temporary lab resources only after confirming no traffic or storage depends on them.

### Offline inspection deadlines

The offline agent checks the effective attachment settings before admitting
traffic. Both fail-open switches must be off. A legitimate request can
receive a plain 403 when inspection runs out of time, even without a policy
block event. Check the attachment and handler timings alongside policy logs.

| Request stage | Budget |
| --- | ---: |
| Header worker | 750 ms |
| Body worker per invocation | 1,000 ms |
| Verdict poll interval | 350 ms |
| Cumulative request inspection | 30 s |

Three polls at the previous 50 ms interval could expire after 150 ms even
when the outer worker had more time. The vendor setting named
`Fail Open timeout msec` controls polling. It does not enable fail-open.
The cumulative budget measures time in inspection hooks, not wall time
spent uploading. Response deadlines and application body limits are unchanged.

Before rollout, compare small requests under concurrent load, verify large
multipart transfers by checksum, and confirm known policy blocks still
produce events. Longer waits can increase latency on a busy worker. Monitor
403s and tail latency, and roll back to the previous chart on regression.
