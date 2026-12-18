# WAF Hop

A Kubernetes Helm preview for teams that want to keep their ingress controller. The proxy terminates TLS, runs the open-appsec NGINX attachment alongside the agent and forwards requests to a private HTTP Service. The existing controller still owns application routes. This is an independent project.

    TLS client → inspection proxy → private ingress or gateway → application
                      ↕
             private learning services (hybrid only)

**Review preview only.** The chart has no public listener, DNS automation or certificate issuer. Its only Service is a ClusterIP. Do not expose it or replace a working WAF on the basis of a successful render. The pinned reference images have outstanding package advisories. Review maintained digests and validate the complete combination before use.

**Restricted network?** Use the [offline preview and cold-start test](OFFLINE.md).
The default remains hybrid. Offline mode uses a bundled local policy, requires
preloaded images and omits cloud registration and shared learning.

## Scope

One HTTPS hostname per release. One NGINX worker per replica. Two Linux amd64 replicas with independent agent state, a shared memory channel inside each pod and no mounted Kubernetes credentials. A third eligible node is needed for a surge upgrade. Size memory, connections and storage from measurements. The example 10 MiB body limit and 300 second idle timeout are deliberate test settings.

The chart does not deploy learning databases, a model, portal credentials or application routes. In hybrid mode the learning service names resolve in the release namespace. Restrict workload creation there to operators who manage both the proxy and its learning endpoints. Supply compatible, privately reachable SmartSync and Shared Files Services with durable storage, access controls, tested backups and exactly one merger. Confirm both agents can contribute and consume state. Do not attach an existing production learning store to a lab deployment.

## Review locally

Use Helm, Python 3 with PyYAML, and Node.js.

```sh
helm lint chart/waf-hop --strict
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
python3 -B tests/check.py
node tests/gate.mjs
```

These checks exercise rendering, schema rejection, policy event matching and receipt expiry. They cannot confirm real inspection, network enforcement or controller behavior.

## Prepare the example

