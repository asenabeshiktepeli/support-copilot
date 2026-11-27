"""Analyze the simulated ticket log and write charts plus a summary.

SIMULATED DATA, not real customer data. Findings reflect the generator's
assumptions (scripts/generate_tickets.py) and demonstrate the reporting
pipeline, not real performance.

Input : data/tickets_sim.csv (read only)
Output: reports/tickets/*.png and reports/tickets/summary.md

Definitions
-----------
- Business hours: Mon-Fri 09:00-18:00, no public holidays. All durations are
  business time, so a ticket created on Saturday starts counting on Monday 09:00.
- First response time (FRT): business hours from created_at to first_response_at.
- Resolution time: business hours from created_at to resolved_at.
- SLA breach: FRT above the target for the ticket's priority
  (urgent 1 h, high 4 h, normal 8 h).
- Intervals: Wilson 95% (src.metrics.wilson_interval).
- Arrival window: "business hours" (weekday 09:00-17:59), "weekday off-hours"
  (weekday outside that window), "weekend" (Sat/Sun).
- Weeks start on Monday and are assigned by created_at.

Nothing here is random, so two runs on the same input give the same numbers.

Usage:
    python scripts/analyze_tickets.py [--tickets data/tickets_sim.csv] [--out reports/tickets]
"""

import argparse
import csv
import statistics
import sys
from collections import defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.metrics import wilson_interval  # noqa: E402

DEFAULT_TICKETS = ROOT / "data" / "tickets_sim.csv"
DEFAULT_OUT = ROOT / "reports" / "tickets"

COLUMNS = ["ticket_id", "created_at", "first_response_at", "resolved_at", "intent", "risk",
           "needs_human", "priority", "reopened", "csat", "channel"]
PRIORITIES = ["urgent", "high", "normal"]
SLA_H = {"urgent": 1, "high": 4, "normal": 8}
ARRIVAL = ["business hours", "weekday off-hours", "weekend"]
FRT_BUCKETS = [("0-1 h", 0, 1), ("1-4 h", 1, 4), ("4-8 h", 4, 8), ("8+ h", 8, float("inf"))]
SMALL_N = 10
OPEN, CLOSE = time(9, 0), time(18, 0)
FMT = "%Y-%m-%d %H:%M:%S"

# Palette: validated categorical slots 1-3 (blue, orange, aqua), fixed order.
PRIORITY_COLOR = {"urgent": "#2a78d6", "high": "#eb6834", "normal": "#1baf7a"}
SINGLE = "#2a78d6"
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"

WIDTH_IN, DPI = 10, 120  # 1200 px wide
TAG = "SIMULATED DATA"


# ------------------------------------------------------------------ business time
def business_seconds_between(a, b):
    """Seconds of Mon-Fri 09:00-18:00 inside [a, b]."""
    total, day = 0.0, a.date()
    while day <= b.date():
        if day.weekday() < 5:
            lo = max(a, datetime.combine(day, OPEN))
            hi = min(b, datetime.combine(day, CLOSE))
            total += max(0.0, (hi - lo).total_seconds())
        day += timedelta(days=1)
    return total


def arrival_window(t):
    if t.weekday() >= 5:
        return "weekend"
    return "business hours" if OPEN <= t.time() < CLOSE else "weekday off-hours"


# ------------------------------------------------------------------ load and check
def load(path):
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == COLUMNS, f"unexpected columns: {reader.fieldnames}"
        raw = list(reader)
    rows = []
    for r in raw:
        created = datetime.strptime(r["created_at"], FMT)
        first = datetime.strptime(r["first_response_at"], FMT)
        resolved = datetime.strptime(r["resolved_at"], FMT)
        assert created < first <= resolved, r["ticket_id"]
        assert r["priority"] in PRIORITIES, r["ticket_id"]
        assert r["needs_human"] in ("true", "false") and r["reopened"] in ("true", "false")
        assert r["channel"] == "email", r["ticket_id"]
        csat = int(r["csat"]) if r["csat"] else None
        assert csat is None or 1 <= csat <= 5, r["ticket_id"]
        frt_h = business_seconds_between(created, first) / 3600
        res_h = business_seconds_between(created, resolved) / 3600
        assert frt_h > 0 and res_h >= frt_h, r["ticket_id"]
        rows.append({
            "id": r["ticket_id"], "created": created, "intent": r["intent"],
            "priority": r["priority"], "reopened": r["reopened"] == "true", "csat": csat,
            "frt_h": frt_h, "res_h": res_h, "breach": frt_h > SLA_H[r["priority"]],
            "arrival": arrival_window(created),
        })
    assert rows, "no tickets"
    assert len({r["id"] for r in rows}) == len(rows), "duplicate ticket_id"
    return rows


