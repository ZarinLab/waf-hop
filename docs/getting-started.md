# Get started with Shieldwarden

[Architecture and modes](README.md) · [Chart reference](../chart/waf-hop/README.md) · [Offline guide](../OFFLINE.md)

## Install on premises

Prefer [one Helm release](platform.md) for the complete platform. For guided discovery run `python3 install.py --interactive`. Pass `--tenant <uuid>` to include the bundled services or use `-f site.yaml` for extra settings. Repeat `-f` for backup settings and the verified history image. Discovered gateway and explicit installer inputs take precedence. Review the preview before adding `--apply`.

Use the installer for a **new offline release** on Kubernetes 1.27 or later. It requires Python 3.10+, Helm 3 or 4 and kubectl. The installer runs on the operator workstation. It never downloads a model or requests a portal token.

Before starting, prepare the [lab prerequisites](#what-you-need-for-a-lab). In particular, have two eligible Linux amd64 nodes, a dedicated namespace, a matching TLS Secret, enforced network isolation and a working HTTP route behind a private ClusterIP Service. Restrict ingress at the gateway and backend. Review the [security guidance](../SECURITY.md#before-deployment). The bundled policy can block real requests.

1. Get all files including `install.py`, `waf-hop-0.5.4.tgz` and `SHA256SUMS` from the [same release](https://github.com/ZarinLab/shieldwarden/releases/latest). Put only these files in a fresh directory. Verify the release source and run `sha256sum -c SHA256SUMS` there. On macOS use `shasum -a 256 -c SHA256SUMS`. From a reviewed source checkout, use `python3 tools/install.py` instead.
2. Preload both pinned images on each eligible node for a [disconnected installation](../OFFLINE.md#prepare-a-disconnected-lab). On connected nodes, add `--pull-images` to allow kubelet to fetch missing images from GHCR. This leaves pod egress unchanged.
3. Replace the example values below. Set `--gateway` to the **namespace/Service** for the controller or gateway data plane. Use `--port` for its HTTP Service port (default 80) and `--ca` for a private CA ConfigMap. Omit `--apply` for a read-only preview.

```sh
python3 install.py --context lab --namespace inspection \
  --host app.example.org --tls-secret app-tls \
  --gateway ingress/private-http --port 80 --apply
```

The installer reads the Service and its EndpointSlices. It requires ready IPv4 pod endpoints on one target port. It copies the Service selector into the egress rule without changing gateway labels. Confirm those labels select only the intended gateway. Repeat discovery if the Service or its selector changes. You need read access to these objects and permission to install the chart in the target namespace.

Helm waits for readiness and requests rollback on installation failure. The installer also waits for the Deployment rollout. If that last check fails, inspect `helm status edge` and the pods in the chosen context and namespace. A successful install creates a **private** Service. Test the existing route from a permitted client, including an expected block and an allowed request, before directing clients to it. Follow the [lab checklist](operations.md#lab-acceptance-checklist). The installer leaves public listeners, DNS, certificates and your existing traffic path untouched.

### Choose a model

- **Basic** is included in the pinned agent image. No upload or account is needed.
- **Advanced** is supplied by the operator. Obtain the [vendor model](https://docs.openappsec.io/getting-started/using-the-advanced-machine-learning-model) under the applicable terms and verify its origin before use. Add `--model /secure/open-appsec-advanced-model.tgz` or `--model /secure/waap.data` to the same command. Never commit this file. Use a trusted workstation and cluster with Secret encryption, restricted RBAC and redacted audit logs.

The installer reads a single root `waap.data`, checks its structure and creates an immutable, agent-only Kubernetes Secret. It accepts at most 32 MiB expanded and 1 MiB after gzip compression of the model. Helm receives only its name and the SHA-256 of the uncompressed bytes. This pin detects changes. Verify publisher identity separately. A missing or mismatched model prevents readiness. The installer cannot verify entitlements or model accuracy.

For rotation, create a new Secret with `waap.data.gz` and change **both** [model values](../chart/waf-hop/README.md#values) in a reviewed Helm upgrade. Retain the prior Secret through the rollback period. Helm never deletes installer-created model Secrets, including on a failed install. Remove them separately after verifying no deployment or rollback version needs them. There is no automatic subscription refresh.

### Optional services

The [platform](platform.md) can provision private learning, storage and scheduled encrypted backup. You can also [connect existing services](learning.md). The first install works without them. Hybrid mode is a separate Helm option that may contact the vendor.

## Preview the chart

From the repository root, use Helm to check and render an offline release. You can do this without Kubernetes credentials, container images or a network connection.

```sh
helm lint chart/waf-hop --strict -f examples/values.yaml
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
```

Look for five resources named `hop-edge` in `inspection`. The Service sends TCP 443 to NGINX on 8443. The Deployment runs two replicas. A ConfigMap supplies the policy and proxy configuration. A PodDisruptionBudget limits voluntary disruption. The NetworkPolicy restricts pod egress.

**Do not apply this example.** Its hostname, Service name and private IP are placeholders. To use a [released archive](https://github.com/ZarinLab/shieldwarden/releases/latest), verify its SHA-256 checksum against the release and substitute the path to the local `.tgz` for `chart/waf-hop`.

## What you need for a lab

| Provided by the chart | Supplied by the operator |
| --- | --- |
| TLS termination for one hostname | Hostname, certificate, private key and any private CA chain |
| Two Linux amd64 replicas with one NGINX worker each | Two eligible nodes, plus a third for a surge upgrade |
| Local `prevent-learn` policy and readiness checks | Compatible, reviewed images and any required hybrid registration access |
| Private Service for the proxy | Source-preserving client path and enforced network isolation |
| Learning service names in hybrid mode | Private SmartSync and Shared Files Services, durable storage and tested backups |
| HTTP forwarding to one private Service | Ingress controller or Gateway API data plane, application routes and backends |

The chart does not create public listeners, DNS records, public certificate issuers, advanced model downloads, portal credentials or application routes. The [Envoy Gateway example](../examples/envoy-gateway.yaml) is a separate reference manifest. Its structure is checked locally. Live gateway compatibility and support for other controllers remain unverified.

## Configure the private route

Start with a copy of [examples/values.yaml](../examples/values.yaml) outside the checkout. Use a dedicated namespace with default-deny policies. Keep your existing inspected path serving throughout the test.

1. Choose the [Ingress controller or Gateway API data plane](README.md#choose-the-downstream-service). Confirm the Service selects only the intended pods. Match `gateway.namespace`, `gateway.service` and `gateway.port` to the Service.
2. Set `host` to the hostname on the route and certificate. Reference the TLS Secret with `tlsSecret`. For a private CA, set `trustBundle` to a ConfigMap containing the public CA chain in `ca.crt`.
3. For offline mode, set `offline.gatewayIPv4` to the Service ClusterIP and `offline.gatewayTargetPort` to the destination **pod port**. For example, Service port 80 can map to pod port 10080. Label only the intended destination pods `waf-hop-backend=edge` for release `edge`. [Preload both images and verify egress controls](../OFFLINE.md#prepare-a-disconnected-lab).
4. Permit the intended clients to reach the proxy. Restrict the gateway listener to the proxy pods and the backend to the gateway. Check that no alternate path bypasses inspection.

### Optional hybrid configuration

For vendor-connected hybrid learning, set `offline.enabled=false`. Configure the [learning Services](../chart/waf-hop/README.md#values), durable storage and separate egress rules first. To preview the hybrid manifests locally, run the following command. Expect four resources because hybrid mode omits the NetworkPolicy.

```sh
helm template edge chart/waf-hop --namespace inspection --set offline.enabled=false
```

## Validate in isolation

Review the manifests with your own values. Verify the chosen mode, image digests, Service address, ports and policy selectors. The [Envoy Gateway example](envoy-gateway.md) walks through a specific Gateway API setup. Follow the [lab acceptance checklist](operations.md#lab-acceptance-checklist) for either routing option. A ready proxy alone cannot confirm backend connectivity.
