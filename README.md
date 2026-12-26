<a href="https://zarinlab.github.io/shieldwarden/"><img src="docs/brand/shieldwarden.svg" alt="Shieldwarden" width="72" height="72"></a>

# Shieldwarden WAF for Kubernetes

Shieldwarden is a web application firewall by ZarinLab. It inspects HTTPS traffic before it reaches your **Ingress controller** or **Gateway API** data plane. It combines NGINX with open-appsec machine learning to enforce a local policy. Inspection runs offline by default, without cloud registration.

[Website](https://zarinlab.github.io/shieldwarden/) · [Guides](https://zarinlab.github.io/shieldwarden/guides/) · [Get started](https://zarinlab.github.io/shieldwarden/getting-started/) · [Architecture](https://zarinlab.github.io/shieldwarden/architecture/) · [Chart reference](https://zarinlab.github.io/shieldwarden/configuration/) · [Releases](https://github.com/ZarinLab/shieldwarden/releases/latest)

Built on [open-appsec](https://github.com/openappsec/openappsec) and its [NGINX attachment](https://github.com/openappsec/attachment). See the [upstream credits](https://zarinlab.github.io/shieldwarden/#credits) and [runtime notices](images/NOTICE).

## Install with Helm

The `waf-hop` chart installs two replicas with the basic model. You can [obtain the optional advanced model from open-appsec](https://zarinlab.github.io/shieldwarden/models/#obtain-the-advanced-model) and supply it through Helm. [Prepare your site values](docs/platform.md), stage the pinned images and verify the [release files](docs/getting-started.md#install-on-premises).

```sh
helm install edge ./waf-hop-0.5.4.tgz -n inspection -f site.yaml --wait --timeout 15m
```

Test the private endpoint before switching traffic. The optional [Python installer](docs/getting-started.md#optional-python-installer) can discover the gateway and import an advanced model.

## Operate offline

Each replica learns locally by default. Enable [private learning](docs/platform.md) to share patterns through SmartSync and Shared Files over mutual TLS. You can also [track learning progress](docs/tuning.md) and [back up encrypted history to S3](docs/learning.md).

[Offline operation](OFFLINE.md) · [Custom sites](docs/site.md) · [Operations](docs/operations.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)
