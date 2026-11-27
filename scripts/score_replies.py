"""Score human ratings of reply drafts (rubric: docs/reply_rubric.md).

Input : a ratings CSV with the columns of data/reply_ratings_template.csv
        (default data/reply_ratings.csv). If the file does not exist, the
        script prints a message and exits with code 0.
Output: reports/reply_eval/summary.md

Rules
-----
- Scores are integers 0-2 on 5 criteria; total 0-10.
- Fail if any critical error label is present, whatever the total.
  Pass = no critical label and total >= 8.
- Per-method numbers use one rating per reply: the first row for each
  reply_id in file order (the primary rating). Extra rows of the same reply by
  other raters are used only for agreement.
- Agreement, for every pair of raters with shared replies: quadratic-weighted
  Cohen's kappa and percent exact agreement per criterion, and percent
  agreement on pass/fail.
- Groups with n < 10 are marked "small n".
- Only DEV emails may be rated (checked against the dev split of
  data/emails.csv; test rows are never loaded).
- No randomness. --selftest checks the logic on in-memory synthetic ratings
  and writes no files.

Usage:
    python scripts/score_replies.py [--ratings data/reply_ratings.csv] [--out reports/reply_eval]
    python scripts/score_replies.py --selftest
"""

import argparse
import csv
import io
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data import load_split  # noqa: E402
from src.metrics import wilson_interval  # noqa: E402

DEFAULT_RATINGS = ROOT / "data" / "reply_ratings.csv"
DEFAULT_OUT = ROOT / "reports" / "reply_eval"

CRITERIA = ["policy_accuracy", "facts_grounded", "intent_resolved", "escalation", "tone"]
COLUMNS = ["reply_id", "email_id", "method", "rater"] + CRITERIA + ["errors", "notes"]
REQUIRED = ["reply_id", "email_id", "method", "rater"] + CRITERIA + ["errors"]
ERROR_LABELS = ["hallucinated_fact", "missed_escalation", "unsafe_promise",
                "wrong_policy", "tone_issue", "off_topic", "incomplete"]
CRITICAL = {"hallucinated_fact", "missed_escalation", "unsafe_promise"}
PASS_TOTAL = 8
SCORES = [0, 1, 2]
SMALL_N = 10

# label -> (criterion, highest score consistent with the label)
LABEL_EXPECTS = {
    "hallucinated_fact": ("facts_grounded", 0),
    "missed_escalation": ("escalation", 0),
    "unsafe_promise": ("escalation", 0),
    "wrong_policy": ("policy_accuracy", 0),
    "tone_issue": ("tone", 0),
    "off_topic": ("intent_resolved", 0),
    "incomplete": ("intent_resolved", 1),
}


# ------------------------------------------------------------------ parsing and validation
def parse_errors(text):
    text = (text or "").strip()
    if text in ("", "none"):
        return []
    return [part.strip() for part in text.split("|")]


def parse(fileobj, dev_ids):
    """Return (ratings, problems, warnings). ratings is empty when problems exist."""
    reader = csv.DictReader(fileobj)
    header = reader.fieldnames or []
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        return [], [f"missing required column(s): {', '.join(missing)}"], []

    ratings, problems, warnings = [], [], []
    seen_pair, reply_info = set(), {}
    for line_no, row in enumerate(reader, start=2):
        where = f"line {line_no}"
        ids = {k: (row.get(k) or "").strip() for k in ("reply_id", "email_id", "method", "rater")}
        for k, v in ids.items():
            if not v:
                problems.append(f"{where}: empty {k}")
        scores = {}
        for c in CRITERIA:
            raw = (row.get(c) or "").strip()
            if raw not in ("0", "1", "2"):
                problems.append(f"{where}: {c} must be 0, 1 or 2, got {raw!r}")
            else:
                scores[c] = int(raw)
        errors = parse_errors(row.get("errors"))
        unknown = [e for e in errors if e not in ERROR_LABELS]
        if unknown:
            problems.append(f"{where}: unknown error label(s) {unknown}; "
                            f"allowed: {', '.join(ERROR_LABELS)}")
        if len(set(errors)) != len(errors):
            problems.append(f"{where}: repeated error label")
        if dev_ids is not None and ids["email_id"] and ids["email_id"] not in dev_ids:
            problems.append(f"{where}: email_id {ids['email_id']!r} is not a DEV email; "
                            "only DEV replies may be rated here")
        pair = (ids["reply_id"], ids["rater"])
        if pair in seen_pair:
            problems.append(f"{where}: reply {ids['reply_id']!r} rated twice by {ids['rater']!r}")
        seen_pair.add(pair)
        info = (ids["email_id"], ids["method"])
        if ids["reply_id"] in reply_info and reply_info[ids["reply_id"]] != info:
            problems.append(f"{where}: reply {ids['reply_id']!r} has a different email_id or "
                            "method than an earlier row")
        reply_info.setdefault(ids["reply_id"], info)
        if len(scores) == len(CRITERIA) and not unknown:
            for label in errors:
                crit, ceiling = LABEL_EXPECTS[label]
                if scores[crit] > ceiling:
                    warnings.append(f"{where}: label {label} but {crit}={scores[crit]} "
                                    f"(rubric expects <= {ceiling})")
            ratings.append(dict(ids, scores=scores, errors=errors,
                                notes=(row.get("notes") or "").strip()))
    if problems:
        return [], problems, warnings
    return ratings, problems, warnings


