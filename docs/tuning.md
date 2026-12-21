# Standalone learning progress

Enable this component to track learning without registering with a cloud service. It runs the [open-appsec standalone tuning service](https://github.com/openappsec/smartsync-tuning/tree/f34974545ab016222b7b791f40eec335c9796894) with updated dependencies, local database credentials and a loopback listener. The upstream scoring logic is unchanged. The separate interactive management CLI is outside the cluster.

## Install

Use a dedicated namespace, a network provider that enforces NetworkPolicy and the [offline platform](platform.md). Review the [example](../examples/tuning.yaml) and replace its placeholders. For the smallest installation supply only `tuning.enabled=true` and the release image override. Leave both the dashboard and backup disabled until their prerequisites are in place.

1. Verify the release checksums and provenance on a connected staging machine. Transfer the verified files to the offline environment. Run `bash import-history.sh tuning.tar tuning.yaml` on each eligible containerd node. The archive contains Linux amd64 images. Keep the default pull policy of Never.
2. Add the following arguments to the existing platform installation or upgrade. Apply the image override last.

   ```sh
   -f reviewed-tuning.yaml -f tuning.yaml
   ```

3. Check the new Deployment, persistent claim and the active collector count. Allow one minute for sampling and five minutes for a new grade. The database stays on its own volume and the observer reads the learning volume on the storage node. Verify both volumes can attach there. Monitor disk usage and stale samples.

The agent enables local loopback metrics. Only request totals and two severity counters leave the pod, indexed by asset, sample time and pod ID. Collectors write a rolling 15-sample file via the existing mTLS storage peer. Disconnects longer than the window can lose samples. Remove obsolete observer files after retiring their pods. Asset IDs must match the policy. Probes count as requests. The observer reads processed confidence data when available. It sends no raw request events, so URL and source counts, detailed recommendations and stages that require additional signals can be incomplete. A learning stage does not indicate detection accuracy. Review false positives separately. There is no automatic enforcement or tuning decision writeback.

On SELinux hosts, a read-only volume may retain the writer’s private label. If the site assigns dedicated categories, set `tuning.seLinuxLevel` to that site-approved level for the tuning pod and uploader. Apply the same level to the dedicated projection writer. Leave it empty where the storage provider handles sharing. Verify read access from both consumers. Keep SELinux enforcing and never reuse another application’s categories.

Custom [site profiles](site.md) must supply their tenant and matching read group, call `settings.enable(conf)` after offline configuration, and start `collect.start(storage_connection_factory, tenant, pod_uid, worker_count)` in the local relay. The chart mounts these helpers at `/opt/observer`. Where the observer cannot read the original files, set `tuning.sourceClaim` to a separate site-managed read-only projection. Preserve the tenant directory layout, copy only aggregate samples and processed confidence, and keep the original files and permissions unchanged. Verify the worker port range starts at 12000 and no other client resets those counters.

## Protect the dashboard

Route only GET requests for `/waf-learning/` to the release's `-tuning` Service on TCP 9111. The chart creates no public route. Use a dedicated trusted gateway, HTTPS, and fail-closed Gatewarden external authorization. Strip caller identity headers, replace them with verified `X-GW-Sub` and `X-GW-Email`, and remove cookies, authorization and gateway secrets before forwarding. Require the intended identity provider and verified email claim. Set the viewer digest with `printf %s viewer@example.org | sha256sum` using the exact lowercase address. The hash is an allowlist entry, never a credential.

Check that no additional policies allow direct access or broader outbound traffic. Deny direct pod access even with forged headers. Restrict port-forward and exec privileges. Test anonymous, different-user and authorized requests separately. The upstream API and PostgreSQL bind only to loopback. A stale collector warning means the page may show old observations. An unavailable observer stops serving the view after 150 seconds.

## Encrypted history

Enable the separate upload job only with a pinned IPv4 address, HTTPS hostname, public age recipient and scoped Secret containing `access-key` and `secret-key`. Allow PUT and GET only under `SITE/tuning/` and `_manifests/waf-tuning/SITE/` in the configured bucket. Use versioning, retention and access auditing. Keep the private identity outside the cluster. External S3 requires one explicit network exception for the upload job. Use an internal endpoint for an air-gapped site.

The snapshot container writes an hourly encrypted PostgreSQL dump, asset attributes and ingestion cursor. Only the uploader has S3 credentials and it mounts only the ciphertext directory. The daily job checks the downloaded SHA-256 before committing the manifest. Monitor failed or missing jobs and stale snapshots. Size memory scratch for the compressed dump and allow headroom for growth.

For a recovery drill, download a trusted manifest and matching object to a restricted workstation. Check its length and SHA-256, decrypt with age, inspect the archive and restore `history.dump` into a new empty PostgreSQL 17 database using `pg_restore --exit-on-error --no-owner`. Verify event totals and restore the matching attributes and cursor before starting the observer. Retain the original claim until verified. Restore SmartSync files [separately](learning.md). Disable tuning and remove its gateway route to roll back. Preserve the database claim and encrypted history.
