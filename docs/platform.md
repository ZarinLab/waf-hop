# Install the platform with Helm

One release owns Shieldwarden and its optional learning services. The archive includes the subchart. You do not need Python on the operator workstation or a Helm repository to install it.

## Prepare a site

1. Use a [dedicated namespace and private gateway](getting-started.md#what-you-need-for-a-lab) with two eligible Linux amd64 nodes. Enforce NetworkPolicy before installation. Restrict who may create pods, set labels or request certificates in the namespace. Allow the kubelet to reach readiness ports. Restrict the backend to the intended gateway and the gateway to the WAF. Keep the current traffic path until verification.
2. Provide a TLS Secret matching your hostname. Copy the gateway Service IP, selector, Service port and actual pod port from your cluster. The offline agent and peers use private IPv4 addresses without DNS. Kubernetes Service links must work in this namespace. If a Service IP is replaced, recreate its consumers.
3. For sharing, provide encrypted persistent storage and cert-manager with its CRDs, or [existing identities](#existing-identities). Generate a fresh lowercase tenant UUID once. Record it with your recovery material. Use a release name that starts with a letter.
4. Verify all release checksums. Preload the [two WAF images](../chart/waf-hop/files/images.json) and [peer images](../chart/waf-hop/charts/platform/files.json) on eligible nodes. On connected clusters set both pull flags to true to let nodes fetch missing images. This does not grant internet access to the WAF.

Create a private `site.yaml`. Replace every example value, including the tenant. Omit the `platform` section for standalone inspection.

```yaml
host: app.example.org
tlsSecret: app-tls
gateway:
  namespace: ingress
  service: private-http
  port: 80
offline:
  gatewayIPv4: 10.0.0.42
  gatewayTargetPort: 8080
  backendLabels: {app: private-ingress}
  pullImages: false
platform:
  enabled: true
  tenant: "0bdf4536-f410-4502-96d4-e25957ec5726"
  certificates: cert-manager
  pullImages: false
  storage:
    size: 10Gi
```

The bundled model needs no registration. For an advanced model, supply a dedicated Secret and digest using the [model values](../chart/waf-hop/README.md#values), or use the [optional installer](getting-started.md#choose-a-model). Keep private model bytes, credentials and decryption identities out of Helm values.

## Install and verify

```sh
helm template edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml
helm install edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml --wait --timeout 15m
kubectl -n inspection get pods,svc,pvc
kubectl -n inspection rollout status deployment/hop-edge
```

Expect two WAF pods on separate nodes, one merger and one storage pod. Each peer has an mTLS proxy. Only port 8443 is exposed by peer Services. Check the network plugin denies raw peer ports 8080 and 8081 from other pods. Test [allowed and blocked traffic](operations.md#lab-acceptance-checklist) through the private endpoint. Confirm a merge and readback by both replicas before moving traffic. Readiness alone checks inspection. Public DNS, application routes and listeners stay under operator control.

## Existing identities

By default the chart creates namespaced cert-manager issuers, a dedicated CA and three leaf certificates. Monitor expiry and plan CA rotation before renewal. For an existing dedicated CA, set `platform.certificates: existing`. Create Secrets named `edge-client`, `edge-merger` and `edge-storage`, each with `ca.crt`, `tls.crt` and `tls.key`. Replace `edge` with the release name. Use only the Secret name as the subject CN. Give the client and merger client authentication usage. Give the merger and storage server authentication usage with a DNS SAN of `<secret>.<namespace>.svc`. Keep CA signing material away from the workloads.

## Optional encrypted S3 history

Use a private HTTPS object store supporting path-style addresses and conditional puts. Configure versioning, retention and alerts for failed or missing snapshots. Create a Secret containing an AWS shared credentials file under key `credentials` with a restricted `[default]` profile. Permit only object creation and readback under this site's data and manifest prefixes. Never grant deletion. Keep the age private identity off cluster.

Import the verified `history.tar` on each eligible containerd node with `bash import-history.sh history.tar history.yaml` (requires node-level access to `ctr` and `crictl`), or mirror the archive by digest to your registry. The reference in `history.yaml` identifies the imported image. No public registry pull is required. For a source build use `scripts/build-history.sh` on Linux amd64 with Docker, Skopeo, jq and Trivy.

Copy [backup.yaml](../examples/backup.yaml) to a private file, replace the placeholders and remove its example image. Use your own public recipient. For a private CA set `platform.backup.trustBundle` to a ConfigMap containing `ca.crt`. Only the backup pod gets credentials and egress to cluster DNS and the configured private endpoint IP on TCP 443. Verify DNS labels and destination NAT behavior on your CNI. Add both files to the same Helm invocation:

```sh
helm install edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml \
  -f backup.yaml -f history.yaml --wait --timeout 15m
```

The daily CronJob runs on the storage node, mounts the retained volume read-only and excludes upload windows. Schedule it after a merge. It requires populated Type and Indicators data for the expected tenant and two identical reads five seconds apart. This checks for changes during capture but cannot guarantee filesystem snapshot semantics. For exact point-in-time copies use the [history tool](learning.md#back-up-and-list-history) with a storage snapshot. Verify the first scheduled archive off cluster using the job's timestamp and digest. A fresh store will fail backup until both streams are populated.

## Upgrade and recovery

Keep the same release, tenant and claim across upgrades. Review the rendered differences before `helm upgrade`. Allow a third node for WAF surge capacity and a learning pause during single-writer upgrades. Use `helm history` and `helm rollback` for configuration. Rollback does not rewind learning. The generated claim is retained on uninstall. To reuse it, set `platform.storage.existingClaim` explicitly and ensure no other writer is running. For [manual recovery or transfer](learning.md#verify-move-or-restore-one-point-in-time), stage verified data onto a new volume owned by UID 10002. Keep the old volume until validation succeeds.
