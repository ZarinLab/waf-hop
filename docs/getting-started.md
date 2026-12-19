# Get started with WAF Hop

[Architecture and modes](README.md) · [Chart reference](../chart/waf-hop/README.md) · [Offline guide](../OFFLINE.md)

## Preview the chart

From the repository root, use Helm to check and render an offline release. You can do this without Kubernetes credentials, container images or a network connection.

```sh
helm lint chart/waf-hop --strict -f examples/values.yaml
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
```

Look for five resources named `hop-edge` in `inspection`. The Service sends TCP 443 to NGINX on 8443. The Deployment runs two replicas. A ConfigMap supplies the policy and proxy configuration. A PodDisruptionBudget limits voluntary disruption. The NetworkPolicy restricts pod egress.

**Do not apply this example.** Its hostname, Service name and private IP are placeholders. To use a [released archive](https://github.com/ZarinLab/waf-hop/releases/latest), verify its SHA-256 checksum against the release and substitute the path to the local `.tgz` for `chart/waf-hop`.

## What you need for a lab

| Provided by the chart | Supplied by the operator |
| --- | --- |
| TLS termination for one hostname | Hostname, certificate, private key and any private CA chain |
| Two Linux amd64 replicas with one NGINX worker each | Two eligible nodes, plus a third for a surge upgrade |
| Local `prevent-learn` policy and readiness checks | Compatible, reviewed images and any required hybrid registration access |
| Private Service for the proxy | Source-preserving client path and enforced network isolation |
| Learning service names in hybrid mode | Private SmartSync and Shared Files Services, durable storage and tested backups |
| HTTP forwarding to one private Service | Ingress controller or Gateway API data plane, application routes and backends |

The chart does not create public listeners, DNS records, certificate issuers, model assets, portal credentials or application routes. The [Envoy Gateway example](../examples/envoy-gateway.yaml) is a separate reference manifest. Its structure is checked locally. Live gateway compatibility and support for other controllers remain unverified.

## Configure the private route

Start with a copy of [examples/values.yaml](../examples/values.yaml) outside the checkout. Use a dedicated namespace with default-deny policies. Keep your existing inspected path serving throughout the test.

1. Choose the [Ingress controller or Gateway API data plane](README.md#choose-the-downstream-service). Confirm the Service selects only the intended pods. Match `gateway.namespace`, `gateway.service` and `gateway.port` to the Service.
2. Set `host` to the hostname on the route and certificate. Reference the TLS Secret with `tlsSecret`. For a private CA, set `trustBundle` to a ConfigMap containing the public CA chain in `ca.crt`.
3. For offline mode, set `offline.gatewayIPv4` to the Service ClusterIP and `offline.gatewayTargetPort` to the destination **pod port**. For example, Service port 80 can map to pod port 10080. Label only the intended destination pods `waf-hop-backend=edge` for release `edge`. [Preload both images and verify egress controls](../OFFLINE.md#prepare-a-disconnected-lab).
4. Permit the intended clients to reach the proxy. Restrict the gateway listener to the proxy pods and the backend to the gateway. Check that no alternate path bypasses inspection.

### Optional hybrid configuration

For shared learning, set `offline.enabled=false`. Configure the [learning Services](../chart/waf-hop/README.md#values), durable storage and separate egress rules first. To preview the hybrid manifests locally, run the following command. Expect four resources because hybrid mode omits the NetworkPolicy.

```sh
helm template edge chart/waf-hop --namespace inspection --set offline.enabled=false
```

## Validate in isolation

Review the manifests with your own values. Verify the chosen mode, image digests, Service address, ports and policy selectors. The [Envoy Gateway example](envoy-gateway.md) walks through a specific Gateway API setup. Follow the [lab acceptance checklist](operations.md#lab-acceptance-checklist) for either routing option. A ready proxy alone cannot confirm backend connectivity.
