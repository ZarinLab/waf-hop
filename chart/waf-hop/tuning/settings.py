"""Enable local collection without enabling outbound metric streams."""
import json
import os


def enable(conf):
    settings = conf / "settings.json"
    profile = json.loads(settings.read_bytes())
    if profile["agentSettings"]:
        raise ValueError("expected a clean offline profile")
    profile["agentSettings"] = [{"key": "enable_all_metrics", "id": "local", "value": "true"}]
    settings.write_text(json.dumps(profile))
    for path in conf.glob("cp-nano-*-conf.json"):
        config = json.loads(path.read_bytes())
        if "Debug" in config:
            continue
        metrics = config["metric"]
        if any(metrics[key] != [{"value": False}] for key in ("fogMetricSendEnable", "aiopsMetricSendEnable")):
            raise ValueError("remote reporting must be disabled")
        metrics.update(genericMetricInitEnable=[{"value": True}], debugMetricSendEnable=[{"value": False}])
        path.write_text(json.dumps(config))
    os.environ["PROMETHEUS"] = "true"