def rate(rows):
    k, n = sum(r["breach"] for r in rows), len(rows)
    ci = wilson_interval(k, n)
    return {"k": k, "n": n, "p": k / n if n else None, "lo": ci[0] if ci else None,
            "hi": ci[1] if ci else None}


def pct(x):
    return f"{100 * x:.1f}%"


# ------------------------------------------------------------------ chart helpers
def setup_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.size": 11, "axes.titlesize": 13, "axes.labelsize": 11,
        "xtick.labelsize": 10.5, "ytick.labelsize": 10.5,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "text.color": INK, "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
        "axes.edgecolor": AXIS, "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "axes.titlelocation": "left",
    })
    return plt


def finish(plt, fig, path, note):
    fig.text(0.01, 0.01, note, fontsize=9, color=INK_2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path, dpi=DPI, metadata={"Software": None})
    plt.close(fig)


def percent_axis(ax, top):
    from matplotlib.ticker import PercentFormatter
    ax.set_ylim(0, top)
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))


def ci_dots(ax, labels, stats, colors, ylabel):
    """Dot + Wilson 95% interval per category, labelled k/n and rate."""
    xs = range(len(labels))
    for x, s, c in zip(xs, stats, colors):
        ax.plot([x, x], [s["lo"], s["hi"]], color=c, linewidth=2, solid_capstyle="round")
        ax.plot(x, s["p"], "o", markersize=10, color=c, markeredgecolor=SURFACE,
                markeredgewidth=2, zorder=3)
        ax.annotate(f"{pct(s['p'])}\n{s['k']}/{s['n']} breached\n"
                    f"95% CI {pct(s['lo'])}-{pct(s['hi'])}",
                    (x, s["p"]), xytext=(14, 0), textcoords="offset points",
                    va="center", fontsize=10, color=INK)
    ax.set_xticks(list(xs))
    ax.set_xticklabels(labels)
    ax.set_xlim(-0.5, len(labels) - 0.2)
    percent_axis(ax, max(s["hi"] for s in stats) * 1.15)
    ax.set_ylabel(ylabel)


# ------------------------------------------------------------------ charts
def chart_frt_box(plt, rows, path):
    from matplotlib.ticker import FixedLocator, FuncFormatter
    fig, ax = plt.subplots(figsize=(WIDTH_IN, 6))
    data = [[r["frt_h"] for r in rows if r["priority"] == p] for p in PRIORITIES]
    bp = ax.boxplot(data, positions=range(len(PRIORITIES)), widths=0.45, patch_artist=True,
                    whis=(5, 95), medianprops={"color": INK, "linewidth": 2},
                    flierprops={"marker": "o", "markersize": 4, "markerfacecolor": MUTED,
                                "markeredgecolor": "none", "alpha": 0.7})
    for patch, p in zip(bp["boxes"], PRIORITIES):
        patch.set_facecolor(PRIORITY_COLOR[p] + "40")
        patch.set_edgecolor(PRIORITY_COLOR[p])
        patch.set_linewidth(2)
    for key in ("whiskers", "caps"):
        for line, p in zip(bp[key], [p for p in PRIORITIES for _ in (0, 1)]):
            line.set_color(PRIORITY_COLOR[p])
            line.set_linewidth(1.5)
    for i, p in enumerate(PRIORITIES):
        ax.hlines(SLA_H[p], i - 0.38, i + 0.38, colors=INK_2, linestyles="--", linewidth=1.5)
        ax.text(i + 0.4, SLA_H[p], f"SLA {SLA_H[p]} h", va="center", fontsize=10, color=INK_2)
        med = statistics.median(data[i])
        ax.text(i - 0.25, med, f"median {med:.2f} h ", va="center", ha="right",
                fontsize=10, color=INK)
    ax.set_yscale("log")
    ticks = [0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 64]
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_locator(FixedLocator([]))
    ax.set_xticks(range(len(PRIORITIES)))
    ax.set_xticklabels([f"{p}\n(n={len(d)})" for p, d in zip(PRIORITIES, data)])
    ax.set_xlim(-0.8, len(PRIORITIES) - 0.3)
    ax.set_ylabel("First response time (business hours, log scale)")
    ax.set_xlabel("Priority")
    ax.set_title(f"{TAG} - First response time by priority, with SLA targets")
    finish(plt, fig, path, "Box = 25th-75th percentile, line = median, whiskers = 5th-95th "
                           "percentile, dots = outside that range. Business hours Mon-Fri 09-18.")


