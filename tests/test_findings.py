"""Regression cases for the image and manifest comparison gate."""
import runpy
import unittest
from pathlib import Path

check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-findings.py"))["check"]


class Findings(unittest.TestCase):
    def test_comparison(self):
        high = "image@digest\tHIGH\tCVE-example\tpackage\tversion"
        critical = high.replace("HIGH", "CRITICAL")
        self.assertTrue(check([high], [high]))
        self.assertTrue(check([], [high]))
        self.assertFalse(check([high, high], [high]))
        self.assertFalse(check([high.replace("digest", "changed")], [high]))
        self.assertFalse(check([critical], [high]))
        with self.assertRaises(ValueError):
            check([critical], [critical])


if __name__ == "__main__":
    unittest.main()
