# Get started with Shieldwarden

[Architecture and modes](README.md) · [Chart reference](../chart/waf-hop/README.md) · [Offline guide](../OFFLINE.md)

## Install on premises

**Use Helm for the standard installation.** One chart deploys Shieldwarden and any optional services you enable. The bundled open-appsec machine learning model works offline. You can also [obtain the optional advanced model](models.md#obtain-the-advanced-model) separately. You need Helm 3 or 4 and kubectl on your workstation. Python is optional.

1. Check your Kubernetes context and the [cluster prerequisites](#what-you-need-for-a-lab). Use a dedicated namespace, two eligible nodes, a TLS Secret and a private Ingress controller or Gateway API data plane. Keep the existing route serving while you test.
2. Download `waf-hop-0.5.4.tgz` and `SHA256SUMS` from [Shieldwarden v0.5.4](https://github.com/ZarinLab/shieldwarden/releases/tag/v0.5.4). Verify the release source and match the chart digest to its entry in `SHA256SUMS`. The chart keeps the `waf-hop` name for existing installations.
3. [Preload the pinned images](../OFFLINE.md#prepare-a-disconnected-lab). Create your own `site.yaml` using the [private route settings](#configure-the-private-route). For shared learning, add the [platform values](platform.md#prepare-a-site) to the same file before installing.

Review the rendered resources, including the gateway selector and network policy. Use the actual namespace and values for your cluster.

~~~sh
kubectl config current-context
helm lint ./waf-hop-0.5.4.tgz --strict -f site.yaml
helm template edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml
~~~

For a new release, install the reviewed chart and check both replicas.

~~~sh
helm install edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml --wait --timeout 15m
kubectl -n inspection rollout status deployment/hop-edge
kubectl -n inspection get pods,svc
~~~

Expect a private Service and two ready inspection pods. Verify [allowed and blocked requests](operations.md#lab-acceptance-checklist) from a permitted test client before switching traffic. The default policy can block real requests. For an existing release, follow the [upgrade and rollback guide](operations.md).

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

## Choose a model

The **basic model** is bundled with the pinned agent image. Leave the model settings empty to use it.

For the **advanced model**, use the [open-appsec portal](https://my.openappsec.io/) if your account has access. Follow the [model download and Helm instructions](models.md#obtain-the-advanced-model). Store the compressed model as `waap.data.gz` in a dedicated Secret in the release namespace. Set `offline.modelSecret` to its name and `offline.modelSHA256` to the lowercase SHA-256 of the uncompressed `waap.data`. Review the [model settings](../chart/waf-hop/README.md#values). Never commit the model. Use Secret encryption, restricted RBAC and redacted audit logs.

For rotation, create a new Secret and update both values in a reviewed Helm upgrade. Keep the prior Secret through the rollback period. There is no automatic subscription refresh.

## Optional services

The [platform](platform.md) can provision private learning, storage and scheduled encrypted backup in the same Helm release. You can also [connect existing services](learning.md). The first install works without them. Hybrid mode is a separate Helm option that may contact the vendor.

## Preview the chart

From the repository root, use Helm to check and render an offline release. You can do this without Kubernetes credentials, container images or a network connection.

```sh
helm lint chart/waf-hop --strict -f examples/values.yaml
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
```

Look for five resources named `hop-edge` in `inspection`. The Service sends TCP 443 to NGINX on 8443. The Deployment runs two replicas. A ConfigMap supplies the policy and proxy configuration. A PodDisruptionBudget limits voluntary disruption. The NetworkPolicy restricts pod egress.

**Do not apply this example.** Its hostname, Service name and private IP are placeholders. To use a [released archive](https://github.com/ZarinLab/shieldwarden/releases/latest), verify its SHA-256 checksum against the release and substitute the path to the local `.tgz` for `chart/waf-hop`.

## Optional Python installer

Skip this section if you installed with Helm. For a **new offline release** on Kubernetes 1.27 or later, the Python helper can discover the gateway settings and import a model. It still invokes Helm. It requires Python 3.10+, Helm 3 or 4 and kubectl on the operator workstation. It never downloads a model or requests a portal token.

Download `install.py` alongside the chart from the same release and verify both digests. For an interactive preview run `python3 install.py --interactive`. From a reviewed source checkout, use `python3 tools/install.py` instead. For a non-interactive preview, replace the example values below.

~~~sh
python3 install.py --context lab --namespace inspection \
  --host app.example.org --tls-secret app-tls \
  --gateway ingress/private-http --port 80
~~~

Use `--gateway` for the namespace/Service and `--port` for its HTTP Service port. Add `--ca` for a private CA ConfigMap. Pass `--tenant <uuid>` to include the bundled services or use `-f site.yaml` for extra settings. Repeat `-f` for backup settings and the verified history image. Discovered gateway and explicit installer inputs take precedence. With connected nodes, `--pull-images` permits kubelet to fetch missing images from GHCR without changing pod egress.

Review the preview before adding `--apply`. For an advanced model, use `--model /secure/open-appsec-advanced-model.tgz` or `--model /secure/waap.data`.

The installer reads the Service and its EndpointSlices. It requires ready IPv4 pod endpoints on one target port. It copies the Service selector into the egress rule without changing gateway labels. Confirm those labels select only the intended gateway. Repeat discovery if the Service or its selector changes. You need read access to these objects and permission to install the chart in the target namespace.

Helm waits for readiness and requests rollback on installation failure. The installer also waits for the Deployment rollout. If that last check fails, inspect `helm status edge` and the pods in the chosen context and namespace. A successful install creates a **private** Service. Test the existing route from a permitted client, including an expected block and an allowed request, before directing clients to it. Follow the [lab checklist](operations.md#lab-acceptance-checklist). The installer leaves public listeners, DNS, certificates and your existing traffic path untouched.

The installer reads a single root `waap.data`, checks its structure and creates an immutable, agent-only Kubernetes Secret. It accepts at most 32 MiB expanded and 1 MiB after gzip compression of the model. Helm receives only its name and the SHA-256 of the uncompressed bytes. This pin detects changes. Verify publisher identity separately. A missing or mismatched model prevents readiness. The installer cannot verify entitlements or model accuracy.

Helm never deletes installer-created model Secrets, including on a failed install. Remove them separately after verifying no deployment or rollback version needs them.
