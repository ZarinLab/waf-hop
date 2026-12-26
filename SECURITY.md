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
- **Trivy runtime scans** check the rendered offline, supplied-model, hybrid and platform manifests, both Shieldwarden images and both SmartSync images by digest. Raw Helm templates are excluded from OpenGrep because they contain template expressions.

## Runtime checks

CI rejects any Kubernetes finding and any Medium, High or Critical
vulnerability in the scanned images. It requires Kubernetes coverage for both
modes, Alpine coverage for both images and a Go scan of the bundled
`yq` executable. Review lower-severity image findings in the logs.

Run `scripts/scan-runtime.sh` from the repository root. Before trusting
`ghcr.io` for Trivy check KSV-0125, [the validator](scripts/check-images.py)
matches both rendered deployments against the [reviewed image pair](chart/waf-hop/files/images.json).
It rejects unknown registries, repositories, digests and additional containers.
Trivy alone checks the registry hostname and can flag GHCR without the
project's trust data. No finding IDs are ignored.

Run `scripts/scan-platform.sh` for the additional learning workloads. The
[platform tests](tests/test_platform.py) check the peer pins and backup
image reference in the rendered example. The inspection and release jobs run
`scripts/build-history.sh` to scan the OCI archive before use. A private
mirror or replacement image is the operator's responsibility. Keep the
backup credentials in a dedicated Secret and restrict its object prefixes.
Only the public encryption recipient belongs in values. Isolate workloads
with a default-deny policy and check for additive grants in the namespace.

Both containers run as separate non-root users with all Linux capabilities
dropped, read-only roots, privilege escalation disabled and runtime default
seccomp. Only NGINX mounts the TLS Secret. The containers share writable
pod-local state and form one trust boundary. Limit access to the pod and
container runtime. Scanners can miss bundled or statically linked code.
Review NGINX and its matching attachment together and run both
[disconnected tests](OFFLINE.md#run-the-cold-start-test) on every image change.

## Security patches

Dependabot security updates are enabled. Routine version bumps are disabled.
[Automatic merging](.github/workflows/security-patch.yml) is limited to a signed,
single-commit Dependabot fix for a reviewed GitHub advisory. The first fixed
version must be a stable patch in the same major and minor series. Eligible
changes cover the pinned `actions/checkout` revision in both read-only CI workflows.

The [policy](scripts/security-patch.mjs) checks the exact diff and requires all
build and security jobs to succeed on the current commit against up-to-date
`main`. The decision runs from `main` without executing pull request code.
Add a `hold` label or request review to keep a patch open. Image changes,
other upgrades and unresolved findings need maintainer review. A version bump on protected
`main` triggers a chart release after inspection and security checks. The
history image ships as an offline OCI archive. This workflow does not push
images to a registry.
