# WAF Hop

**Keep your Kubernetes ingress controller. Add an inspection layer in front of it.**

WAF Hop is an independent Helm chart that runs the open-appsec NGINX attachment and agent together. The proxy terminates TLS and forwards admitted requests to a private HTTP Service. Your existing ingress controller or gateway keeps its application routes.

[Offline mode](OFFLINE.md) · [Build the chart](BUILDING.md) · [Review locally](#review-locally) · [Chart settings](chart/waf-hop/README.md) · [Envoy Gateway example](docs/envoy-gateway.md) · [Operations](docs/operations.md) · [Contributing](CONTRIBUTING.md)

> [!WARNING]
> **Alpha preview for isolated evaluation.** The reference images have outstanding package advisories. The chart creates an internal Service. Only offline mode adds an egress policy. Both modes require independent network isolation. Keep your current inspected path in service. Review the image digests and isolate the entire example before sending synthetic traffic.

## Choose a mode

- **Hybrid** is the default. It uses private learning services and may contact external services even with upgrades disabled.
- **Offline** uses preloaded images, a bundled local policy and a static gateway IP. It omits shared learning and cloud registration. Read the [offline guide](OFFLINE.md) for the cold-start test and the installer’s 45-day warning.

## Why a separate proxy?

A gateway upgrade can depend on a matching version of a native WAF filter. WAF Hop moves that dependency to the inspection proxy. The gateway can keep its own release schedule, and the proxy and agent can be tested together. Each gateway upgrade still needs end-to-end checks.

```mermaid
flowchart LR
    Client["Test client"] -->|"HTTPS · 443"| Service["ClusterIP"]
    subgraph Pod["Inspection pod (one of two)"]
        Proxy["NGINX + attachment"] <-->|"Shared memory"| Agent["open-appsec agent"]
    end
    Service -->|"TLS · 8443"| Proxy
    Proxy -->|"HTTP"| Gateway["Private gateway"]
    Gateway --> App["Application"]
    Agent <-->|"Hybrid learning"| State["SmartSync + Shared Files"]
```

The extra hop adds latency and a second trust boundary. The proxy needs the original client address, the gateway must reject requests that bypass inspection, and the downstream HTTP connection must stay on a trusted network. TLS passthrough and downstream mutual TLS are outside this preview.

## Review locally

To inspect the chart, run these commands from the repository root with Helm installed. They require no cluster, credentials or running containers.

```sh
helm lint chart/waf-hop --strict
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
```

Expect four resources named `hop-edge` in `inspection` — a ClusterIP Service, a two-replica Deployment, a ConfigMap and a PodDisruptionBudget. The rendered example still contains a placeholder gateway name. **Do not apply it as rendered.**

For the full local suite, use Helm, Node.js 22 or newer, and Python 3.10 or newer with PyYAML. On Linux or macOS, [uv](https://docs.astral.sh/uv/) can supply PyYAML in an isolated environment.

```sh
uv run --with PyYAML==6.0.5 ./scripts/check.sh
```

If PyYAML is already installed for `python3`, run `./scripts/check.sh` directly. The suite checks both renders, the example’s wiring, schema rejection, probe behavior and the JavaScript admission decision. It uses simulated inputs for the probes. It does not start the WAF or validate live traffic.

## What you need for a lab

| Provided by the chart | Supplied by the operator |
| --- | --- |
| One HTTPS hostname per release | Certificate, private key and any private CA chain |
| Two Linux amd64 replicas with one NGINX worker each | Two eligible nodes, plus a third for a surge upgrade |
| Local `prevent-learn` policy and readiness checks | Compatible, reviewed images and any required hybrid registration access |
| Private Service for the proxy | Source-preserving client path and enforced network isolation |
| Learning service names in hybrid mode | Private SmartSync and Shared Files Services, durable storage and tested backups |
| HTTP forwarding to one gateway Service | Private controller, application routes and backends |

The chart does not create public listeners, DNS records, certificate issuers, model assets, portal credentials or application routes. The [Envoy Gateway example](examples/envoy-gateway.yaml) is a separate reference manifest. Its structure is checked locally. Live gateway compatibility and support for other controllers remain unverified.

## How to evaluate it

1. **Map the boundaries.** Follow the [Envoy Gateway walkthrough](docs/envoy-gateway.md) to identify the actual gateway pods, ports, namespace and trusted addresses.
2. **Review the settings.** Compare [chart defaults](chart/waf-hop/README.md) with [example overrides](examples/values.yaml). Confirm which resources must exist before startup.
3. **Test failure and recovery.** Use the [operations guide](docs/operations.md) to verify inspection, learning, client identity, connection draining and rollback in a disposable environment.

## Admission and failure behavior

> [!IMPORTANT]
> Readiness is sampled. New requests may still pass through after an engine failure until a check withdraws admission or the last successful check expires. Existing streams can continue after withdrawal. Environments requiring continuous fail-closed enforcement need stronger guarantees than this preview provides.
