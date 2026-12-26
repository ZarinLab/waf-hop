# Configuration examples

Start with the [installation guide](../docs/platform.md) to decide which files you need. These are examples for review. Replace the hostnames, tenant, selectors, addresses, model inputs and image digests before rendering. Keep private keys and passwords in separate Secrets.

## Base site values

Use this file with the [Envoy Gateway walkthrough](../docs/envoy-gateway.md). The chart forwards inspected traffic to the private data plane. Verify the Service port and actual pod port separately.

## Envoy Gateway resources

Apply the network restrictions before opening a route. This file contains Kubernetes resources, so do not pass it to Helm as a values file.

## Private learning

Layer this override on top of your base values to add [SmartSync and Shared Files](../docs/learning.md). Generate a new, stable tenant ID for the installation.

## Encrypted history

Use a dedicated bucket prefix for this tenant. Keep the private decryption identity outside the cluster and [practice a restore](../docs/learning.md#verify-move-or-restore-one-point-in-time) before relying on scheduled backups.

## Tuning dashboard

Follow the [dashboard guide](../docs/tuning.md) to prepare local persistent storage, an identity proxy and the separate database backup.

## Custom integration

This render fixture exercises the [custom site interface](../docs/site.md). It replaces the standard integration. Do not combine it with the bundled platform or use its placeholder files on a live route.