def chart_sla_priority(plt, by_prio, path):
    fig, ax = plt.subplots(figsize=(WIDTH_IN, 5.5))
    ci_dots(ax, [f"{p}\n(SLA {SLA_H[p]} h)" for p in PRIORITIES], [by_prio[p] for p in PRIORITIES],
            [PRIORITY_COLOR[p] for p in PRIORITIES], "SLA breach rate (% of tickets)")
    ax.set_xlabel("Priority")
    ax.set_title(f"{TAG} - First-response SLA breach rate by priority (Wilson 95% CI)")
    finish(plt, fig, path, "Breach = first response time above the priority's target, "
                           "measured in business hours.")


def chart_sla_arrival(plt, by_arrival, path):
    fig, ax = plt.subplots(figsize=(WIDTH_IN, 5.5))
    ci_dots(ax, [f"{a}\n(n={by_arrival[a]['n']})" for a in ARRIVAL],
            [by_arrival[a] for a in ARRIVAL], [SINGLE] * len(ARRIVAL),
            "SLA breach rate (% of tickets)")
    ax.set_xlabel("When the ticket arrived")
    ax.set_title(f"{TAG} - SLA breach rate by arrival window (Wilson 95% CI)")
    finish(plt, fig, path, "Business hours = Mon-Fri 09:00-17:59. Off-hours and weekend "
                           "tickets start their clock at the next opening time.")


def weekly(rows):
    weeks = defaultdict(list)
    for r in rows:
        monday = (r["created"] - timedelta(days=r["created"].weekday())).date()
        weeks[monday].append(r)
    first_day = min(r["created"] for r in rows).date()
    last_day = max(r["created"] for r in rows).date()
    out = []
    for monday in sorted(weeks):
        wk = weeks[monday]
        lo, hi = max(monday, first_day), min(monday + timedelta(days=6), last_day)
        label = f"{lo:%b %d}-{hi:%d}" if lo.month == hi.month else f"{lo:%b %d}-{hi:%b %d}"
        out.append({"label": label, "n": len(wk), "partial": (hi - lo).days < 6,
                    "median_res": statistics.median(r["res_h"] for r in wk)})
    return out


def chart_weekly(plt, weeks, path):
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(WIDTH_IN, 7.5), sharex=True,
                                      gridspec_kw={"height_ratios": [1, 1]})
    xs = list(range(len(weeks)))
    top.bar(xs, [w["n"] for w in weeks], width=0.7, color=SINGLE,
            edgecolor=SURFACE, linewidth=2)
    for x, w in zip(xs, weeks):
        top.text(x, w["n"], f"{w['n']}", ha="center", va="bottom", fontsize=10, color=INK)
    top.set_ylabel("Tickets created")
    top.set_ylim(0, max(w["n"] for w in weeks) * 1.18)
    top.set_title(f"{TAG} - Weekly ticket volume (top) and median resolution time (bottom)")
    bottom.plot(xs, [w["median_res"] for w in weeks], color=SINGLE, linewidth=2,
                marker="o", markersize=8, markeredgecolor=SURFACE, markeredgewidth=2)
    for x, w in zip(xs, weeks):
        bottom.annotate(f"{w['median_res']:.1f}", (x, w["median_res"]), xytext=(0, 9),
                        textcoords="offset points", ha="center", fontsize=10, color=INK)
    bottom.set_ylabel("Median resolution time\n(business hours)")
    bottom.set_ylim(0, max(w["median_res"] for w in weeks) * 1.25)
    bottom.set_xticks(xs)
    bottom.set_xticklabels([w["label"] + (" *" if w["partial"] else "") for w in weeks],
                           rotation=35, ha="right")
    bottom.set_xlabel("Week (Mon-Sun, by created date)")
    finish(plt, fig, path, "* partial week. Resolution time = created_at to resolved_at in "
                           "business hours, median per week.")


def csat_buckets(rows):
    out = []
    for name, lo, hi in FRT_BUCKETS:
        scores = [r["csat"] for r in rows if r["csat"] is not None and lo <= r["frt_h"] < hi]
        out.append({"name": name, "n": len(scores),
                    "mean": statistics.mean(scores) if scores else None})
    return out


