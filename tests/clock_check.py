"""Test-only clock instrumentation and independent evidence from the running services."""
import datetime
from pathlib import Path
import struct
import subprocess
import time

DAYS = (44, 45, 46, 365, 3650)

# Run inside the disposable agent. Never print event bodies or customer data.
EVIDENCE = """
import json
from pathlib import Path
import sys

def identity(prefix):
    match, = [p.parent for p in Path('/proc').glob('[0-9]*/comm')
              if p.read_text().strip().startswith(prefix)]
    if 'clock.so' not in (match / 'maps').read_text():
        raise RuntimeError('clock fixture missing')
    return match.name

for name in ('handler', 'registrar'):
    raw = Path('/tmp/' + name + '.clock').read_bytes()
    if len(raw) < 8 or int.from_bytes(raw[-8:], 'little') != int(sys.argv[1]) * 86400:
        raise RuntimeError(name + ' did not observe the requested monotonic time')

for path in Path('/var/log/nano_agent').glob('cp-nano-http-transaction-handler.log*'):
    for line in reversed(path.read_text().splitlines()):
        if 'Prevent' in line:
            record = json.loads(line)
            if (record.get('eventTime', '').startswith(sys.argv[2]) and
                    record.get('eventData', {}).get('securityAction') == 'Prevent'):
                print(identity('cp-nano-http'), identity('cp-nano-att'))
                sys.exit(0)
raise RuntimeError('missing Prevent event for simulated date')
"""


def prepare(root, data, library):
    if library is None:
        library = root / "clock.so"
        subprocess.run(["cc", "-Wall", "-Werror", "-fPIC", "-O2", "-fno-stack-protector",
                        "-shared", "-nostdlib", Path(__file__).with_name("clock.c"),
                        "-o", library], check=True)
    if library.read_bytes()[:4] != b"\x7fELF":
        raise RuntimeError("expected a Linux amd64 shared object")
    (root / "test-days").write_bytes(struct.pack("<I", 0))
    # Preserve the test clock only in the disposable copy. The shipped bootstrap
    # clears the entire environment before starting the local services.
    clear = "    os.environ.clear()"
    if data["offline.py"].count(clear) != 1:
        raise RuntimeError("agent startup changed, review the test fixture")
    data["offline.py"] = data["offline.py"].replace(clear, clear + '\n    os.environ["LD_PRELOAD"] = "/clock.so"')
    return ["-e", "LD_PRELOAD=/clock.so", "-v", f"{library.resolve()}:/clock.so:ro",
            "-v", f"{root}/test-days:/test-days:ro"]


def exercise(root, prefix, docker, qualify):
    initial = None
    for days in (0, *DAYS):
        if days:
            with (root / "test-days").open("r+b") as clock:
                clock.write(struct.pack("<I", days))
            time.sleep(2)
            qualify()
        expected = datetime.datetime.fromtimestamp(time.time() + days * 86400, datetime.timezone.utc)
        for name in ("agent", "nginx"):
            if docker("exec", prefix + "-" + name, "date", "-u", "+%F") != str(expected.date()):
                raise RuntimeError("wall clock did not advance")
        services = docker("exec", prefix + "-agent", "python3", "-c", EVIDENCE, str(days), str(expected.date()))
        if initial is not None and services != initial:
            raise RuntimeError("a service restarted during the clock test")
        initial = services
        print(f"Day {days} passed with unchanged services, fresh Prevent event and verified clocks", flush=True)
