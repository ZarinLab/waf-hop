"""The runtime gate must reject partial coverage as well as findings."""
from pathlib import Path
import runpy
import unittest

check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-findings.py"))["check"]


class Findings(unittest.TestCase):
    def setUp(self):
        self.config = {"Results": [
            {"Target": mode + ".yaml", "Type": "kubernetes", "MisconfSummary": {"Successes": 1, "Failures": 0}}
            for mode in ("offline", "hybrid", "install")
        ]}
        self.agent = {"Results": [{"Type": "alpine"}, {"Type": "gobinary", "Target": "etc/cp/bin/yq"}]}
        self.nginx = {"Results": [{"Type": "alpine"}]}

    def test_severities(self):
        self.assertTrue(check(self.config, self.agent, self.nginx))
        for report, key in ((self.config, "Misconfigurations"), (self.agent, "Vulnerabilities"),
                            (self.nginx, "Vulnerabilities")):
            for result in report["Results"]:
                for severity in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
                    result[key] = [{"Severity": severity}]
                    allowed = severity == "LOW" and report is not self.config
                    self.assertEqual(check(self.config, self.agent, self.nginx), allowed)
                del result[key]

    def test_unlisted_failure(self):
        self.config["Results"][0]["MisconfSummary"]["Failures"] = 1
        self.assertFalse(check(self.config, self.agent, self.nginx))

    def test_missing_results(self):
        for report in (self.config, self.agent, self.nginx):
            for result in report["Results"][:]:
                report["Results"].remove(result)
                with self.assertRaises(ValueError):
                    check(self.config, self.agent, self.nginx)
                report["Results"].append(result)
        self.config["Results"][0]["MisconfSummary"] = {}
        with self.assertRaises(ValueError):
            check(self.config, self.agent, self.nginx)


if __name__ == "__main__":
    unittest.main()
