# WAF Hop

Run the **open-appsec** web application firewall on Kubernetes in front of an **Ingress controller** or **Gateway API** data plane. NGINX terminates HTTPS and forwards inspected traffic to your private HTTP Service.

## Install with Helm

One chart installs two offline WAF replicas with the basic model and a local prevention policy. Enable the bundled platform for SmartSync, Shared Files, mutual TLS and durable learning. Encrypted S3 history is optional.

[Prepare your site values](docs/platform.md) and verify the [release files](https://github.com/ZarinLab/waf-hop/releases/latest), then run:

```sh
helm install edge ./waf-hop-0.5.0.tgz -n inspection -f site.yaml --wait --timeout 15m
```

Python is optional on the operator workstation. The [guided installer](docs/getting-started.md#install-on-premises) discovers the gateway and can import an advanced model. Test the private endpoint before switching traffic.

[Platform guide](docs/platform.md) · [Custom sites](docs/site.md) · [Offline operation](OFFLINE.md) · [Local tuning](docs/tuning.md) · [Recovery](docs/learning.md) · [Security](SECURITY.md) · [Chart reference](chart/waf-hop/README.md) · [Contributing](CONTRIBUTING.md)
