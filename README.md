# WAF Hop

Run the **open-appsec** web application firewall on your own Kubernetes cluster, in front of an **Ingress controller** or **Gateway API** implementation. NGINX terminates HTTPS and forwards inspected traffic to your private HTTP Service.

## Install on premises

The basic model and a local prevention policy are included. To use your own advanced model, add `--model /secure/open-appsec-advanced-model.tgz`. Both paths run offline.

Download the [release](https://github.com/ZarinLab/waf-hop/releases/latest) installer and chart together. [Verify the files and prerequisites](docs/getting-started.md#install-on-premises), then preview a release with your own values.

```sh
python3 install.py --context lab --namespace inspection \
  --host app.example.org --tls-secret app-tls --gateway ingress/private-http
```

Add `--apply` to deploy two replicas. Preload the pinned images or add `--pull-images` to allow the nodes to fetch them. The installer discovers the gateway IP, selector and target port. Test the private endpoint before switching traffic.

[Installation](docs/getting-started.md) · [Offline operation](OFFLINE.md) · [Shared learning and backup](docs/learning.md) · [Security](SECURITY.md) · [Chart reference](chart/waf-hop/README.md) · [Contributing](CONTRIBUTING.md)
