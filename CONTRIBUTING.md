# Contributing to Shieldwarden

For a new controller integration, start with a small example that shows where TLS ends, how the gateway sees the client address and how you prevent direct access to the backend. Include the versions you evaluated and identify anything you could only check locally.

## Run the checks

Use Helm, Node.js 22 or newer and Python 3.10 or newer with PyYAML on Linux or macOS. From the repository root, [uv](https://docs.astral.sh/uv/) can supply the Python dependency in an isolated environment.

```sh
uv run --with PyYAML==6.0.3 ./scripts/check.sh
```

With PyYAML installed for `python3`, use `./scripts/check.sh` directly. The script exits on failure and requires no cluster credentials. The initial dependency installation may need network access.

| Check | What it covers |
| --- | --- |
| Helm lint | Default mode with a private gateway IP, example values and explicit hybrid mode in strict mode |
| [Python tests](tests/check.py) | Rendered resources, invalid settings, gateway wiring, reference coverage and simulated readiness checks |
| [Platform tests](tests/test_platform.py) | Peer identity, default deny, retained storage, backup isolation and input validation |
| [JavaScript tests](tests/gate.mjs) | Request admission with fresh, stale, malformed and missing state |

For changes to disconnected operation, also run the [isolated cold-start test](OFFLINE.md#run-the-cold-start-test) with preloaded images.

The [inspection workflow](.github/workflows/inspection.yml) runs for same-repository pull requests targeting main, pushes to main and manual dispatches. Each run uses a disposable GitHub-hosted Linux machine with read-only repository access. It stages pinned inputs, checks the packaged chart, runs isolated cold starts and installs the release in a disposable Kubernetes cluster. The required verification job also installs the umbrella chart into a second disposable cluster with cert-manager and checks a synthetic merge and an encrypted round trip to a TLS object fixture. The default kind network does not establish NetworkPolicy enforcement. Test isolation with the target CNI. Fork pull requests require a maintainer to review and bring the changes onto a trusted branch before these jobs run.

## Prepare a pull request

- Keep one change per pull request. Explain the behavior, the risks and how to reproduce the result.
- Include a regression check for a bug fix. Update the [reference](chart/waf-hop/README.md) and examples when a value changes.
- For runtime changes, review the rendered diff, record which [lab checks](docs/operations.md) you ran and describe recovery. Separate simulated outcomes from live observations.
- Use synthetic examples. Exclude credentials, real domains, client data, private addresses, rendered Secrets and raw events.

See [security reporting](SECURITY.md) before sharing sensitive findings.

## Preview the website

With Python 3.10 or newer, run these commands from the checkout root. Choose an empty output directory.

~~~sh
preview=$(mktemp -d)
bash scripts/build-site.sh "$preview"
python3 -m http.server 8080 --bind 127.0.0.1 --directory "$preview"
~~~

Open `http://127.0.0.1:8080/`. Edit the manuals in this repository. The page order and descriptions live in `site/pages.py`, and the diagrams in `site/diagrams.py`. The build checks local links and fragments. Only the generated directory is published from protected main.
