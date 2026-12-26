# Machine learning models

## What the agent learns

open-appsec uses a supervised model trained in advance to recognize patterns in requests. It also learns the traffic patterns of the applications you protect. The first model comes from open-appsec. The second develops on your own infrastructure. Your local policy determines how detections are handled.

| Choice | Where it comes from | When to use it |
| --- | --- | --- |
| Basic ML model | Included in the ShieldWarden agent image | Try the deployment and evaluate traffic in a lab. No account is needed. |
| Advanced ML model | Download separately from open-appsec if your account has access | open-appsec recommends this model for production. Test it against your traffic and policy before rollout. |

Both options support offline inspection. Changing the supervised model does not enable cloud registration or turn on [shared learning](learning.md). A backup of local learning does not include a copy of the advanced model. Preserve the approved model separately under its license.

## Obtain the advanced model

1. On a connected workstation, sign in to the [open-appsec portal](https://my.openappsec.io/).
2. In the user menu, select **Download Advanced ML Model**. If you do not see this option, check access with open-appsec. Review the [official model guide](https://docs.openappsec.io/getting-started/using-the-advanced-machine-learning-model) and the terms for your deployment.
3. Verify the source and transfer the approved file to your private staging area. Keep the archive, its contents and portal credentials out of Git, container images and Helm values.

The cluster needs no portal credentials. ShieldWarden does not download or renew the model for you.

## Supply the model with Helm

The default installation already has the basic model. Skip this section to use it.

For the advanced model, prepare a private working directory containing the verified, uncompressed `waap.data` from the archive. Use the following commands on a Linux workstation. Check the current Kubernetes context and namespace before creating the Secret.

~~~sh
kubectl config current-context
umask 077
sha256sum waap.data
gzip -n -c waap.data > waap.data.gz
kubectl -n inspection create secret generic inspection-model-v1 \
  --from-file=waap.data.gz=waap.data.gz
~~~

Use a dedicated, versioned Secret with encryption at rest and restricted read access. The agent accepts at most 32 MiB uncompressed. The compressed model must fit in a Kubernetes Secret. Only the inspection agent mounts this file.

Add these two keys to the existing `offline` section of your private `site.yaml`. Replace the placeholder with the 64 lowercase hexadecimal characters printed by `sha256sum` for the **uncompressed** file.

~~~yaml
offline:
  modelSecret: inspection-model-v1
  modelSHA256: "<sha256-of-waap.data>"
~~~

Follow the [Helm installation steps](getting-started.md#install-on-premises). The agent checks the model format and digest before becoming ready. A digest confirms that the file matches your approved copy. Verify its publisher separately.

## Verify and rotate

Test a normal request and an expected policy block against a private route. Check [both replicas and their readiness](operations.md#lab-acceptance-checklist). Review false positives before switching traffic. A learning grade alone cannot measure detection accuracy.

For a model update, repeat the download and verification, create a new Secret and change both values in a reviewed Helm upgrade. Retain the previous Secret until the [rollback window](operations.md#roll-back-safely) closes. Restore the prior Secret name and digest together if you need to revert.
