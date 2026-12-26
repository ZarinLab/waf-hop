# How Shieldwarden works

[Get started](getting-started.md) · [Chart reference](../chart/waf-hop/README.md) · [Operations](operations.md) · [Back to project](../README.md)

## Choose the downstream Service

Use one private HTTP Service per release. The `gateway.*` settings identify this Service in both setups. An existing Ingress installation can keep using its controller without installing Gateway API.

| Your Kubernetes setup | Where to send inspected traffic | Where routes stay |
| --- | --- | --- |
| [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) | The private HTTP Service for your Ingress controller | Existing `Ingress` resources |
| [Gateway API](https://kubernetes.io/docs/concepts/services-networking/gateway/) | The private HTTP Service for the gateway data plane | A `Gateway` listener and its `HTTPRoute` resources |

Select the Service that handles application traffic. Keep management endpoints separate. The [Envoy Gateway walkthrough](envoy-gateway.md) shows how to identify the data plane and check its routing and trust settings.

## Follow a request

```mermaid
flowchart LR
    Client["Test client"] -->|"HTTPS · 443"| Service["ClusterIP"]
    subgraph Pod["Inspection pod (one of two)"]
        Proxy["NGINX + attachment"] <-->|"Shared memory"| Agent["open-appsec agent"]
    end
    Service -->|"TLS · 8443"| Proxy
    Proxy -->|"HTTP"| Gateway["Ingress controller or Gateway API data plane"]
    Gateway --> App["Application"]
    Agent <-->|"Optional local sharing or hybrid"| State["SmartSync + Shared Files"]
```

The extra hop adds latency and a second trust boundary. The proxy needs the original client address, the gateway must reject requests that bypass inspection, and the downstream HTTP connection must stay on a trusted network. TLS passthrough and downstream mutual TLS are unsupported.

The proxy pairs NGINX with its matching open-appsec attachment. This lets you upgrade the controller independently of a native WAF filter. Test the entire path after each upgrade, including the client address and forwarding headers.

## Choose the operating mode

| Dependency | Offline (default) | Hybrid (opt-in) |
| --- | --- | --- |
| Gateway address | Private IPv4 address | Kubernetes Service DNS |
| Agent startup | Bundled policy, basic or supplied model | Check registration and model access |
| Shared learning | [Bundled platform](platform.md) or [external peers](learning.md) | Private SmartSync and Shared Files Services |
| Network access | Chart limits egress to selected gateway pods and configured learning peers | Supply your own policy for DNS, gateway, learning and approved external services |

Offline operation still requires local certificate rotation and reviewed updates. Hybrid mode can contact external services even when upgrades are disabled. Both modes need independent ingress controls and network isolation.

## Operator and developer guides

- [Prepare a disconnected lab](../OFFLINE.md) and review the [45-day warning](../OFFLINE.md#what-happens-at-45-days).
- [Upgrade from the preview](operations.md#upgrade-from-010-alpha1), [troubleshoot readiness](operations.md#when-a-replica-stays-unready) or [roll back](operations.md#roll-back-safely).
- [Build and verify the chart](../BUILDING.md), [run the isolated tests](../OFFLINE.md#run-the-cold-start-test) or [review a policy change](../OFFLINE.md#reviewing-policy-changes).
- [Contribute a change](../CONTRIBUTING.md) or [report a security concern](../SECURITY.md).
