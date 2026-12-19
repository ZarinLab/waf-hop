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
- **Trivy runtime scans** check the rendered offline and hybrid manifests and both upstream images by digest. Raw Helm templates are excluded from OpenGrep because they contain template expressions.

### Existing upstream and workload findings

The [comparison file](.github/runtime-high.tsv) records existing High results for the two pinned images and rendered workloads. These include Alpine package advisories, writable root filesystems and default pod security contexts. CI prints all findings and warns while these risks remain. It rejects all Critical results and any additional High result, including a changed image digest or package version. A passing comparison does not establish that the workloads are free of vulnerabilities.

Review the full log before deployment. Remove resolved entries as fixes land. Never regenerate the comparison file just to pass CI. Verify any image change with both disconnected runtime tests and a separate isolation review.
