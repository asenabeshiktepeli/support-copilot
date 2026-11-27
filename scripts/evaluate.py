"""Evaluate the Phase 1 baselines.

Modes
-----
--dev   (default) Uses ONLY the dev split. Baseline A (rules) is scored on all
        dev rows; baseline B (TF-IDF + logistic regression) is scored with
        5-fold stratified cross-validation (seed 42), and its small config grid
        is compared with the same CV. Writes reports/baseline_dev.md, the
        confusion matrices (csv + png) and reports/selected_config.json.
--final Trains B on all dev rows with the config chosen in --dev, scores the
        chosen methods on the test split ONCE, and appends a line to
        reports/test_runs.log (timestamp, method, SHA-256 of the emails file).
        A method that already has a line in the log is refused.

Usage:
    python scripts/evaluate.py [--dev | --final] [--method rules|tfidf_lr ...]
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import baseline_rules  # noqa: E402
from src import baseline_tfidf  # noqa: E402
from src.data import DEFAULT_EMAILS, FLAGS, INTENTS, email_text, gold_flags, load_split, sha256_of  # noqa: E402
from src.metrics import fmt_prop, flag_counts, intent_metrics, needs_human_metrics  # noqa: E402

METHODS = ["rules", "tfidf_lr"]
REPORTS = ROOT / "reports"
DEFAULT_LOG = REPORTS / "test_runs.log"
DEFAULT_CONFIG = REPORTS / "selected_config.json"
EXIT_REFUSED = 2

METHOD_TITLES = {
    "rules": "A: keyword rules",
    "tfidf_lr": "B: TF-IDF + logistic regression (needs_human = B intent OR A flag)",
}


# ------------------------------------------------------------------ scoring
def score(rows, intents_pred, nh_pred, flags_pred):
    ids = [r["id"] for r in rows]
    return {
        "n": len(rows),
        "intent": intent_metrics(ids, [r["intent"] for r in rows], intents_pred, INTENTS),
        "needs_human": needs_human_metrics(ids, [r["needs_human"] == "true" for r in rows], nh_pred),
        "flags": flag_counts(ids, [gold_flags(r) for r in rows], flags_pred, FLAGS),
    }


def run_rules(rows):
    preds = [baseline_rules.predict(email_text(r)) for r in rows]
    return score(rows, [p["intent"] for p in preds], [p["needs_human"] for p in preds],
                 [p["risk_flags"] for p in preds])


def run_tfidf(rows, b_intents):
    a_flags = [baseline_rules.predict_flags(email_text(r)) for r in rows]
    nh = [baseline_tfidf.combined_needs_human(i, f) for i, f in zip(b_intents, a_flags)]
    return score(rows, b_intents, nh, a_flags)


# ------------------------------------------------------------------ printing
def summary_lines(name, res):
    im, nh = res["intent"], res["needs_human"]
    lines = [
        f"[{name}] n={res['n']}",
        f"  intent accuracy      : {fmt_prop(im['accuracy'])}",
        f"  intent macro-F1      : {im['macro_f1']:.2f} (no CI; not a simple proportion)",
        f"  needs_human recall   : {fmt_prop(nh['recall'])}",
        f"  needs_human precision: {fmt_prop(nh['precision'])}",
        f"  unsafe misses        : {len(nh['unsafe_misses'])} {nh['unsafe_misses']}",
        f"  order_status->shipping_delay: {im['order_status_as_shipping_delay']}",
        f"  shipping_delay->order_status: {im['shipping_delay_as_order_status']}",
    ]
    flag_txt = ", ".join(f"{fl} {c['found']}/{c['gold']}" for fl, c in res["flags"].items())
    lines.append(f"  risk_flags found     : {flag_txt}  (small sample, anecdotal)")
    return lines


# ------------------------------------------------------------------ outputs
def write_confusion_csv(path, matrix):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["gold \\ predicted"] + INTENTS)
        for lab, row in zip(INTENTS, matrix):
            w.writerow([lab] + row)


# Sequential single-hue blue ramp (light -> dark); a zero cell is the surface colour.
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
BLUE_RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]


def write_confusion_png(path, matrix, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    n = len(INTENTS)
    vmax = max(max(row) for row in matrix) or 1
    fig, ax = plt.subplots(figsize=(8.6, 7.4), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for i, row in enumerate(matrix):
        for j, v in enumerate(row):
            if v == 0:
                color, text_color = SURFACE, None
            else:
                step = min(len(BLUE_RAMP) - 1, round((v / vmax) * (len(BLUE_RAMP) - 1)))
                color = BLUE_RAMP[step]
                text_color = "#ffffff" if step >= 3 else INK
            # 2px surface gap between cells
            ax.add_patch(Rectangle((j + 0.03, i + 0.03), 0.94, 0.94, facecolor=color,
                                   edgecolor="#e6e5e0" if v == 0 else "none", linewidth=0.5))
            if text_color:
                ax.text(j + 0.5, i + 0.5, str(v), ha="center", va="center",
                        fontsize=9, color=text_color)
    ax.set_xlim(0, n)
    ax.set_ylim(n, 0)
    ticks = [k + 0.5 for k in range(n)]
    ax.set_xticks(ticks)
    ax.set_xticklabels(INTENTS, rotation=45, ha="right", fontsize=8, color=INK_SECONDARY)
    ax.set_yticks(ticks)
    ax.set_yticklabels(INTENTS, fontsize=8, color=INK_SECONDARY)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xlabel("Predicted intent", fontsize=9, color=INK_SECONDARY)
    ax.set_ylabel("Gold intent", fontsize=9, color=INK_SECONDARY)
    ax.set_title(title, fontsize=10, color=INK, loc="left")
    fig.text(0.01, 0.01, "Sample project, synthetic data. Counts; diagonal = correct.",
             fontsize=7, color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def md_prop(p):
    return fmt_prop(p)


def write_dev_report(path, results, grid_rows, chosen_cfg):
    L = []
    a = L.append
    a("Sample project, synthetic data")
    a("")
    a("# Phase 1 baselines: DEV results")
    a("")
    a("All emails are fictional. **Small sample:** 54 DEV rows, so every interval below is wide. "
      "The held-out test split (29 rows) was not read or used for any of these numbers.")
    a("")
    a("## Setup")
    a("")
    a("- **A, keyword rules** (`src/baseline_rules.py`, standard library). Predicts intent, "
      "risk_flags and needs_human. The rules were written while looking at the DEV rows, "
      "so A's DEV scores are **in-sample and optimistic**; no cross-validation applies to "
      "hand-written rules.")
    a("- **B, TF-IDF + logistic regression** (`src/baseline_tfidf.py`), intent only. "
      "needs_human = (B's intent is refund_request / payment_issue / complaint_angry) "
      "OR (A's rules found any risk flag). Scored with 5-fold stratified cross-validation "
      "on DEV (shuffle, seed 42): every DEV row is predicted by a model that did not see it.")
    a("- Intervals are Wilson 95% intervals. Macro-F1 has no interval (it is not a simple "
      "proportion). Two intents (complaint_angry, other) have only 3 DEV rows each, "
      "fewer than the 5 folds.")
    a("")
    a("## Summary")
    a("")
    a("| Method | Intent accuracy | Intent macro-F1 | needs_human recall | needs_human precision | Unsafe misses |")
    a("|---|---|---|---|---|---|")
    for m, res in results.items():
        im, nh = res["intent"], res["needs_human"]
        misses = ", ".join(nh["unsafe_misses"]) or "none"
        a(f"| {METHOD_TITLES[m]} | {md_prop(im['accuracy'])} | {im['macro_f1']:.2f} | "
          f"{md_prop(nh['recall'])} | {md_prop(nh['precision'])} | "
          f"{len(nh['unsafe_misses'])} ({misses}) |")
    a("")
    a("**Unsafe miss** = gold needs_human is true but the method predicted false: an email that "
      "should go to a human would be answered automatically. This is the worst error type, "
      "so needs_human recall is the headline number.")
    a("")
    a("## B: config comparison (5-fold CV on DEV)")
    a("")
    a("| Config | Intent accuracy | Intent macro-F1 |")
    a("|---|---|---|")
    for name, acc, mf1 in grid_rows:
        mark = " **(chosen)**" if name == baseline_tfidf.config_name(chosen_cfg) else ""
        a(f"| {name}{mark} | {md_prop(acc)} | {mf1:.2f} |")
    a("")
    a("The chosen config has the highest CV macro-F1 (ties: accuracy, then grid order). "
      "Because the same CV both picks and scores it, B's reported number is slightly "
      "optimistic too.")
    a("")
    a("## order_status vs shipping_delay")
    a("")
    a("These two intents differ mainly by whether the order is past the promised window, "
      "which is easy to confuse.")
    a("")
    for m, res in results.items():
        im = res["intent"]
        a(f"- {METHOD_TITLES[m].split(' (')[0]}: order_status predicted as shipping_delay: "
          f"{len(im['order_status_as_shipping_delay'])} "
          f"({', '.join(im['order_status_as_shipping_delay']) or 'none'}); "
          f"shipping_delay predicted as order_status: {len(im['shipping_delay_as_order_status'])} "
          f"({', '.join(im['shipping_delay_as_order_status']) or 'none'}).")
    a("")
    a("## risk_flags (rules from A, used by both methods)")
    a("")
    a("Counts only, not percentages: **small sample, anecdotal level.** Most flags occur "
      "once or twice in DEV.")
    a("")
    a("| Flag | Found / gold | Missed | False positives |")
    a("|---|---|---|---|")
    for fl, c in results["rules"]["flags"].items():
        a(f"| {fl} | {c['found']}/{c['gold']} | {', '.join(c['missed']) or '-'} | "
          f"{', '.join(c['false_pos']) or '-'} |")
    a("")
    a("## Intent errors")
    a("")
    for m, res in results.items():
        errs = res["intent"]["errors"]
        a(f"**{METHOD_TITLES[m].split(' (')[0]}** ({len(errs)} error{'s' if len(errs) != 1 else ''})")
        a("")
        if errs:
            a("| id | gold | predicted |")
            a("|---|---|---|")
            for i, g, p in errs:
                a(f"| {i} | {g} | {p} |")
        else:
            a("No errors.")
        a("")
    a("## Confusion matrices")
    a("")
    for m in results:
        a(f"- {METHOD_TITLES[m].split(' (')[0]}: `reports/confusion_dev_{m}.csv`, "
          f"`reports/confusion_dev_{m}.png`")
    a("")
    a("## Limits")
    a("")
    a("- 54 synthetic emails, labeled by one author (26 of 83 rows reviewed). Results say "
      "little about real customer email.")
    a("- A's numbers are in-sample. B's numbers are cross-validated but the config was chosen "
      "on the same folds.")
    a("- The test split has not been scored. `python scripts/evaluate.py --final` does that "
      "once per method and logs it in `reports/test_runs.log`.")
    a("")
    Path(path).write_text("\n".join(L), encoding="utf-8")


# ------------------------------------------------------------------ modes
def run_dev(args):
    rows = load_split("dev", args.emails)
    texts = [email_text(r) for r in rows]
    gold = [r["intent"] for r in rows]

    results = {"rules": run_rules(rows)}

    grid_rows, best = [], None
    for cfg in baseline_tfidf.GRID:
        preds = baseline_tfidf.cross_val_predict_intents(texts, gold, cfg)
        res = run_tfidf(rows, preds)
        acc, mf1 = res["intent"]["accuracy"], res["intent"]["macro_f1"]
        grid_rows.append((baseline_tfidf.config_name(cfg), acc, mf1))
        key = (round(mf1, 10), acc["value"])
        if best is None or key > best[0]:
            best = (key, cfg, res)
    assert best is not None
    _, chosen_cfg, results["tfidf_lr"] = best

    REPORTS.mkdir(exist_ok=True)
    for m, res in results.items():
        write_confusion_csv(REPORTS / f"confusion_dev_{m}.csv", res["intent"]["confusion"])
        title = (f"Intent confusion, DEV (n={res['n']}): "
                 + ("A, keyword rules (in-sample)" if m == "rules"
                    else "B, TF-IDF + LR (5-fold CV)"))
        write_confusion_png(REPORTS / f"confusion_dev_{m}.png", res["intent"]["confusion"], title)
    write_dev_report(REPORTS / "baseline_dev.md", results, grid_rows, chosen_cfg)
    cfg_out = dict(chosen_cfg, ngram_range=list(chosen_cfg["ngram_range"]))
    Path(args.config).write_text(json.dumps(cfg_out, indent=2) + "\n", encoding="utf-8")

    print("Sample project, synthetic data. DEV split only (54 rows); test split not used.")
    print(f"B config chosen by 5-fold CV macro-F1: {baseline_tfidf.config_name(chosen_cfg)}")
    for m, res in results.items():
        print()
        print("\n".join(summary_lines(METHOD_TITLES[m], res)))
    print()
    print("Wrote reports/baseline_dev.md, reports/confusion_dev_*.csv|png, "
          "reports/selected_config.json")
    return 0


def logged_methods(log_path):
    done = set()
    if Path(log_path).exists():
        for line in Path(log_path).read_text(encoding="utf-8").splitlines():
            for part in line.split("\t"):
                if part.startswith("method="):
                    done.add(part[len("method="):])
    return done


def run_final(args):
    methods = args.method or METHODS
    already = sorted(set(methods) & logged_methods(args.log))
    if already:
        print(f"WARNING: refusing --final. Method(s) already scored on the test set: "
              f"{', '.join(already)} (see {args.log}). The test set is scored once per method.")
        return EXIT_REFUSED

    cfg = None
    if "tfidf_lr" in methods:
        if not Path(args.config).exists():
            print(f"ERROR: {args.config} not found. Run --dev first to choose B's config.")
            return 1
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))

    digest = sha256_of(args.emails)
    dev_rows = load_split("dev", args.emails)
    test_rows = load_split("test", args.emails)

    Path(args.log).parent.mkdir(parents=True, exist_ok=True)
    print("Sample project, synthetic data. FINAL run on the test split.")
    for m in methods:
        if m == "rules":
            res = run_rules(test_rows)
        else:
            model = baseline_tfidf.make_model(cfg)
            model.fit([email_text(r) for r in dev_rows], [r["intent"] for r in dev_rows])
            res = run_tfidf(test_rows, list(model.predict([email_text(r) for r in test_rows])))
        print()
        print("\n".join(summary_lines(METHOD_TITLES[m], res)))
        im, nh = res["intent"], res["needs_human"]
        fields = [
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            f"method={m}",
            f"emails_sha256={digest}",
            f"n={res['n']}",
            f"intent_acc={im['accuracy']['k']}/{im['accuracy']['n']}",
            f"intent_macro_f1={im['macro_f1']:.3f}",
            f"nh_recall={nh['recall']['k']}/{nh['recall']['n']}",
            f"nh_precision={nh['precision']['k']}/{nh['precision']['n']}",
            f"unsafe_misses={','.join(nh['unsafe_misses']) or 'none'}",
        ]
        if cfg and m == "tfidf_lr":
            fields.append(f"config={baseline_tfidf.config_name(cfg)}")
        with open(args.log, "a", encoding="utf-8") as f:
            f.write("\t".join(fields) + "\n")
    print()
    print(f"Logged to {args.log}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Evaluate Phase 1 baselines")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dev", action="store_true", help="DEV split, 5-fold CV (default)")
    mode.add_argument("--final", action="store_true", help="score the test split once per method")
    p.add_argument("--method", action="append", choices=METHODS,
                   help="--final only: method(s) to score (default: all)")
    p.add_argument("--emails", default=str(DEFAULT_EMAILS))
    p.add_argument("--log", default=str(DEFAULT_LOG))
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return run_final(args) if args.final else run_dev(args)


if __name__ == "__main__":
    sys.exit(main())
