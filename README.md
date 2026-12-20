# WAF Hop

WAF Hop is a Helm chart that runs the **open-appsec** web application firewall in front of your Kubernetes **Ingress controller** or **Gateway API** implementation. NGINX terminates TLS and forwards allowed requests to your existing private HTTP Service. Your routes stay in place.

`Client → HTTPS → WAF Hop → HTTP → private controller or gateway → application`

**Offline by default.** Inspection uses a bundled local policy. Preload both images and set `offline.gatewayIPv4` to your private Service IP. Optionally [share and back up learning](docs/learning.md) without cloud registration. Enable hybrid mode with `offline.enabled=false`.

**Preview locally.** Render the chart from the repository root without a cluster. The [example](examples/values.yaml) uses a placeholder IP and is for review only.
```sh
helm template edge chart/waf-hop --namespace inspection -f examples/values.yaml
```

> [!IMPORTANT]
> Review [security checks and residual risks](SECURITY.md#runtime-checks) and [sampled readiness limits](docs/operations.md#what-readiness-measures). Verify isolation and policy enforcement in a disposable lab before routing traffic.

[Latest release](https://github.com/ZarinLab/waf-hop/releases/latest) · [Get started](docs/getting-started.md) · [Documentation](docs/README.md) · [Upgrade](docs/operations.md#upgrade-from-010-alpha1) · [Contribute](CONTRIBUTING.md)
