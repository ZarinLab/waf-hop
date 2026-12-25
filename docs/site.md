# Custom offline sites

Start with the [platform guide](platform.md) for a new deployment. Use
`site.enabled` when adopting an existing offline integration that needs
multiple load balancers, a compiled multi-host policy, distinct registry
pins, or its own certificate and backup contracts. This profile requires
a trusted operator who supplies the runtime. The installer targets the
bundled platform.

## Render and review

The [example](../examples/site.yaml) is a render fixture. Its images and
addresses are placeholders. Never apply it. Begin with a dedicated namespace.

```sh
helm lint chart/waf-hop --strict -f examples/site.yaml
helm template edge chart/waf-hop -n inspection -f examples/site.yaml
```

For GitOps, pin the public Git source to the reviewed release commit and
set the chart path to `chart/waf-hop`. Load the values from a separate
private source. Keep private keys, credentials and sensitive models in
pre-provisioned Secrets. Use references in volumes and environment
variables. Treat rendered manifests and release history as sensitive.

## Supply the integration

Only the site fields and the optional Cilium switch configure this
runtime. Keep offline mode on and both other learning switches off.
The [schema](../chart/waf-hop/values.schema.json) lists accepted fields.

* Put named proxy files, policy, startup code and other non-secret
  configuration in `bundles`. Text and base64 binary values remain
  literal. Use versioned names and change the matching volume references
  to roll out updates. The chart does not compile policy or execute
  templates inside these files.
* Set distinct selectors for `hop`, `merger` and `storage`. Supply the
  proxy, agent and optional event reader, plus each private backend
  and its TLS sidecar. Pin every image by digest and verify provenance.
  Configure probes, bounded shutdown hooks, readiness and anti-affinity.
  The chart rolls the proxy with zero unavailable and runs each peer as
  one replica with Recreate. Pod DNS is restricted to loopback. Provide
  the required addresses through configuration or host aliases.
* Give each front door its own annotations, traffic policy and port map.
  Match the proxy listeners and preserve the original client address.
  Peer Services target the first TLS sidecar port. Bind cleartext backends
  to loopback. Verify mutual authentication and reject unknown identities.
  Reference existing Secrets or supply cert-manager `certificates` and
  an optional CA `issuer`.
* Choose a persistent RWX `claim`. Only storage may write it. Configure
  `backup` for a single UTC CronJob with a read-only claim and an optional
  preparation step. Supply an uploader that authenticates and encrypts
  snapshots, limits retention and verifies integrity. Test recovery into
  an isolated empty volume. Never uninstall the release to roll it back.
* Treat site values as deployment code. Commands, mounts and startup
  files are privileged inputs. Digest syntax alone cannot prove security,
  model integrity, encryption or that the agent avoids cloud calls.

## Network boundaries

Use `site.network.provider: kubernetes` with an enforcing CNI. Scope
gateway access by namespace, target pod labels and TCP port. Inspection
can reach the gateway and both TLS peers. The merger can reach storage.
Storage has no egress. The optional backup pod can reach cluster DNS
and the specified `backupIPv4` on TCP 443. Restrict front-door ingress
at the load balancer and in the cluster. Verify the actual packet path
after Service address translation.

Kubernetes allows traffic granted by any matching policy. Audit broader
allows. On Cilium, set `ciliumDenyWorld: true` to add explicit world
egress denies for offline inspection and managed learning peers.
Backup has its own destination policy. If another controller already
owns all isolation, set the network object to
`{provider: external, acknowledgeIsolation: true}` only after checking
its policies. This choice renders no network objects.

Before moving traffic, compare the complete inventory, selectors, claim,
certificate references and pod templates. Run a server-side dry run.
Test allow and block decisions, disconnected startup, denied external
access, per-worker learning and a backup restore. A synchronized replica
confirms propagation. It does not measure model accuracy or give a
vendor learning grade.

## Give companions time to stop

For Linux site profiles with a custom proxy lifecycle, set
`includeCompanionDrain: true` on a `site.bundles` entry. Mount the resulting
ConfigMap directory read-only in the agent and any event reader. In their
`preStop` scripts, source the helper and call it once. For example, with a
150-second pod grace period and a proxy listening on TCP 8443, use

```sh
set -eu
. /opt/hooks/companion-drain.sh
wait_for_proxy '20FB' '' 115 120
```

List **all** proxy ports in uppercase four-digit hex separated by spaces.
Leave the second argument empty unless a private relay shares a port.
Only that relay's exact local address and port in Linux TCP table format
may be excluded. The helper needs a POSIX shell, awk, sleep, monotonic
uptime and both TCP tables. Check the rendered files and port inventory
before a rollout. Arrange endpoint withdrawal and graceful proxy shutdown
separately. This helper does not signal the proxy.

Three quiet samples allow an early exit. At 115 seconds the example
records a warning. Starting at 120 seconds, three consecutive samples
showing only orphaned FIN_WAIT1 output allow the agent to start cleanup.
An event reader can wait longer, for example until 135 seconds, to keep
the network namespace available for retransmission. Budget for each
process to exit before the pod deadline. Listeners, owned sockets,
incoming data and unreadable tables still hold the hook. The kubelet
can force termination at the deadline. Treat any warning or unacknowledged
output as a failed handoff. Verify delivery at the client before proceeding.

When upgrading a custom site, check that every companion actually sources
the installed helper. An older inline loop will keep its original behavior.
Test with concurrent slow responses and a live stream. One active client
on either IP family must keep the hook waiting even when all other sockets
have only unacknowledged output. Test a stalled client separately and
check both termination messages and exit codes.

### Request inspection limits

For a custom offline bootstrap, set `includeInspection: true` on a
`site.bundles` entry. Mount the directory read-only on the agent and
import its `inspection.py` from a trusted path. Call
`inspection.configure(Path("/etc/cp/conf"))` after local configuration
and before starting the handler. Require `inspection.verified()` on
startup and every readiness check. Treat missing or malformed configuration
as unready. See [inspection deadlines](operations.md#offline-inspection-deadlines)
for the pinned settings. The standard offline profile does this automatically.
