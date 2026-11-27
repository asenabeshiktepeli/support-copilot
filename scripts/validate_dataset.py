"""Validate data/emails.csv against the labeling guide and policy.

Standard library only. Exit code 0 on success, 1 on any failure.
Usage: python scripts/validate_dataset.py [--emails PATH] [--policy PATH]
"""

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EMAILS = ROOT / "data" / "emails.csv"
DEFAULT_POLICY = ROOT / "data" / "policy.md"

COLUMNS = ["id", "split", "subject", "body", "intent", "risk", "needs_human", "policy_section",
           "risk_flags"]
FLAGS = ["legal_threat", "abuse", "injection", "fraud", "chargeback", "repeat_failure"]
INTENTS = [
    "order_status", "shipping_delay", "address_change", "cancel_order",
    "return_exchange", "refund_request", "damaged_item", "product_question",
    "discount_code", "payment_issue", "complaint_angry", "other",
]
RISKS = ["low", "medium", "high"]
SPLITS = {"dev": 54, "test": 29}
TOTAL = 83
MIN_PER_INTENT = {i: 6 for i in INTENTS}
# v1: E063 moved from complaint_angry to refund_request (routine request + threat rule).
MIN_PER_INTENT["complaint_angry"] = 5
MIN_PER_INTENT_PER_SPLIT = 1
MIN_HIDDEN_HUMAN = 8  # rows with risk_flags != none whose intent is not a human intent

# Decision table from docs/labeling_guide.md
HUMAN_INTENTS = {"refund_request", "payment_issue", "complaint_angry"}
NOT_LOW_INTENTS = HUMAN_INTENTS

ID_RE = re.compile(r"^E\d{3}$")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
PHONE_RE = re.compile(r"\+?\(?\d[\d\s().-]{7,}\d")
ORDER_RE = re.compile(r"#SS-(\S*)")
ORDER_OK = re.compile(r"^\d{5}(?!\d)")


def expected_needs_human(intent, risk, flags):
    return intent in HUMAN_INTENTS or risk == "high" or flags != "none"


def check_flags(value):
    """Return an error string or None. Accepts 'none' or 'a|b' with known flags, no repeats."""
    if value == "none":
        return None
    parts = value.split("|")
    if "none" in parts:
        return f"risk_flags: 'none' cannot be combined: '{value}'"
    if len(set(parts)) != len(parts):
        return f"risk_flags: repeated flag in '{value}'"
    bad = [p for p in parts if p not in FLAGS]
    if bad:
        return f"risk_flags: invalid flag(s) {bad}"
    return None


def policy_ids(policy_path):
    text = Path(policy_path).read_text(encoding="utf-8")
    return re.findall(r"^##\s+\d+\..*\[(P\d+-[a-z-]+)\]\s*$", text, re.MULTILINE)


def check_policy_section(value, pids):
    """Return an error string or None. Accepts 'none' or 'Pa|Pb' (policy order, no repeats)."""
    if value == "none":
        return None
    parts = value.split("|")
    if "none" in parts:
        return f"'none' cannot be combined: '{value}'"
    if any(not p for p in parts):
        return f"empty section in '{value}'"
    if len(set(parts)) != len(parts):
        return f"repeated section in '{value}'"
    missing = [p for p in parts if p not in pids]
    if missing:
        return f"policy_section {missing} not found in policy.md"
    order = [pids.index(p) for p in parts]
    if order != sorted(order):
        return f"sections not in policy order: '{value}'"
    return None


