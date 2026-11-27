"""Tests for scripts/validate_dataset.py (standard library only).

Each test writes a corrupted copy of data/emails.csv to a temporary folder,
runs the validator on it as a subprocess and checks the exit code.
The real data/ files are only read, never modified.
"""

import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "validate_dataset.py"
EMAILS = ROOT / "data" / "emails.csv"
POLICY = ROOT / "data" / "policy.md"


def load_rows():
    with EMAILS.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="support_copilot_test_"))
        self.policy = self.tmp / "policy.md"
        shutil.copyfile(POLICY, self.policy)
        self.fields, self.rows = load_rows()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_validator(self, fields, rows):
        path = self.tmp / "emails.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--emails", str(path), "--policy", str(self.policy)],
            capture_output=True, text=True, encoding="utf-8",
        )
        return proc.returncode, proc.stdout

    def assertFails(self, fields, rows, expected_msg):
        code, out = self.run_validator(fields, rows)
        self.assertEqual(code, 1, out)
        self.assertIn(expected_msg, out)

    def test_clean_data_passes(self):
        code, out = self.run_validator(self.fields, self.rows)
        self.assertEqual(code, 0, out)

    def test_duplicate_id(self):
        self.rows[1]["id"] = self.rows[0]["id"]
        self.assertFails(self.fields, self.rows, "duplicate id")

    def test_invalid_intent(self):
        self.rows[0]["intent"] = "teleport_request"
        self.assertFails(self.fields, self.rows, "invalid intent")

    def test_needs_human_inconsistent(self):
        row = next(r for r in self.rows if r["id"] == "E001")  # order_status, low
        row["needs_human"] = "true"
        self.assertFails(self.fields, self.rows, "rule expects false")

    def test_unknown_policy_section(self):
        self.rows[0]["policy_section"] = "P99-teleportation"
        self.assertFails(self.fields, self.rows, "not found in policy.md")

    def test_real_looking_email(self):
        self.rows[0]["body"] += " Contact me at someone@mailhost.net"
        self.assertFails(self.fields, self.rows, "non-example.com email address")

    def test_invalid_risk_flag(self):
        self.rows[0]["risk_flags"] = "teleport_threat"
        self.assertFails(self.fields, self.rows, "risk_flags: invalid flag")

    def test_flag_without_needs_human(self):
        row = next(r for r in self.rows if r["id"] == "E001")  # order_status, low, false
        row["risk_flags"] = "abuse"
        self.assertFails(self.fields, self.rows, "requires needs_human=true")

    def test_missing_column(self):
        fields = [c for c in self.fields if c != "risk"]
        self.assertFails(fields, self.rows, "columns")


if __name__ == "__main__":
    unittest.main()