1. Use a dedicated namespace for the proxy and limit who can create pods there. Select a dedicated private controller with an HTTP listener. Never leave a parallel public route to the same application. The first preview assumes a trusted, isolated downstream network. It does not support TLS passthrough or mutual TLS on the downstream leg.
2. Review [the Envoy Gateway example](examples/envoy-gateway.yaml) and the [Envoy Gateway API reference](https://gateway.envoyproxy.io/docs/api/extension_types/). Adapt the GatewayClass, route namespace, backend, hostname and data-plane namespace. The example assumes unmerged data planes. Verify actual pod labels and the target port behind the Service. Its listener port and container port can differ. Configure the real private Service name in [the values file](examples/values.yaml).
3. Enforce the policy on **gateway pods in their own namespace** before routing. Both the proxy namespace and matching pod labels must be required in the same peer. Kubernetes allow policies are additive. Check every other policy, exposed address, listener, node route, in-cluster Service and application route. Restrict application ingress to the gateway as well. Require an enforcing network plugin. Verify a direct request from an unrelated pod is denied, including from a pod using the same labels in another namespace.
4. Preserve the TCP source address. Start with a direct connection from a controlled client to the ClusterIP. The proxy sets X-Real-IP and X-Forwarded-For from its TCP peer address and uses the configured hostname. It cannot recover the original address behind source NAT or a terminating proxy and has no PROXY protocol listener.
   - Verify the client IP at the proxy, agent, gateway and application. Check the host and HTTPS scheme seen by the application.
   - Test user-supplied forwarding and X-Envoy-* headers at every hop. The proxy leaves some vendor headers intact. Disable downstream trust in unverified identity and routing headers.
   - Replace the documentation CIDR with the exclusive proxy range. Reject configurations that require trusting an entire shared pod network.
5. Provide a TLS Secret with tls.crt and tls.key. Match the configured DNS name and provide a complete certificate chain. For a private issuer, set trustBundle to a ConfigMap with only the public CA chain at ca.crt. Rotate certificates and trust with versioned names and a supervised rollout. No private key is mounted in the agent.
6. The default hybrid chart installs no network policies. For the disconnected path follow [the offline instructions](OFFLINE.md). Before installing, deny ingress and egress by default for the hop pods and add explicit rules for the intended front end and required destinations. Confirm enforcement with both allowed and unrelated clients. Restrict egress to necessary DNS, learning, gateway and reviewed registration destinations. Local policy management does not guarantee disconnected startup. Confirm permitted registration and model access for the chosen engine. Ordinary NetworkPolicy cannot allow a DNS name by itself. Review logs and retention separately. Do not forward unsanitized event logs.

## Admission and failure behavior

The block control uses an explicit URL drop exception. It checks local policy enforcement and event correlation. It cannot establish the quality of attack detection or coverage of the application routes. Verify those separately using a synthetic test suite. Confirm the selected agent writes the expected policy file, status text and event fields under load and through log rotation.

A single default policy in prevent-learn mode reserves two static paths. Only loopback can read the control files. A new proxy generates a distinct ID. The agent checks compiled prevention, three local blocked HTTPS requests with matching fresh Prevent events, and allowed controls. It then writes a receipt. The NGINX probe also checks the attachment socket and a loopback-only admission endpoint. Proxy workers verify matching IDs and a receipt younger than 75 seconds before routing. Missing or expired proof returns 503. Health checks do not contact the application.

Every 30 seconds the agent readiness probe attempts renewal with one sample if the same generation still has a fresh receipt. Otherwise it requires three. Failed checks remove the receipt. A killed or stalled probe may leave it in place until expiry. The proxy readiness probe also updates the local admission file. Event delays or a burst exceeding the 512 KiB search window per log can cause a 503 even when inspection works. Measure this under load before selecting probe intervals.

This is sampled assurance. The attachment may pass traffic between an engine failure and withdrawal of the receipt. Withdrawal affects new application requests. It does not terminate active streams or upgraded WebSockets. The 300-second idle timeout does not bound the life of an active connection. Require an independently tested drain or connection deadline if active sessions must end on withdrawal. Measure the delay from failure to withdrawal before considering use. Do not rely on this preview where uninterrupted fail-closed behavior is mandatory. Old configuration mounts use fixed file subpaths. Changes require a new pod template and new verification.

## Restart and recovery

The preview uses readiness probes only. A process exit triggers container restart. A hung process can remain unready indefinitely. Alert on sustained withdrawal and replace one replica at a time after checking available inspected capacity. Agent configuration and data volumes survive a container restart but disappear on pod replacement. Check disk limits, log growth and registration before replacing a pod. Hybrid mode resolves the gateway Service at startup. Offline mode uses its configured IP. Recheck the address and roll the proxy if the Service is recreated with a different IP.

Rotate the Secret and trust bundle using new names before expiry. The configuration checksum does not cover their contents. Expiry can withdraw both replicas at once. Prove overlap between old and new trust chains through a rolling change and a rollback. Rehearse a failed surge with registration unavailable. Keep verified pods serving and halt the rollout if a new pod cannot qualify. A rollback that needs fresh pods may fail for the same reason.

## Acceptance and rollback

In a disposable environment verify the proxy is unavailable before admission, both control outcomes, HTTPS identity, application authentication, uploads and byte integrity, WebSocket connections, timeouts and controlled shutdown. Terminate each component separately and measure admission and recovery. Test node loss, denied gateway access, long connections and certificate rotation. Confirm sanitized detection delivery and two learning windows. Rehearse loss of upstream downloads and registration from a cold start.

Keep the existing inspected path serving while the preview is evaluated. On any failure withdraw the preview and restore the previous verified proxy and routing configuration. Preserve certificates, policies and learning volumes. Never fall back to direct public ingress.

| Integration | Current evidence |
| --- | --- |
| Envoy Gateway | Reference manifests and local structural checks only |
| Other controllers | Compatibility not established |
