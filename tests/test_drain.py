"""Run the packaged shell hook with a simulated monotonic clock and TCP tables."""
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "chart/waf-hop/files/companion-drain.sh"
HEADER = "sl local_address remote_address st tx_queue rx_queue tr tm->when retrnsmt uid timeout inode\n"
PENDING = "0: 00000000:20FB 00000000:0001 04 00010000:00000000 01:00000001 0 100 0 0\n"


class Drain(unittest.TestCase):
    def run_hook(self, rows, *, ipv6=False, remove=False, transition="", other_rows=""):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for table in ("tcp", "tcp6"):
                if remove and table == "tcp6":
                    continue
                data = rows if (table == "tcp6") == ipv6 else other_rows
                (root / table).write_text(HEADER + data)
            script = SCRIPT.read_text().replace("/proc/net/", "").replace(
                "/proc/uptime", "uptime").replace("/dev/termination-log", "warning")
            script += """
t=0
echo '0.0 0' > uptime
sleep() {
    t=$((t+1))
    echo "$t.0 0" > uptime
    if [ "$t" -gt 10 ]; then exit 9; fi
    %s
    return 0
}
wait_for_proxy '20FB 0050' '0200007F:0050' 4 6
""" % transition
            result = subprocess.run(["sh", "-ec", script], cwd=root, capture_output=True, timeout=5)
            warning = root / "warning"
            return (result.returncode, int((root / "uptime").read_text().split(".")[0]),
                    warning.read_text().strip() if warning.exists() else "")

    def test_fin_and_delayed_ack(self):
        self.assertEqual(self.run_hook(PENDING.replace("00010000", "00000001")), (0, 2, ""))
        self.assertEqual(self.run_hook(PENDING, transition='if [ "$t" = 3 ]; then sed 1q tcp > tmp && mv tmp tcp; fi'),
                         (0, 5, "WAF drain time limit reached"))
        for ipv6 in (False, True):
            row = PENDING.replace("00000000:", "0" * 32 + ":") if ipv6 else PENDING
            self.assertEqual(self.run_hook(row, ipv6=ipv6),
                             (0, 6, "WAF drain incomplete, orphaned TCP output unacknowledged"))

    def test_concurrent_orphans_and_one_live_client(self):
        pending = "".join(
            f"{i}: 00000000:20FB 00000000:{i+1:04X} 04 {256+i:08X}:00000000 01:00000001 0 100 0 0\n"
            for i in range(8)
        )
        active = f"0: {'0'*32}:20FB {'0'*32}:0009 01 00000000:00000001 00:00000000 0 100 0 42\n"
        warning = "WAF drain incomplete, orphaned TCP output unacknowledged"
        self.assertEqual(self.run_hook(pending), (0, 6, warning))
        self.assertEqual(self.run_hook(pending, other_rows=active)[:2], (9, 11))
        # The last client closes after the limit. Require three fresh orphan-only samples.
        close = 'if [ "$t" = 7 ]; then sed 1q tcp6 > tmp && mv tmp tcp6; fi'
        self.assertEqual(self.run_hook(pending, other_rows=active, transition=close), (0, 9, warning))

    def test_busy_cannot_expire(self):
        for row in (PENDING.replace("100 0 0", "100 0 9"), PENDING.replace("04 ", "01 "),
                    PENDING.replace("04 ", "0A "), PENDING.replace(":00000000 ", ":00000001 "),
                    PENDING.replace("00010000", "00000000"), PENDING.replace("00010000", "invalid!"),
                    "1: 00000000:20FB 00000000:0001 04\n", "truncated\n"):
            with self.subTest(row=row):
                self.assertEqual(self.run_hook(PENDING + row)[:2], (9, 11))
        self.assertEqual(self.run_hook(PENDING, remove=True)[:2], (9, 11))

    def test_late_listener_resets_pending(self):
        change = """if [ "$t" = 5 ]; then
    cp tcp snapshot
    sed -n '2s/ 04 / 0A /p' snapshot >> tcp
elif [ "$t" = 6 ]; then mv snapshot tcp; fi"""
        self.assertEqual(self.run_hook(PENDING, transition=change)[:2], (0, 8))


if __name__ == "__main__":
    unittest.main()
