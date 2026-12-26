# Build and check ShieldWarden

Stage a clean checkout, Helm, Python 3.10 or newer with PyYAML and Node.js 22 or newer.
See [Contributing](CONTRIBUTING.md#run-the-checks) for setup.
The chart has no remote dependencies. The following steps run without a
cluster, a registry account or internet access.

```bash
set -euo pipefail
out=$(mktemp -d)
./scripts/check.sh
./scripts/check-package.sh "$out"
helm template edge "$out/waf-hop-0.2.0.tgz" \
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

## Rebuild the runtime images

Use a connected Linux amd64 build host with BuildKit, Trivy and access to
the public base images, Alpine packages, nginx.org and GitHub.

- The [agent](images/agent.Dockerfile) uses open-appsec 1.1.38 with its
  basic model. The networkless installation step requires no enrollment.
  The runtime omits installers and uses the chart's startup command.
- The [NGINX image](images/nginx.Dockerfile) uses NGINX 1.30.9 and its
  matching njs module. The [build script](images/build-attachment.sh)
  generates headers from checksum-verified NGINX source with the pinned
  server's configure options. It compiles the [attachment](https://github.com/openappsec/attachment/tree/4c88f6389e301fd1958b0448f0e0ce01888a20c5)
  and its libraries without network access. The build loads both modules
  with `nginx -t` in the final image before testing real traffic.

```bash
set -euo pipefail
for name in agent nginx; do
  image="waf-hop-$name:local"
  docker build --platform linux/amd64 --provenance=false \
    -f "images/$name.Dockerfile" -t "$image" images
  trivy image --image-src docker --scanners vuln \
    --severity MEDIUM,HIGH,CRITICAL --exit-code 1 "$image"
done
```

A rebuild may have different timestamps and digests. If Alpine retires a
pinned package, review the new patch versions and repeat the checks. For
a candidate release, stage both images in a trusted registry. Update the
two references in `values.yaml`, the reviewed pair in
`chart/waf-hop/files/images.json` and the CI pulls in `.github/workflows/inspection.yml`.
Run `scripts/scan-runtime.sh` with Helm, PyYAML, jq, Docker and Trivy,
then repeat the disconnected tests against those digests before release. Keep each chart and its two images together.

## Automated chart release

Increment the stable chart version in a reviewed change. The Main workflow
on protected main requires both inspection and security checks before
packaging the same revision. It compares rendered manifests and publishes
the chart, install.py and SHA256SUMS. The pinned runtime image pair is maintained
separately. An unchanged version skips publication.
