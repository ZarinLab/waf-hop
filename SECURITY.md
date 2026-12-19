# Security reporting

For a suspected vulnerability, ask a maintainer for a private contact channel. If you use a public issue to request contact, omit all technical details. Wait for a private channel before sharing a reproduction.

Include the affected chart version, image digests, operating mode, expected behavior and observed impact. Use a minimal synthetic example. Keep credentials, customer data, private addresses, raw events and rendered Secrets out of reports.

## Before deployment

Review the pinned images and current advisories. Check [network isolation](OFFLINE.md#prepare-a-disconnected-lab) and [admission limits](docs/operations.md#what-readiness-measures) in your own environment. Use the [rollback procedure](docs/operations.md#roll-back-safely) if verification fails.