# ------------------------------------------------------------------ metrics
def total(r):
    return sum(r["scores"].values())


def critical(r):
    return bool(CRITICAL & set(r["errors"]))


def passed(r):
    return not critical(r) and total(r) >= PASS_TOTAL


def prop(k, n):
    ci = wilson_interval(k, n)
    return {"k": k, "n": n, "p": k / n if n else None,
            "lo": ci[0] if ci else None, "hi": ci[1] if ci else None}


def weighted_kappa(a, b, categories=SCORES):
    """Quadratic-weighted Cohen's kappa. None when undefined (no expected disagreement)."""
    assert len(a) == len(b) and a, "need paired, non-empty ratings"
    k, n = len(categories), len(a)
    idx = {c: i for i, c in enumerate(categories)}
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[idx[x]][idx[y]] += 1 / n
    pa = [sum(row) for row in obs]
    pb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    w = [[(i - j) ** 2 / (k - 1) ** 2 for j in range(k)] for i in range(k)]
    o = sum(w[i][j] * obs[i][j] for i in range(k) for j in range(k))
    e = sum(w[i][j] * pa[i] * pb[j] for i in range(k) for j in range(k))
    return None if e == 0 else 1 - o / e


def primary_ratings(ratings):
    first = {}
    for r in ratings:
        first.setdefault(r["reply_id"], r)
    return list(first.values())


def method_stats(ratings):
    by_method = defaultdict(list)
    for r in primary_ratings(ratings):
        by_method[r["method"]].append(r)
    out = {}
    for m in sorted(by_method):
        rs = by_method[m]
        n = len(rs)
        out[m] = {
            "n": n,
            "means": {c: sum(r["scores"][c] for r in rs) / n for c in CRITERIA},
            "mean_total": sum(total(r) for r in rs) / n,
            "pass": prop(sum(passed(r) for r in rs), n),
            "critical": prop(sum(critical(r) for r in rs), n),
            "errors": Counter(e for r in rs for e in r["errors"]),
        }
    return out


def agreement(ratings):
    by_rater = defaultdict(dict)
    for r in ratings:
        by_rater[r["rater"]][r["reply_id"]] = r
    out = []
    for r1, r2 in combinations(sorted(by_rater), 2):
        shared = sorted(set(by_rater[r1]) & set(by_rater[r2]))
        if not shared:
            continue
        pairs = [(by_rater[r1][i], by_rater[r2][i]) for i in shared]
        crit = {}
        for c in CRITERIA:
            a = [x["scores"][c] for x, _ in pairs]
            b = [y["scores"][c] for _, y in pairs]
            crit[c] = {"kappa": weighted_kappa(a, b),
                       "exact": sum(x == y for x, y in zip(a, b)) / len(a)}
        out.append({"raters": (r1, r2), "n": len(shared), "criteria": crit,
                    "pass_agree": sum(passed(x) == passed(y) for x, y in pairs) / len(pairs)})
    return out


# ------------------------------------------------------------------ report
def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def prop_text(s):
    return f"{pct(s['p'])} ({s['k']}/{s['n']}; 95% CI {pct(s['lo'])}-{pct(s['hi'])})"


def small(n):
    return "**small n**" if n < SMALL_N else ""