def chart_csat(plt, buckets, answered, total, path):
    fig, ax = plt.subplots(figsize=(WIDTH_IN, 5.5))
    xs = list(range(len(buckets)))
    means = [b["mean"] or 0 for b in buckets]
    ax.bar(xs, means, width=0.6, color=SINGLE, edgecolor=SURFACE, linewidth=2)
    for x, b in zip(xs, buckets):
        label = f"mean {b['mean']:.2f}\nn={b['n']}" if b["n"] else "n=0"
        ax.text(x, (b["mean"] or 0) + 0.08, label, ha="center", va="bottom",
                fontsize=10, color=INK)
    ax.set_xticks(xs)
    ax.set_xticklabels([b["name"] for b in buckets])
    ax.set_ylim(0, 5.9)
    ax.set_yticks([0, 1, 2, 3, 4, 5])
    ax.set_ylabel("Mean CSAT (1-5)")
    ax.set_xlabel("First response time (business hours)")
    ax.set_title(f"{TAG} - Mean CSAT by first response time "
                 f"(only {100 * answered / total:.0f}% of tickets answered the survey)")
    finish(plt, fig, path, f"{answered} of {total} tickets have a CSAT score. "
                           "Buckets: 0-1 h means 0 <= FRT < 1 h, and so on.")


# ------------------------------------------------------------------ summary
def ci_text(s):
    return f"{pct(s['p'])} ({s['k']}/{s['n']}; 95% CI {pct(s['lo'])}-{pct(s['hi'])})"


def write_summary(path, rows, by_prio, by_arrival, by_intent, weeks, buckets, answered):
    n = len(rows)
    start, end = min(r["created"] for r in rows), max(r["created"] for r in rows)
    reopened = sum(r["reopened"] for r in rows)
    overall = rate(rows)
    L = []
    a = L.append
    a("# Ticket metrics report")
    a("")
    a("**SIMULATED DATA, not real customer data. Findings reflect the generator's assumptions "
      "and demonstrate the reporting pipeline, not real performance.**")
    a("")
    a("## Data")
    a("")
    a(f"- Source: `data/tickets_sim.csv`, made by `scripts/generate_tickets.py` (seed 42).")
    a(f"- {n} tickets, created {start:%Y-%m-%d} to {end:%Y-%m-%d}, channel email.")
    a("- Durations are business hours (Mon-Fri 09:00-18:00, no holidays). SLA targets for "
      "first response: urgent 1 h, high 4 h, normal 8 h.")
    a(f"- Overall SLA breach: {ci_text(overall)}. Reopened: {reopened}/{n} ({pct(reopened / n)}). "
      f"CSAT answered: {answered}/{n} ({pct(answered / n)}), mean "
      f"{statistics.mean(r['csat'] for r in rows if r['csat'] is not None):.2f}.")
    a("")
    a("## By priority")
    a("")
    a("| Priority | n | Median first response (h) | SLA breach (95% CI) | Median resolution (h) |")
    a("|---|---|---|---|---|")
    for p in PRIORITIES:
        pr = [r for r in rows if r["priority"] == p]
        a(f"| {p} (SLA {SLA_H[p]} h) | {len(pr)} | "
          f"{statistics.median(r['frt_h'] for r in pr):.2f} | {ci_text(by_prio[p])} | "
          f"{statistics.median(r['res_h'] for r in pr):.2f} |")
    a("")
    a("## By arrival window")
    a("")
    a("| Arrival | n | SLA breach (95% CI) |")
    a("|---|---|---|")
    for w in ARRIVAL:
        a(f"| {w} | {by_arrival[w]['n']} | {ci_text(by_arrival[w])} |")
    a("")
    a("Differences between windows are within the confidence intervals; the lower weekend "
      f"rate (n={by_arrival['weekend']['n']}) is likely sampling noise.")
    a("")
    a("## SLA breach by intent")
    a("")
    a("Intent rates are confounded by priority: priority is set from risk and needs_human, "
      "and each priority has a different SLA target and response speed. For example "
      "complaint_angry tickets are mostly urgent, so a low breach rate there reflects the "
      "priority mix, not the intent itself. Read this table together with the priority table.")
    a("")
    a(f"Rows with n < {SMALL_N} are marked **small n**: too few tickets to read a rate from.")
    a("")
    a("| Intent | n | SLA breach (95% CI) | Note |")
    a("|---|---|---|---|")
    for intent, s in sorted(by_intent.items(), key=lambda kv: (-kv[1]["p"], kv[0])):
        a(f"| {intent} | {s['n']} | {ci_text(s)} | {'**small n**' if s['n'] < SMALL_N else ''} |")
    a("")
    worst = max(PRIORITIES, key=lambda p: by_prio[p]["p"])
    best = min(PRIORITIES, key=lambda p: by_prio[p]["p"])
    a("## What this report shows")
    a("")
    a(f"- The pipeline turns a ticket log into business-hour durations, SLA breach rates with "
      f"Wilson intervals, weekly trends and CSAT by response time. Charts: "
      f"`frt_by_priority.png`, `sla_by_priority.png`, `sla_by_arrival.png`, `weekly.png`, "
      f"`csat_by_frt.png`.")
    a(f"- In this simulated log, the breach rate is highest for {worst} "
      f"({pct(by_prio[worst]['p'])}) and lowest for {best} ({pct(by_prio[best]['p'])}). "
      f"This depends on the generator's assumed medians relative to each SLA target, so it "
      f"is an artifact of the assumptions, not a finding. "
      f"The intervals are wide; see the table before comparing groups.")
    a(f"- Breach rate by arrival window: "
      + "; ".join(f"{w} {pct(by_arrival[w]['p'])} (n={by_arrival[w]['n']})" for w in ARRIVAL)
      + ". Off-hours tickets start their clock at the next opening time, so they are not "
        "penalized for the night.")
    a(f"- Mean CSAT by first response bucket: "
      + "; ".join(f"{b['name']} {b['mean']:.2f} (n={b['n']})" if b["n"] else f"{b['name']} n=0"
                  for b in buckets)
      + ". The generator lowers CSAT as response time grows, so this pattern is built in.")
    a("")
    a("## Limitations")
    a("")
    a("- Synthetic data: every rate, duration and CSAT score comes from assumptions written "
      "in `scripts/generate_tickets.py`, not from measurements.")
    a("- Label mix (intent, risk, needs_human) is resampled from only 54 DEV emails, so "
      "intent and priority shares inherit that small base.")
    a(f"- Only {pct(answered / n)} of tickets have a CSAT score; survey responders may not "
      "represent all customers (here they are chosen at random, which real surveys are not).")
    a(f"- {n} tickets over {len(weeks)} weeks: per-intent and per-week numbers rest on few "
      "tickets, and the first and last weeks are partial.")
    a("- No public holidays, time zones, agent staffing or queue effects are modeled.")
    a("")
    Path(path).write_text("\n".join(L), encoding="utf-8")


