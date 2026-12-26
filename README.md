# Zarin WAF for Kubernetes

Zarin WAF inspects HTTPS traffic before it reaches your **Ingress controller** or **Gateway API** data plane. It uses NGINX and open-appsec to enforce a local policy. Inspection runs offline by default, without cloud registration.

[Get started](docs/getting-started.md) · [Architecture](docs/README.md) · [Chart reference](chart/waf-hop/README.md) · [Releases](https://github.com/ZarinLab/waf-hop/releases/latest)

## Install with Helm

The `waf-hop` chart installs two replicas with the basic model. [Prepare your site values](docs/platform.md), stage the pinned images and verify the [release files](docs/getting-started.md#install-on-premises).

```sh
helm install edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml --wait --timeout 15m
```

Test the private endpoint before switching traffic. The optional [Python installer](docs/getting-started.md#install-on-premises) can discover the gateway and import an advanced model.

## Operate offline

Each replica learns locally by default. Enable [private learning](docs/platform.md) to share patterns through SmartSync and Shared Files over mutual TLS. You can also [track learning progress](docs/tuning.md) and [back up encrypted history to S3](docs/learning.md).

[Offline operation](OFFLINE.md) · [Custom sites](docs/site.md) · [Operations](docs/operations.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)