def render(ratings, warnings, source):
    stats = method_stats(ratings)
    agree = agreement(ratings)
    n_replies = len({r["reply_id"] for r in ratings})
    L = []
    a = L.append
    a("# Reply draft evaluation")
    a("")
    a("Sample project, fictional emails. Human ratings scored with `docs/reply_rubric.md`.")
    a("")
    a("## Data")
    a("")
    a(f"- Source: `{source}`: {len(ratings)} rating rows, {n_replies} replies, "
      f"{len({r['rater'] for r in ratings})} rater(s), {len(stats)} method(s). DEV emails only.")
    a("- Per-method numbers use the primary rating of each reply (first row in the file).")
    a(f"- Pass = no critical error and total >= {PASS_TOTAL}/10. Critical errors: "
      f"{', '.join(sorted(CRITICAL))}. Intervals are Wilson 95%.")
    a(f"- Groups with n < {SMALL_N} are marked **small n**.")
    a("")
    a("## By method")
    a("")
    a("| Method | n | " + " | ".join(CRITERIA) + " | Mean total | Pass rate | Critical error rate | Note |")
    a("|---|---|" + "---|" * len(CRITERIA) + "---|---|---|---|")
    for m, s in stats.items():
        a(f"| {m} | {s['n']} | " + " | ".join(f"{s['means'][c]:.2f}" for c in CRITERIA)
          + f" | {s['mean_total']:.2f} | {prop_text(s['pass'])} | {prop_text(s['critical'])} | "
          f"{small(s['n'])} |")
    a("")
    a("Criterion columns are mean scores (0-2).")
    a("")
    a("## Error labels (count of replies)")
    a("")
    a("| Label | Critical | " + " | ".join(stats) + " |")
    a("|---|---|" + "---|" * len(stats))
    for label in ERROR_LABELS:
        a(f"| {label} | {'yes' if label in CRITICAL else 'no'} | "
          + " | ".join(str(s["errors"][label]) for s in stats.values()) + " |")
    a("")
    a("## Rater agreement")
    a("")
    if not agree:
        a("No reply was rated by more than one rater, so agreement is not measured.")
    for g in agree:
        r1, r2 = g["raters"]
        a(f"### {r1} vs {r2} (n={g['n']} shared replies) {small(g['n'])}")
        a("")
        a("| Criterion | Weighted kappa (quadratic) | Exact agreement |")
        a("|---|---|---|")
        for c in CRITERIA:
            kap = g["criteria"][c]["kappa"]
            a(f"| {c} | {'n/a (undefined)' if kap is None else f'{kap:.2f}'} | "
              f"{pct(g['criteria'][c]['exact'])} |")
        a("")
        a(f"Pass/fail agreement: {pct(g['pass_agree'])}. Kappa is unstable with few shared "
          "replies and undefined when both raters give one score to everything.")
        a("")
    if warnings:
        a("## Rubric consistency warnings")
        a("")
        a("A label disagrees with the score the rubric expects. Check these rows.")
        a("")
        for w in warnings:
            a(f"- {w}")
        a("")
    return "\n".join(L)


