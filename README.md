# WAF Hop

**Add a web application firewall in front of your Kubernetes Ingress controller or Gateway API implementation.**

WAF Hop is an independent Helm chart that runs NGINX with the open-appsec attachment and agent. NGINX terminates TLS, inspects requests and forwards allowed traffic to a private HTTP Service. Your existing controller keeps routing requests to applications.

| Your Kubernetes setup | Where to send inspected traffic | Where routes stay |
| --- | --- | --- |
| [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) | The private HTTP Service for your Ingress controller | Existing `Ingress` resources |
| [Gateway API](https://kubernetes.io/docs/concepts/services-networking/gateway/) | The private HTTP Service for the gateway data plane | A `Gateway` listener and its `HTTPRoute` resources |

Choose one path per release. The chart’s `gateway.*` values describe the private Service for either path. You can keep an existing Ingress setup without installing Gateway API. For the newer Gateway API path, see the [Envoy Gateway walkthrough](docs/envoy-gateway.md).

[Offline mode](OFFLINE.md) · [Build the chart](BUILDING.md) · [Review locally](#review-locally) · [Chart settings](chart/waf-hop/README.md) · [Operations](docs/operations.md) · [Contributing](CONTRIBUTING.md)

> [!WARNING]
> **Evaluate in isolation before routing traffic.** The reference images have outstanding package advisories. The chart creates an internal Service. Only offline mode adds an egress policy. Both modes require independent network isolation. Keep your current inspected path in service. Review the image digests and isolate the entire example before sending synthetic traffic.

## Choose a mode

**Offline is the default in 0.1.0.** It requires preloaded images and a private gateway Service IPv4 address. It loads a bundled local policy without DNS, cloud registration or shared learning. Missing gateway information stops rendering. Read the [offline setup and clock tests](OFFLINE.md) before deploying.

**Hybrid is optional.** Set `offline.enabled=false` to resolve the gateway by Service name and use private learning services. Hybrid mode may contact external services even with upgrades disabled. It needs a separately reviewed network policy.

### Upgrading from 0.1.0-alpha.1

Choose the mode explicitly on upgrade. Inspect saved values for an old `offline.enabled=false`, including values retained by `--reuse-values`. For offline operation preload both image digests, label the gateway pods, and set `offline.enabled=true`, `offline.gatewayIPv4` and `offline.gatewayTargetPort`. For an existing hybrid deployment, set `offline.enabled=false` and review its egress rules. Test on a separate route before changing a working deployment. A rolling upgrade can temporarily run both modes. Retire old pods and remove obsolete network grants before relying on offline isolation.

## Why a separate proxy?

A gateway upgrade can depend on a matching version of a native WAF filter. WAF Hop moves that dependency to the inspection proxy. The Ingress controller or gateway can keep its own release schedule, and the proxy and agent can be tested together. Each gateway upgrade still needs end-to-end checks.

```mermaid
flowchart LR
    Client["Test client"] -->|"HTTPS · 443"| Service["ClusterIP"]
    subgraph Pod["Inspection pod (one of two)"]
        Proxy["NGINX + attachment"] <-->|"Shared memory"| Agent["open-appsec agent"]
    end
    Service -->|"TLS · 8443"| Proxy
    Proxy -->|"HTTP"| Gateway["Ingress controller or Gateway API data plane"]
    Gateway --> App["Application"]
    Agent <-->|"Hybrid learning"| State["SmartSync + Shared Files"]
```

The extra hop adds latency and a second trust boundary. The proxy needs the original client address, the gateway must reject requests that bypass inspection, and the downstream HTTP connection must stay on a trusted network. TLS passthrough and downstream mutual TLS are unsupported.

## Review locally

To inspect the chart, run these commands from the repository root with Helm installed. They require no cluster, credentials or running containers.

```sh
helm lint chart/waf-hop --strict -f examples/values.yaml
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
```

Expect five resources named `hop-edge` in `inspection` — a ClusterIP Service, a two-replica Deployment, a ConfigMap, a PodDisruptionBudget and an egress NetworkPolicy. The rendered example still contains a sample gateway address and a placeholder Service name. **Do not apply it as rendered.**

For the static suite, use Helm, Node.js 22 or newer, and Python 3.10 or newer with PyYAML. On Linux or macOS, [uv](https://docs.astral.sh/uv/) can supply PyYAML in an isolated environment.

```sh
uv run --with PyYAML==6.0.3 ./scripts/check.sh
```

If PyYAML is already installed for `python3`, run `./scripts/check.sh` directly. The suite checks offline and hybrid renders, the example’s wiring, schema rejection, probe behavior and the JavaScript admission decision. It uses simulated inputs for the probes. The [isolated runtime tests](OFFLINE.md#run-the-cold-start-test) exercise the WAF separately.

## What you need for a lab

| Provided by the chart | Supplied by the operator |
| --- | --- |
| One HTTPS hostname per release | Certificate, private key and any private CA chain |
| Two Linux amd64 replicas with one NGINX worker each | Two eligible nodes, plus a third for a surge upgrade |
| Local `prevent-learn` policy and readiness checks | Compatible, reviewed images and any required hybrid registration access |
| Private Service for the proxy | Source-preserving client path and enforced network isolation |
| Learning service names in hybrid mode | Private SmartSync and Shared Files Services, durable storage and tested backups |
| HTTP forwarding to one private Service | Ingress controller or Gateway API data plane, application routes and backends |

The chart does not create public listeners, DNS records, certificate issuers, model assets, portal credentials or application routes. The [Envoy Gateway example](examples/envoy-gateway.yaml) is a separate reference manifest. Its structure is checked locally. Live gateway compatibility and support for other controllers remain unverified.

## How to evaluate it

1. **Map the boundaries.** Identify the Ingress controller or gateway pods behind the private Service. Verify the namespace, target port and trusted addresses. Only the inspection proxy should be able to reach the listener.
2. **Review the settings.** Compare [chart defaults](chart/waf-hop/README.md) with [example overrides](examples/values.yaml). Confirm which resources must exist before startup.
3. **Test failure and recovery.** Use the [operations guide](docs/operations.md) to verify inspection, learning, client identity, connection draining and rollback in a disposable environment.

## Admission and failure behavior

> [!IMPORTANT]
> Readiness is sampled. New requests may still pass through after an engine failure until a check withdraws admission or the last successful check expires. Existing streams can continue after withdrawal. Environments requiring continuous fail-closed enforcement need stronger guarantees than sampled checks provide.
