# Private learning and portable history

Use one merger and one durable Shared Files store for each learning tenant.
The [chart](../chart/waf-hop/README.md) keeps inspection disconnected by
default. Optional local sharing uses the agent's file protocol with a
pod identity and a persistent tenant UUID. It starts no cloud orchestrator.
The [umbrella chart](platform.md) can install both Services, their certificates and storage. The following manual setup is for external peers.

## Connect to an existing private store

1. Deploy [SmartSync](https://github.com/ZarinLab/smartsync) and
   [Shared Files](https://github.com/ZarinLab/smartsync-shared-files)
   in the release namespace. Use one writer per volume. Put a TLS 1.3
   proxy in front of each backend, exposing **only TCP 8443** on the
   Service and pod. Do not expose the unauthenticated backend ports.
   These endpoints require additional configuration beyond the standalone
   sample deployments.
2. Use a dedicated CA. Require client certificates. Allow the hop identity
   to POST only to the merger's `/api/sync` and GET or PUT storage routes
   under `/api/`. Allow the merger's own identity to access storage through
   an authenticated link. Strip Authorization before forwarding. Disable
   request, path and payload logging. Restrict the backends to the same
   tenant, and test wrong identities, cleartext and direct port rejection.
3. Match certificate DNS names to `<service>.<namespace>.svc`. Create
   the hop client Secret with `ca.crt`, `tls.crt` and `tls.key`. Only the
   agent mounts this Secret. Label each peer pod `waf-hop-learning=edge`
   and `waf-hop-role=merger` or `waf-hop-role=storage` for release `edge`.
   Enforce ingress isolation as well as the chart's egress policy.
4. Retain the storage tenant UUID across reinstalls. Give a new tenant a
   fresh UUID. Set the gateway and peer Service IPs in your private values.

```yaml
offline:
  enabled: true
  gatewayIPv4: 10.0.0.42
localLearning:
  enabled: true
  tenant: "0bdf4536-f410-4502-96d4-e25957ec5726"
  clientSecret: learning-client
  storageIPv4: 10.0.0.43
  mergerIPv4: 10.0.0.44
```

The agent needs permission to bind loopback port 80 as an unprivileged
user. Check the pod network namespace before deployment. Never grant
privileged access. Admission tests inspection. Check learning separately.
Before retiring old replicas, verify a completed merge, both confidence
streams on every worker and a successful encrypted snapshot. The CI
peer fixture checks transport and authentication with synthetic data.
It does not establish production model quality or prove worker recovery.

## Back up and list history

Use Python 3.11+, age and AWS CLI v2 with conditional PUT support on a
trusted operator host. The [history tool](../tools/learning.py) accepts
an existing local directory or an S3 bucket. Configure S3 credentials
outside the chart. Use separate private profiles per site. Give the
backup job only the public age recipient, restricted object access and
a read-only consistent filesystem snapshot. Keep decryption identities
off the cluster. Use bucket versioning, retention and independent storage
for trusted digests. Exclude raw upload windows from backups.

```sh
python3 tools/learning.py snapshot --site east --store s3://example-history \
  --from-snapshot /mnt/snapshot --recipient "$EAST_PUBLIC_KEY"
python3 tools/learning.py history --site east --store s3://example-history
```

Schedule snapshot creation after a completed merge. Each line records UTC
time, file count and the SHA-256 of the encrypted archive. The tool verifies
the uploaded bytes before publishing the manifest. It never prunes history.
Set lifecycle policies on the bucket and monitor snapshot age. A backup
contains only durable files. Learning accumulated since then can be lost.

## Verify, move or restore one point in time

Choose a timestamp and compare its digest with an independent trusted
record. A decryptable archive could still contain unwanted learning.
Review the source, destination, data residency and policy compatibility
before moving it. Learning can contain sensitive request fragments.

```sh
python3 tools/learning.py verify --site east --store s3://example-history \
  --at "$STAMP" --sha256 "$PIN" --identity "$EAST_IDENTITY"
mkdir -m 700 transfer
python3 tools/learning.py transfer --site east --store s3://example-history \
  --at "$STAMP" --sha256 "$PIN" --identity "$EAST_IDENTITY" \
  --to-site west --to-store transfer --recipient "$WEST_PUBLIC_KEY"
```

Transfer the encrypted directory to the receiving site. Communicate the
newly printed digest independently. The timestamp and learning tenant
stay the same. The destination uses its own private key and can retain
this directory as its history. Repeat for earlier snapshots as needed.

```sh
mkdir -m 700 staging
python3 tools/learning.py restore --site west --store transfer \
  --at "$STAMP" --sha256 "$WEST_PIN" --identity "$WEST_IDENTITY" \
  --stage-under staging
```

Restore creates a new private directory each time. For local rollback use
the original site, store, identity and digest. Never overwrite the serving
volume or restore on startup. Copy the verified tree onto an empty isolated
volume with the correct service ownership. Preserve the old volume. Start
a single writer, compare both streams and verify a fresh merge, protected
requests and another backup before routing clients. Revert to the original
volume if checks fail. Remove plaintext staging data after the drill.
