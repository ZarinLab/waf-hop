"""The order here also defines previous / next navigation."""

from typing import NamedTuple


class Guide(NamedTuple):
    section: str
    source: str
    title: str
    summary: str


PAGES = {
    "architecture": Guide("Essentials", "docs/README.md", "How ShieldWarden works",
        "Follow a request from the public TLS endpoint to a private application. See where open-appsec inspects it and where your existing controller takes over."),
    "getting-started": Guide("Essentials", "docs/getting-started.md", "Get started",
        "Install the Helm chart, choose a local model and verify your first private route before switching traffic."),
    "install": Guide("Essentials", "docs/platform.md", "Install with Helm",
        "One release installs two inspection replicas. Choose independent learning or add private sharing, persistent storage and encrypted backups."),
    "offline": Guide("Essentials", "OFFLINE.md", "Offline inspection",
        "Stage the images and model before disconnecting. Learn what remains local, what to maintain and how to test a cold start without internet access."),
    "gateway": Guide("Integration", "docs/envoy-gateway.md", "Envoy Gateway",
        "Connect an existing Gateway API data plane to the inspection service. Check listener ports, client identity and access boundaries before sending traffic."),
    "sites": Guide("Integration", "docs/site.md", "Custom sites",
        "Bring an existing integration under Helm management. Review the rendered resources, the network boundary and what happens to open connections at shutdown."),
    "examples": Guide("Integration", "site/examples.md", "Configuration examples",
        "Read, copy or download the six sample files. Each example covers a separate part of your installation."),
    "models": Guide("Learning & recovery", "docs/models.md", "Machine learning models",
        "Compare the bundled basic model with the optional advanced model from open-appsec. See how to import a verified model with Helm while keeping inspection offline."),
    "learning": Guide("Learning & recovery", "docs/learning.md", "Share and restore learning",
        "Pool observations across replicas, verify a dated backup and restore it to an isolated site. The merger and file store can run entirely on your network."),
    "tuning": Guide("Learning & recovery", "docs/tuning.md", "Learning dashboard",
        "Track progress with the local open-appsec tuning service. Protect the dashboard with an identity provider and keep its database backup separate from learned patterns."),
    "operations": Guide("Operations", "docs/operations.md", "Operate and troubleshoot",
        "Check readiness, diagnose a stalled replica and plan a rollback that keeps the inspected traffic path available."),
    "configuration": Guide("Operations", "chart/waf-hop/README.md", "Helm values",
        "Look up the exact keys, defaults and constraints for the waf-hop chart. Keep secret values outside the release configuration."),
    "security": Guide("Operations", "SECURITY.md", "Security",
        "Review image provenance, runtime restrictions and automated checks. Use the private reporting process for suspected vulnerabilities."),
    "building": Guide("Project", "BUILDING.md", "Build from source",
        "Reproduce the chart and image checks from a source checkout. Stage the required inputs before starting isolated tests."),
    "contributing": Guide("Project", "CONTRIBUTING.md", "Contribute",
        "Run the local checks, prepare a focused change and document the evidence for reviewers."),
}
