# Evaluate Shieldwarden with Envoy Gateway

This walkthrough maps the [reference manifests](../examples/envoy-gateway.yaml) to a disposable lab. It assumes a private Envoy Gateway data plane dedicated to one Gateway (no merging), the Gateway API and the [Envoy Gateway extensions](https://gateway.envoyproxy.io/docs/api/extension_types/). Check the installed API versions and the controller's support for each field. The YAML is a design example. Applying it unchanged could leave the listener unprotected.

## Map the example

| Resource | Example | Check before use |
| --- | --- | --- |
| Helm release | `edge` in `inspection` | Only trusted operators can create or relabel workloads here. |
| Proxy Service | `hop-edge` in `inspection` | Only authorized lab clients can reach TCP 443. |
| EnvoyProxy and Gateway | Both named `inspected` in `routes` | Class `eg` provisions a dedicated ClusterIP with no external listener. |
| Gateway pods | `envoy-gateway-system` | Confirm the generated Service, pod labels, addresses and target port. |
| ClientTrafficPolicy | `inspected` in `routes` | The policy targets this Gateway and trusts only the proxy's exclusive source range. |
| HTTPRoute | `sample` in `routes` | The `private-http` listener accepts routes from its own namespace. The backend Service `sample` on port 80 must exist there. |

### 1. Isolate the lab first

Use dedicated namespaces and a network plugin that enforces [Kubernetes NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/). Establish default denial before creating listeners or routes. Keep the existing inspected path separate and serving. For the default [offline mode](../OFFLINE.md) keep ingress isolation, omit learning and DNS, and use the chart’s gateway-only egress rule.

- Allow the intended client path to the proxy pods on TCP 8443. In hybrid mode limit proxy egress to required DNS, gateway, learning and approved registration or model destinations. Standard NetworkPolicy cannot allow a hostname directly. Check what happens on cold start if a destination is unavailable.
- Limit creation of workloads, policies and routes in all three namespaces. Restrict access to the backend to the intended gateway pods. Review every additional allow policy, Service, node path and exposed address for bypasses.
- For hybrid mode prepare isolated SmartSync and Shared Files Services in `inspection` with durable lab storage and one merger. Never connect them to a live learning store. See the [chart settings](../chart/waf-hop/README.md) for names and dependencies.

### 2. Find the data plane

Set `LAB_CONTEXT` to the disposable cluster's context. Once the isolated Gateway and EnvoyProxy exist, inspect the resources before attaching the HTTPRoute. Adapt the names if you changed them.

```sh
: "${LAB_CONTEXT:?Set LAB_CONTEXT to your disposable cluster context}"
kubectl --context "$LAB_CONTEXT" -n routes describe gateway inspected
kubectl --context "$LAB_CONTEXT" -n envoy-gateway-system get services
kubectl --context "$LAB_CONTEXT" -n envoy-gateway-system get pods -o wide \
  -l 'gateway.envoyproxy.io/owning-gateway-namespace=routes,gateway.envoyproxy.io/owning-gateway-name=inspected'
```

Stop if the selector misses a gateway replica or selects unrelated pods. With `GATEWAY_SERVICE` set to the generated Service name, compare its selector, address and ports with the endpoints.

```sh
kubectl --context "${LAB_CONTEXT:?}" -n envoy-gateway-system describe service "${GATEWAY_SERVICE:?}"
kubectl --context "${LAB_CONTEXT:?}" -n envoy-gateway-system get endpointslices \
  -l "kubernetes.io/service-name=${GATEWAY_SERVICE:?}" -o wide
```

The example sends HTTP to **Service port 80**. The NetworkPolicy uses **pod port 10080**. Check how the network plugin handles address translation. Use the actual destination port for enforcement. Keep the namespace and pod selectors together in a single `from` entry so both must match. This policy selects the **gateway** pods and only covers ingress to them. For the default offline release `edge`, label the gateway pods `waf-hop-backend=edge` and set `offline.gatewayTargetPort` to the verified pod port. Use the Service IP for `offline.gatewayIPv4`.

### 3. Configure trust and routing

1. Copy [the overrides](../examples/values.yaml) outside the checkout. Replace the sample gateway IP, target port, Service placeholder, namespace and Service port. Keep `host`, certificate name coverage, listener hostname and route hostname aligned.
2. Provision the `app-tls` Secret in `inspection` with the certificate chain and key. For a private CA, supply `lab-trust` with the public CA chain in `ca.crt`. For a chain trusted by the agent image, set `trustBundle` to `""`.
3. Replace `192.0.2.0/28` in the ClientTrafficPolicy. It is a documentation address range. Require a range used exclusively by these proxies as seen at the gateway. Stop if this requires trusting a shared pod network or a shared NAT address.
4. Review the rendered chart and adapted resources together. Confirm the network controls are effective before routing. Check Gateway conditions `Accepted` and `Programmed`, policy acceptance and HTTPRoute conditions `Accepted` and `ResolvedRefs` for the intended parent. Verify an unrelated pod, including a lookalike in another namespace, cannot reach the gateway directly. Check backend isolation separately.

### 4. Verify the client path

Use a controlled in-cluster client that connects directly to the proxy ClusterIP without source NAT. The proxy derives `X-Real-IP` and `X-Forwarded-For` from the TCP peer, sets `X-Forwarded-Proto` to `https` and forwards the configured host. It has no PROXY protocol listener. It cannot reconstruct addresses lost at an earlier proxy.

With a lab endpoint that returns a known response, set `HOST`, `HOP_IP` and `LAB_CA` to the configured hostname, proxy ClusterIP and path to the public CA bundle. Wait for both replicas to qualify.

```sh
curl --noproxy '*' --fail --show-error --max-time 10 \
  --resolve "${HOST:?}:443:${HOP_IP:?}" --cacert "${LAB_CA:?}" "https://${HOST}/"
```

Compare the response with the expected backend result. Verify the client address at the proxy, agent, gateway and application using sanitized lab observations. Check the application sees the original host and HTTPS scheme. Test user-supplied forwarding and `X-Envoy-*` headers. Some vendor headers can pass through. Disable downstream trust in unverified identity or routing headers.

Continue with the [acceptance and recovery checks](operations.md) before drawing conclusions about compatibility.

## Check proxy shutdown independently

The Helm chart controls Shieldwarden. The gateway controller owns its own
proxy pods. Check the node shutdown allowance for ordinary pods after
reserving time for critical workloads. For example, with 40 seconds
available, the following fragment under the existing EnvoyProxy
`spec` leaves 15 seconds for exit and cleanup.

```yaml
shutdown:
  drainTimeout: 25s
  minDrainDuration: 10s
  healthCheckFailureDelay: 0s
```

Use zero delay only when the upstream load balancer needs no additional
health-check interval. Review the [shutdown options](https://gateway.envoyproxy.io/docs/tasks/operations/graceful-shutdown/)
for your controller version. Dry-run the manifest, then inspect the
generated Deployment and its pre-stop arguments. Keep one spare replica
during upgrades. Account for the old proxies' drain time when setting
minimum readiness. Test reconnects and verify both proxy and shutdown
manager exit codes before scheduling node maintenance.