# ------------------------------------------------------------------ main
def main(argv=None):
    p = argparse.ArgumentParser(description="Analyze simulated support tickets")
    p.add_argument("--tickets", default=str(DEFAULT_TICKETS))
    p.add_argument("--out", default=str(DEFAULT_OUT))
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    rows = load(args.tickets)
    by_prio = {p: rate([r for r in rows if r["priority"] == p]) for p in PRIORITIES}
    by_arrival = {w: rate([r for r in rows if r["arrival"] == w]) for w in ARRIVAL}
    by_intent = {i: rate([r for r in rows if r["intent"] == i])
                 for i in sorted({r["intent"] for r in rows})}
    weeks = weekly(rows)
    buckets = csat_buckets(rows)
    answered = sum(r["csat"] is not None for r in rows)

    assert sum(s["n"] for s in by_prio.values()) == len(rows)
    assert sum(s["n"] for s in by_arrival.values()) == len(rows)
    assert sum(w["n"] for w in weeks) == len(rows)
    assert sum(b["n"] for b in buckets) == answered

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    plt = setup_matplotlib()
    chart_frt_box(plt, rows, out / "frt_by_priority.png")
    chart_sla_priority(plt, by_prio, out / "sla_by_priority.png")
    chart_sla_arrival(plt, by_arrival, out / "sla_by_arrival.png")
    chart_weekly(plt, weeks, out / "weekly.png")
    chart_csat(plt, buckets, answered, len(rows), out / "csat_by_frt.png")
    write_summary(out / "summary.md", rows, by_prio, by_arrival, by_intent, weeks, buckets,
                  answered)

    print(f"{TAG}, not real customer data. tickets={len(rows)}")
    for p in PRIORITIES:
        print(f"  SLA breach {p:<7}: {ci_text(by_prio[p])}")
    print(f"Wrote charts and summary.md to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
