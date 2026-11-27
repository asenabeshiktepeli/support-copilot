"""Load one split of data/emails.csv. Standard library only.

`load_split` reads the file but returns only the rows of the requested split,
so code that asks for "dev" never holds test rows in memory.
"""

import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EMAILS = ROOT / "data" / "emails.csv"

INTENTS = [
    "order_status", "shipping_delay", "address_change", "cancel_order",
    "return_exchange", "refund_request", "damaged_item", "product_question",
    "discount_code", "payment_issue", "complaint_angry", "other",
]
HUMAN_INTENTS = {"refund_request", "payment_issue", "complaint_angry"}
FLAGS = ["legal_threat", "abuse", "injection", "fraud", "chargeback", "repeat_failure"]


def load_split(split, path=DEFAULT_EMAILS):
    if split not in ("dev", "test"):
        raise ValueError(f"unknown split {split!r}")
    with open(path, encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if r["split"] == split]


def email_text(row):
    return f"{row['subject']}\n{row['body']}"


def gold_flags(row):
    return [] if row["risk_flags"] == "none" else row["risk_flags"].split("|")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