# ------------------------------------------------------------------ selftest
def selftest():
    """Check the logic on synthetic in-memory ratings. Writes no files."""
    head = ",".join(COLUMNS) + "\n"

    def run(body, dev_ids=frozenset({"E001", "E002", "E003"})):
        return parse(io.StringIO(head + body), dev_ids)

    checks = []

    def check(name, cond):
        checks.append((name, bool(cond)))

    good = ("R1,E001,mA,x,2,2,2,2,2,,\n"                     # 10, pass
            "R2,E002,mA,x,2,2,2,0,2,missed_escalation,\n"    # 8 but critical -> fail
            "R3,E003,mB,x,2,2,1,2,1,incomplete,\n"           # 8, pass
            "R4,E001,mB,x,1,2,1,2,1,none,\n"                 # 7, fail
            "R1,E001,mA,y,2,2,2,2,1,,\n"                     # second rater
            "R3,E003,mB,y,1,2,1,2,1,incomplete,\n")
    ratings, problems, warnings = run(good)
    check("valid file parses", not problems and len(ratings) == 6 and not warnings)
    by_id = {r["reply_id"]: r for r in primary_ratings(ratings)}
    check("10/10 without critical error passes", passed(by_id["R1"]))
    check("critical error fails even at 8/10", total(by_id["R2"]) == 8 and not passed(by_id["R2"]))
    check("8/10 without critical error passes", passed(by_id["R3"]))
    check("7/10 fails", not passed(by_id["R4"]))
    stats = method_stats(ratings)
    check("primary ratings only", stats["mA"]["n"] == 2 and stats["mB"]["n"] == 2)
    check("pass rate counts", stats["mA"]["pass"]["k"] == 1 and stats["mB"]["pass"]["k"] == 1)
    check("critical rate counts", stats["mA"]["critical"]["k"] == 1)
    check("error counts", stats["mB"]["errors"]["incomplete"] == 1)
    check("Wilson interval present", stats["mA"]["pass"]["lo"] is not None)

    check("score out of range rejected", run("R1,E001,mA,x,3,2,2,2,2,,\n")[1])
    check("non-integer score rejected", run("R1,E001,mA,x,1.5,2,2,2,2,,\n")[1])
    check("unknown label rejected", run("R1,E001,mA,x,2,2,2,2,2,made_up,\n")[1])
    check("comma-separated labels rejected",
          run('R1,E001,mA,x,2,2,1,2,0,"tone_issue,incomplete",\n')[1])
    check("missing column rejected",
          parse(io.StringIO("reply_id,email_id,method,rater\nR1,E001,mA,x\n"), None)[1])
    check("non-DEV email rejected", run("R1,E999,mA,x,2,2,2,2,2,,\n")[1])
    check("duplicate (reply, rater) rejected",
          run("R1,E001,mA,x,2,2,2,2,2,,\nR1,E001,mA,x,2,2,2,2,2,,\n")[1])
    check("same reply with another method rejected",
          run("R1,E001,mA,x,2,2,2,2,2,,\nR1,E001,mB,y,2,2,2,2,2,,\n")[1])
    check("label/score mismatch warns", run("R1,E001,mA,x,2,2,2,2,2,hallucinated_fact,\n")[2])

    check("kappa = 1 for identical ratings", weighted_kappa([0, 1, 2, 2], [0, 1, 2, 2]) == 1)
    kap = weighted_kappa([0, 1, 2, 2], [0, 2, 2, 1])
    check("kappa matches hand value 7/11", kap is not None and abs(kap - 7 / 11) < 1e-12)
    check("kappa undefined for constant ratings", weighted_kappa([2, 2], [2, 2]) is None)
    agree = agreement(ratings)
    check("agreement uses shared replies",
          len(agree) == 1 and agree[0]["n"] == 2 and agree[0]["criteria"]["tone"]["exact"] == 0.5)
    text = render(ratings, warnings, "selftest (in memory)")
    check("report renders with small n mark", "**small n**" in text and "x vs y" in text)

    print("score_replies selftest (synthetic in-memory ratings, no files written)")
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    failed = sum(not ok for _, ok in checks)
    print(f"{len(checks) - failed}/{len(checks)} checks passed")
    return 1 if failed else 0


# ------------------------------------------------------------------ main
def main(argv=None):
    p = argparse.ArgumentParser(description="Score human ratings of reply drafts")
    p.add_argument("--ratings", default=str(DEFAULT_RATINGS))
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--selftest", action="store_true", help="check logic on synthetic data")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.selftest:
        return selftest()

    path = Path(args.ratings)
    if not path.exists():
        print(f"No ratings file found at {path}.")
        print("Nothing to score yet: reply drafts (Phase 2) have not been rated.")
        print("Copy data/reply_ratings_template.csv to data/reply_ratings.csv, fill it in "
              "following docs/reply_rubric.md, and run this script again.")
        return 0

    dev_ids = {r["id"] for r in load_split("dev")}
    with open(path, encoding="utf-8", newline="") as f:
        ratings, problems, warnings = parse(f, dev_ids)
    if problems:
        print(f"Ratings file {path} has {len(problems)} problem(s); no report written:")
        for msg in problems:
            print(f"  - {msg}")
        return 1
    if not ratings:
        print(f"{path} has a header but no rating rows yet. Nothing to score.")
        return 0

    try:
        source = path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        source = path.name
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.md").write_text(render(ratings, warnings, source), encoding="utf-8")
    for w in warnings:
        print(f"warning: {w}")
    print(f"Scored {len(ratings)} rating rows. Wrote {out / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
