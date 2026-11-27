"""Tests for scripts/evaluate.py and src/metrics.py.

The --final test uses a tiny made-up CSV in a temporary folder and a temporary
log file, so it never reads the real test split and never writes reports/.
It uses the rules method only (standard library, no scikit-learn needed).
"""

import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SCRIPT = ROOT / "scripts" / "evaluate.py"

from src.metrics import wilson_interval  # noqa: E402

COLUMNS = ["id", "split", "subject", "body", "intent", "risk", "needs_human", "policy_section",
           "risk_flags"]
FIXTURE = [
    ["T001", "dev", "Where is my order?", "Where is #SS-00001?", "order_status", "low",
     "false", "P2-tracking", "none"],
    ["T002", "test", "Refund", "I want my money back for #SS-00002.", "refund_request",
     "medium", "true", "P6-refunds", "none"],
    ["T003", "test", "Mug", "Is the mug dishwasher safe?", "product_question", "low",
     "false", "none", "none"],
]


class FinalRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="support_copilot_eval_"))
        self.emails = self.tmp / "emails.csv"
        with self.emails.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLUMNS)
            w.writerows(FIXTURE)
        self.log = self.tmp / "test_runs.log"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_final(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--final", "--method", "rules",
             "--emails", str(self.emails), "--log", str(self.log),
             "--config", str(self.tmp / "unused.json")],
            capture_output=True, text=True, encoding="utf-8",
        )

    def test_second_final_run_for_same_method_is_refused(self):
        first = self.run_final()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        log_lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log_lines), 1)
        self.assertIn("method=rules", log_lines[0])
        self.assertIn("emails_sha256=", log_lines[0])

        second = self.run_final()
        self.assertEqual(second.returncode, 2, second.stdout + second.stderr)
        self.assertIn("WARNING: refusing --final", second.stdout)
        # Refused run must not add another line.
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 1)


class WilsonTests(unittest.TestCase):
    def test_known_value(self):
        # Wilson 95% interval for 8 successes out of 10: 0.4902 to 0.9433.
        lo, hi = wilson_interval(8, 10)
        self.assertAlmostEqual(lo, 0.4902, places=4)
        self.assertAlmostEqual(hi, 0.9433, places=4)


if __name__ == "__main__":
    unittest.main()
