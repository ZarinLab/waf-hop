# Shieldwarden chart reference

By default this chart exposes one hostname through a private HTTPS Service. It requires Kubernetes 1.27 or later and Linux amd64 nodes. The minimum version comes from the chart metadata. Live compatibility still needs verification.

Use one private downstream HTTP Service. For an Ingress controller, select the Service that receives traffic for your `Ingress` rules. For a Gateway API implementation, select the data-plane Service for the `Gateway` listener attached to your `HTTPRoute` resources. In both cases the `gateway.*` settings refer to that Service. Route configuration stays with the controller.

## Values

Helm merges overrides with the defaults in `values.yaml`. The chart rejects unknown keys. Use a release name without dots. The example uses release `edge` in namespace `inspection`.

| Key | Default | Meaning |
| --- | --- | --- |
| `ciliumDenyWorld` | `false` | Add Cilium world egress denies for offline inspection and managed peers. Requires Cilium. |
| `site.enabled` | `false` | Render a complete [operator-supplied offline profile](https://github.com/ZarinLab/shieldwarden/blob/main/docs/site.md) instead of the bundled runtime. |
| `host` | `app.example.invalid` | Lowercase DNS hostname. Use the same name for TLS, the Host header, the gateway listener and the route. Wildcards are rejected. |
| `tlsSecret` | `app-tls` | Secret in the release namespace containing `tls.crt` with the full chain and `tls.key`. Only NGINX mounts it. |
| `trustBundle` | `""` | Optional ConfigMap in the release namespace. Its `ca.crt` supplements the system trust roots for the agent’s local HTTPS checks only. Never include a private key. |
| `gateway.namespace` | `private-gateway` | Namespace of the gateway’s private Service. This can differ from the Gateway resource namespace. |
| `gateway.service` | `private-ingress` | Short Service name. Hybrid mode resolves it as `<service>.<namespace>.svc` at startup. |
| `gateway.port` | `80` | HTTP Service port, 1–65535. The gateway pod’s target port can differ. |
| `shutdown.endpointRemovalSeconds` | `5` | Wait 1–60 seconds for endpoints to withdraw before sending NGINX SIGQUIT. |
| `shutdown.workerTimeoutSeconds` | `55` | Allow 1–300 seconds for active NGINX requests to finish after SIGQUIT or a reload. |
| `localLearning.enabled` | `false` | Enable [private learning](../../docs/learning.md) only with offline inspection. |
| `localLearning.mergerIPv4` | `""` | Dedicated private SmartSync Service IP. |
| `localLearning.storageIPv4` | `""` | Dedicated private Shared Files Service IP. |
| `localLearning.clientSecret` | `""` | Separate client identity for the learning peers. |
| `localLearning.tenant` | `""` | Stable learning namespace UUID. Preserve it when restoring. |
| `learning.merger` | `waf-learning-svc` | Hybrid or local learning. Existing SmartSync Service in the release namespace. Run exactly one merger against a store. |
| `learning.storage` | `waf-shared-storage-svc` | Hybrid or local learning. Existing Shared Files Service in the release namespace, backed by durable storage. |
| `offline.backendLabels` | `{}` | Exact private Service selector copied by the installer. Empty uses the release label. |
| `offline.pullImages` | `false` | Allow the kubelet to fetch missing pinned images. Leave off for air-gapped nodes. |
| `offline.modelSecret` | empty | Dedicated Secret with a gzip-compressed model at `waap.data.gz`. Omit for the bundled basic model. |
| `offline.modelSHA256` | empty | Lowercase SHA-256 of the **uncompressed** model. Required with a Secret. |
| `offline.enabled` | `true` | Set to `false` for hybrid mode. By default use the local data plane without registration, shared learning or image pulls. Preload the exact reviewed digests. |
| `offline.gatewayIPv4` | `""` | Required in offline mode. Use the private RFC 1918 Service IP instead of DNS. |
| `offline.gatewayTargetPort` | `80` | Gateway pod port allowed by the offline egress policy. When backendLabels is empty, label the gateway pods with `waf-hop-backend` set to the release name. |
| `images.agent` | Digest in `values.yaml` | Agent image with the expected entry point, control utility, Python runtime and event format. |
| `images.nginx` | Digest in `values.yaml` | NGINX image containing the matching attachment, JavaScript module, shell and curl. |
| `platform.enabled` | `false` | Deploy private SmartSync and Shared Files together. Mutually exclusive with hybrid and external local learning. |
| `platform.tenant` | empty | Stable lowercase tenant UUID, required for the platform. |
| `platform.pullImages` | `false` | Permit peer and private mirror pulls by the node. The release history archive always uses Never. |
| `platform.certificates` | `cert-manager` | Create namespaced issuers and certificates or select `existing` for pre-provisioned Secrets. |
| `platform.storage.size` | `10Gi` | Size of the retained ReadWriteOnce claim. |
| `platform.storage.className` | empty | Use the default storage class unless set. |
| `platform.storage.existingClaim` | empty | Reuse a dedicated claim instead of creating one. |
| `platform.backup.enabled` | `false` | Install a daily encrypted snapshot CronJob. Requires the platform. |
| `platform.backup.image` | empty | Pinned history image from the matching release. |
| `platform.backup.hourUTC` | `5` | Daily UTC hour, 0–23. |
| `platform.backup.minuteUTC` | `40` | UTC minute, 0–59. |
| `platform.backup.site` | empty | Unique history prefix for this site. |
| `platform.backup.bucket` | empty | Existing S3 bucket name without a prefix. |
| `platform.backup.region` | empty | Signing region. |
| `platform.backup.endpointHost` | empty | Private HTTPS hostname with path-style S3 support. |
| `platform.backup.endpointIPv4` | empty | One private destination IPv4 allowed on TCP 443. |
| `platform.backup.credentialsSecret` | empty | Secret containing a restricted AWS credentials file in `credentials`. |
| `platform.backup.recipient` | empty | Public age recipient for this site. |
| `platform.backup.trustBundle` | empty | Optional ConfigMap with the private object store CA in `ca.crt`. |

Use the paired Shieldwarden runtime images. The agent requires a preinstalled engine with configuration under `/opt/seed`. Hybrid mode requires the exact repositories and digests in `files/images.json`. Offline mode also accepts preloaded mirrors with those same digests and defaults to preloaded images. A digest pins the bytes. It does not attest to their origin or security. Review provenance, advisories and interoperability before using either image.

## Fixed settings

| Area | Behavior |
| --- | --- |
| Routing | ClusterIP TCP 443 to NGINX 8443. HTTP/1.1 to the gateway with WebSocket upgrade support. Other requests send `Connection: close` to the gateway. |
| Placement | Two replicas on distinct nodes. One surge pod, zero unavailable during a normal rollout. The disruption budget requests one available replica. |
| Resources | Per pod, NGINX requests 100m CPU and 128 MiB and is limited to 1 CPU and 512 MiB. The agent requests 250m CPU and 2 GiB and is limited to 2 CPUs and 4 GiB. Measure real consumption. |
| Limits | NGINX request body up to 10 MiB. Proxy read and send timeouts are 300 seconds between operations. Active streams can last longer. |
| Isolation | NGINX runs as UID/GID 10002 and the agent as 10001. Both drop all capabilities and use read-only roots. The pod uses the runtime default seccomp profile. NGINX writes to ephemeral run and cache directories. The agent uses pod-local scratch, watchdog and engine state. |
| Storage | Pod group 10003 grants access to shared memory and readiness files. Only NGINX mounts the read-only TLS Secret (0440). Kubernetes service account token automounting is disabled. Agent configuration, data and logs are pod-local. Hybrid learning storage must outlive pods. |
| Rollout | The template hashes the generated ConfigMap. Use new names when rotating an external certificate or CA bundle. Their contents are outside that hash. |

The proxy reserves `/__hop_block.txt` and `/__hop_allow.txt` for loopback checks. Do not reuse these paths in application routes. Hybrid mode creates no network policies. See the [offline guide](https://github.com/ZarinLab/shieldwarden/blob/main/OFFLINE.md) for the egress policy, cold-start procedure and limitations. Review the [example](https://github.com/ZarinLab/shieldwarden/tree/main/examples) before connecting a gateway.

## Optional standalone tuning

See the [integration requirements](https://github.com/ZarinLab/shieldwarden/blob/main/docs/tuning.md) before enabling collection or routing the dashboard.

| Setting | Default | Purpose |
| --- | --- | --- |
| `tuning.enabled` | false | Run standalone scoring against local learning. |
| `tuning.image` | empty | Digest from the verified tuning archive. |
| `tuning.pullImages` | false | Permit a preconfigured mirror on first install. |
| `tuning.storageClass` | default | Database claim class. |
| `tuning.size` | 4Gi | Dedicated database claim size. |
| `tuning.tenant` | empty | Existing site tenant UUID. Leave empty for the bundled platform. |
| `tuning.sourceClaim` | empty | Optional site-managed read-only projection of counters and processed confidence. |
| `tuning.learningGroup` | 10002 | Group with read access to the learning files. |
| `tuning.seLinuxLevel` | empty | Optional site-assigned SELinux categories shared only by the tuning workload and its uploader. |
| `tuning.assets` | Any | Exact policy asset IDs to include. |
| `tuning.cilium` | false | Additional explicit network denies using Cilium. |
| `tuning.dashboard.enabled` | false | Serve a read-only view to the selected gateway. |
| `tuning.dashboard.gatewayNamespace` | empty | Namespace of the trusted identity proxy. |
| `tuning.dashboard.gatewayLabels` | empty | Exact pod selector for that proxy. |
| `tuning.dashboard.viewerSHA256` | empty | SHA-256 of one lowercased authorized email address. |
| `tuning.backup.enabled` | false | Prepare encrypted snapshots and upload daily. |
| `tuning.backup.site` | empty | Unique site prefix. |
| `tuning.backup.bucket` | empty | Existing bucket with versioning and expiration policies. |
| `tuning.backup.region` | empty | SigV4 region. |
| `tuning.backup.endpointHost` | empty | S3 HTTPS hostname. |
| `tuning.backup.endpointIPv4` | empty | Only permitted upload destination. |
| `tuning.backup.credentialsSecret` | empty | Namespaced uploader Secret. |
| `tuning.backup.recipient` | empty | Public age X25519 recipient. |
| `tuning.backup.hourUTC` | 4 | Daily upload hour. |
| `tuning.backup.minuteUTC` | 10 | Daily upload minute. |
