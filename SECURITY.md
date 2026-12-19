# Security reporting

For a suspected vulnerability, ask a maintainer for a private contact channel. If you use a public issue to request contact, omit all technical details. Wait for a private channel before sharing a reproduction.

Include the affected chart version, image digests, operating mode, expected behavior and observed impact. Use a minimal synthetic example. Keep credentials, customer data, private addresses, raw events and rendered Secrets out of reports.

## Before deployment

Review the pinned images and current advisories. Check [network isolation](OFFLINE.md#prepare-a-disconnected-lab) and [admission limits](docs/operations.md#what-readiness-measures) in your own environment. Use the [rollback procedure](docs/operations.md#roll-back-safely) if verification fails.

## Automated checks

[Security CI](.github/workflows/security.yml) runs on same-repository pull requests to main, pushes to main, manual dispatch and a daily schedule. Jobs use disposable GitHub-hosted runners with read-only repository permissions. They cannot publish releases or images.

- **OpenGrep** checks source, tests and workflows with pinned rules. Parser errors and findings rated ERROR fail the check. Review warnings in the job log.
- **Trivy** checks the source tree for secrets. A match fails CI without printing the matched value.
- **actionlint and ShellCheck** validate workflow and shell syntax.
- **Trivy runtime scans** check the rendered offline and hybrid manifests and both WAF Hop images by digest. Raw Helm templates are excluded from OpenGrep because they contain template expressions.

## Runtime checks

Every High or Critical finding fails CI. Medium vulnerabilities in either
runtime image also fail CI. Review Medium and Low Kubernetes findings in
the logs. There is no exception list.
The gate also requires Kubernetes checks for both modes, Alpine coverage
for both images and a Go scan of the agent's bundled `yq` executable.
Review the complete scan logs for lower severities and check all new
image digests with both [disconnected tests](OFFLINE.md#run-the-cold-start-test).

The containers still start as root. NGINX drops worker privileges and needs
a version-compatible attachment. Track NGINX advisories and test the module
and server together when upgrading. Both roots are read-only, privilege
escalation is disabled and the pod uses the runtime default seccomp profile.
Pod-local volumes still contain mutable state. Limit access to them and to
the container runtime. Scanners may miss bundled or statically linked code.