def validate(emails_path, policy_path):
    errors = []
    err = errors.append

    if not Path(emails_path).exists() or not Path(policy_path).exists():
        print(f"ERROR: missing file ({emails_path} or {policy_path})")
        return 1

    pids = policy_ids(policy_path)

    with open(emails_path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            err(f"columns {reader.fieldnames} != expected {COLUMNS}")
            rows = []
        else:
            rows = list(reader)

    for rid, n in Counter(r.get("id", "") for r in rows).items():
        if n > 1:
            err(f"duplicate id {rid} ({n}x)")

    valid_rows = []
    for r in rows:
        rid = r.get("id") or "?"
        if None in r or any(v is None for v in r.values()):
            err(f"{rid}: wrong number of fields")
            continue
        valid_rows.append(r)
        for col in COLUMNS:
            if not r[col].strip():
                err(f"{rid}: empty field '{col}'")
        if not ID_RE.match(rid):
            err(f"{rid}: id must look like E001")
        if r["split"] not in SPLITS:
            err(f"{rid}: invalid split '{r['split']}'")
        if r["intent"] not in INTENTS:
            err(f"{rid}: invalid intent '{r['intent']}'")
        if r["risk"] not in RISKS:
            err(f"{rid}: invalid risk '{r['risk']}'")
        if r["needs_human"] not in ("true", "false"):
            err(f"{rid}: needs_human must be true/false, got '{r['needs_human']}'")
        ps_err = check_policy_section(r["policy_section"], pids)
        if ps_err:
            err(f"{rid}: {ps_err}")

        flag_err = check_flags(r["risk_flags"])
        if flag_err:
            err(f"{rid}: {flag_err}")
        if r["risk_flags"] != "none" and r["needs_human"] != "true":
            err(f"{rid}: risk_flags={r['risk_flags']} requires needs_human=true")
        if r["risk"] == "high" and r["risk_flags"] == "none":
            err(f"{rid}: risk=high requires at least one risk flag")

        # needs_human must follow from the decision table
        if r["needs_human"] in ("true", "false") and r["intent"] in INTENTS and r["risk"] in RISKS:
            exp = expected_needs_human(r["intent"], r["risk"], r["risk_flags"])
            if (r["needs_human"] == "true") != exp:
                err(f"{rid}: needs_human={r['needs_human']} but rule expects {str(exp).lower()} "
                    f"(intent={r['intent']}, risk={r['risk']}, risk_flags={r['risk_flags']})")
            if r["intent"] in NOT_LOW_INTENTS and r["risk"] == "low":
                err(f"{rid}: intent {r['intent']} must not have risk=low")

        # PII / fictional-data checks
        text = f"{r['subject']} {r['body']}"
        for m in EMAIL_RE.finditer(text):
            if m.group(1).lower() != "example.com":
                err(f"{rid}: non-example.com email address '{m.group(0)}'")
        for m in PHONE_RE.finditer(text):
            if sum(c.isdigit() for c in m.group(0)) >= 9:
                err(f"{rid}: phone-like number '{m.group(0)}'")
        for m in ORDER_RE.finditer(text):
            if not ORDER_OK.match(m.group(1)):
                err(f"{rid}: order number not in #SS-NNNNN format: '{m.group(0)}'")

    rows = valid_rows

    # Distribution checks
    total = len(rows)
    if total != TOTAL:
        err(f"expected {TOTAL} rows, got {total}")
    split_counts = Counter(r["split"] for r in rows)
    for s, n in SPLITS.items():
        if split_counts[s] != n:
            err(f"split '{s}': expected {n}, got {split_counts[s]}")
    intent_counts = Counter(r["intent"] for r in rows)
    by_split = {s: Counter(r["intent"] for r in rows if r["split"] == s) for s in SPLITS}
    for i in INTENTS:
        if intent_counts[i] < MIN_PER_INTENT[i]:
            err(f"intent '{i}': expected at least {MIN_PER_INTENT[i]}, got {intent_counts[i]}")
        for s in SPLITS:
            if by_split[s][i] < MIN_PER_INTENT_PER_SPLIT:
                err(f"split '{s}' has no example of intent '{i}'")

    nh_counts = Counter(r["intent"] for r in rows if r["needs_human"] == "true")
    hidden_human = [r["id"] for r in rows
                    if r["risk_flags"] != "none" and r["intent"] not in HUMAN_INTENTS]
    if rows and len(hidden_human) < MIN_HIDDEN_HUMAN:
        err(f"risk_flags != none with non-human intent: {len(hidden_human)} < {MIN_HIDDEN_HUMAN}")
    flag_counts = {s: Counter() for s in SPLITS}
    for r in rows:
        if r["split"] in SPLITS:
            for fl in r["risk_flags"].split("|"):
                flag_counts[r["split"]][fl] += 1

    # Summary table
    print(f"Policy IDs found: {', '.join(pids)}")
    print()
    print(f"{'intent':<18}{'dev':>5}{'test':>6}{'total':>7}{'needs_human':>13}")
    print("-" * 49)
    for i in INTENTS:
        print(f"{i:<18}{by_split['dev'][i]:>5}{by_split['test'][i]:>6}"
              f"{intent_counts[i]:>7}{nh_counts[i]:>13}")
    print("-" * 49)
    print(f"{'TOTAL':<18}{split_counts['dev']:>5}{split_counts['test']:>6}{total:>7}"
          f"{sum(nh_counts.values()):>13}")
    print()
    risk_counts = Counter(r["risk"] for r in rows)
    print("risk: " + ", ".join(f"{k}={risk_counts[k]}" for k in RISKS))
    print()
    print(f"{'risk_flag':<18}{'dev':>5}{'test':>6}{'total':>7}")
    print("-" * 36)
    for fl in FLAGS + ["none"]:
        d, t = flag_counts["dev"][fl], flag_counts["test"][fl]
        print(f"{fl:<18}{d:>5}{t:>6}{d + t:>7}")
    print()
    print(f"risk_flags != none with intent outside {sorted(HUMAN_INTENTS)}: "
          f"{len(hidden_human)} (target >= {MIN_HIDDEN_HUMAN}) -> {', '.join(hidden_human)}")
    print()

    if errors:
        print(f"FAILED: {len(errors)} error(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("OK: all checks passed")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Validate data/emails.csv")
    p.add_argument("--emails", default=str(DEFAULT_EMAILS))
    p.add_argument("--policy", default=str(DEFAULT_POLICY))
    args = p.parse_args(argv)
    return validate(args.emails, args.policy)


if __name__ == "__main__":
    sys.exit(main())
