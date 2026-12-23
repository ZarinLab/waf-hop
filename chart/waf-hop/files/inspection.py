"""Bound offline request inspection and verify the effective attachment configuration."""
import json
from pathlib import Path

# The cumulative timer counts time spent in inspection hooks, not upload duration.
# The runtime spelling of "proccessing" is part of the attachment interface.
BUDGETS = (
    # The attachment polls three times before the outer thread deadline.
    # This setting controls the poll interval only, never the failure verdict.
    ("Fail Open timeout msec", "fail_open_timeout", 350),
    ("NGINX request header thread timeout msec", "req_header_thread_timeout_msec", 750),
    ("NGINX request body thread timeout msec", "req_body_thread_timeout_msec", 1000),
    ("NGINX request processing timeout msec", "req_proccessing_timeout_msec", 30000),
)
ATTACHMENT = Path("/dev/shm/cp_nano_http_attachment_conf")


def configure(directory):
    path = directory / "cp-nano-http-transaction-handler-conf.json"
    config = json.loads(path.read_bytes())
    manager = config["HTTP manager"]
    manager["Fail Open Mode state"] = [{"value": False}]
    for setting, _, value in BUDGETS:
        manager[setting] = [{"value": value}]
    path.write_text(json.dumps(config))


def matches(config):
    expected = {field: value for _, field, value in BUDGETS}
    expected.update(is_fail_open_mode_enabled=0, is_fail_open_mode_hold_enabled=0,
                    nginx_inspection_mode=0, is_async_mode_enabled=0, min_retries_for_verdict=3)
    return all(type(config.get(key)) is int and config[key] == value
               for key, value in expected.items())


def verified():
    return matches(json.loads(ATTACHMENT.read_bytes()))
