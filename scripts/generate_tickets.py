"""Generate a simulated ticket log for support metrics.

SIMULATED DATA, not real customer data.
Every number below is an ASSUMPTION chosen for a sample project. None of them
is a real measurement.

Output: data/tickets_sim.csv (400 rows, seed 42, reproducible).
Columns: ticket_id, created_at, first_response_at, resolved_at, intent, risk,
needs_human, priority, reopened, csat, channel.

Assumptions
-----------
Labels
  - (intent, risk, needs_human) is sampled as a triple from the empirical joint
    distribution of the DEV split of data/emails.csv (54 rows). Only labels are
    read. No subject/body text is copied and tickets do not link to emails.
    The test split is not read, so the held-out set stays untouched.
Priority (deterministic)
  - risk == high                      -> urgent
  - risk == medium and needs_human    -> high
  - otherwise                         -> normal
created_at
  - Uniform second within 2026-09-01 00:00:00 .. 2026-10-31 23:59:59, naive
    local store time, no public holidays.
  - Day weights: Mon-Fri 1.0, Sat 0.35, Sun 0.25.
  - Hour weights (see HOUR_WEIGHTS): low at night, peaks 09-12 and 13-16,
    moderate evening.
Business hours
  - Support works Mon-Fri 09:00-18:00. All durations are business time: a
    ticket created outside these hours starts counting at the next business
    moment (e.g. Saturday 14:00 -> Monday 09:00).
First response time (business hours, log-normal, sigma 0.8)
  - Median: urgent 0.5 h, high 2 h, normal 5 h.
Resolution time after first response (business hours, log-normal, sigma 0.9)
  - Median: urgent 4 h, high 8 h, normal 6 h; x1.8 if needs_human.
  - Reopened tickets get extra work: log-normal, median 6 h, sigma 0.8.
  - Minimum duration for any step: 60 seconds.
Reopened
  - Probability 0.07, or 0.13 when risk == high (about 8% overall).
CSAT
  - 35% of tickets answer the survey; the rest are blank.
  - score = round(4.6 - 0.12 * first_response_hours - 1.3 * reopened
    + Normal(0, 0.8)), clipped to 1..5.
SLA targets used in the summary (first response, business hours)
  - urgent 1 h, high 4 h, normal 8 h.

Usage:
    python scripts/generate_tickets.py [--out data/tickets_sim.csv] [--n 400] [--seed 42]
"""

import argparse
import csv
import math
import random
import statistics
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMAILS = ROOT / "data" / "emails.csv"
DEFAULT_OUT = ROOT / "data" / "tickets_sim.csv"

COLUMNS = ["ticket_id", "created_at", "first_response_at", "resolved_at", "intent", "risk",
           "needs_human", "priority", "reopened", "csat", "channel"]
PRIORITIES = ["urgent", "high", "normal"]

START_DATE = date(2026, 9, 1)
END_DATE = date(2026, 10, 31)
DAY_WEIGHTS = [1.0, 1.0, 1.0, 1.0, 1.0, 0.35, 0.25]  # Mon..Sun
HOUR_WEIGHTS = [0.2, 0.1, 0.1, 0.1, 0.1, 0.2, 0.4, 0.8, 1.5, 2.5, 3.0, 2.8,
                2.0, 2.6, 2.7, 2.4, 2.0, 1.6, 1.3, 1.1, 1.0, 0.9, 0.6, 0.4]  # 00..23
OPEN, CLOSE = time(9, 0), time(18, 0)

FRT_MEDIAN_H = {"urgent": 0.5, "high": 2.0, "normal": 5.0}
FRT_SIGMA = 0.8
RES_MEDIAN_H = {"urgent": 4.0, "high": 8.0, "normal": 6.0}
RES_SIGMA = 0.9
NEEDS_HUMAN_RES_FACTOR = 1.8
REOPEN_EXTRA_MEDIAN_H, REOPEN_EXTRA_SIGMA = 6.0, 0.8
MIN_STEP_S = 60

REOPEN_P = {"high": 0.13}
REOPEN_P_DEFAULT = 0.07
CSAT_RESPONSE_P = 0.35
SLA_H = {"urgent": 1, "high": 4, "normal": 8}

FMT = "%Y-%m-%d %H:%M:%S"


# ------------------------------------------------------------------ business time
def next_business_moment(t):
    """Return t if it is inside business hours, else the next opening time."""
    while True:
        if t.weekday() >= 5 or t.time() >= CLOSE:
            t = datetime.combine(t.date() + timedelta(days=1), OPEN)
        elif t.time() < OPEN:
            t = datetime.combine(t.date(), OPEN)
        else:
            return t


def add_business_seconds(t, seconds):
    t = next_business_moment(t)
    while True:
        available = (datetime.combine(t.date(), CLOSE) - t).total_seconds()
        if seconds <= available:
            return t + timedelta(seconds=seconds)
        seconds -= available
        t = next_business_moment(datetime.combine(t.date(), CLOSE))


def business_seconds_between(a, b):
    total, day = 0.0, a.date()
    while day <= b.date():
        if day.weekday() < 5:
            lo = max(a, datetime.combine(day, OPEN))
            hi = min(b, datetime.combine(day, CLOSE))
            total += max(0.0, (hi - lo).total_seconds())
        day += timedelta(days=1)
    return total


# ------------------------------------------------------------------ sampling
def load_label_triples(path=EMAILS):
    """(intent, risk, needs_human) triples from the DEV split only. Labels only."""
    with open(path, encoding="utf-8", newline="") as f:
        return [(r["intent"], r["risk"], r["needs_human"] == "true")
                for r in csv.DictReader(f) if r["split"] == "dev"]


def priority_for(risk, needs_human):
    if risk == "high":
        return "urgent"
    if risk == "medium" and needs_human:
        return "high"
    return "normal"


def lognormal_seconds(rng, median_h, sigma):
    return max(MIN_STEP_S, round(rng.lognormvariate(math.log(median_h * 3600), sigma)))


def sample_created(rng, days):
    day = rng.choices(days, weights=[DAY_WEIGHTS[d.weekday()] for d in days])[0]
    hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
    return datetime.combine(day, time(hour, rng.randrange(60), rng.randrange(60)))


def generate(n, seed):
    rng = random.Random(seed)
    triples = load_label_triples()
    days = [START_DATE + timedelta(days=i) for i in range((END_DATE - START_DATE).days + 1)]
    tickets = []
    for _ in range(n):
        intent, risk, needs_human = rng.choice(triples)
        prio = priority_for(risk, needs_human)
        created = sample_created(rng, days)
        frt_s = lognormal_seconds(rng, FRT_MEDIAN_H[prio], FRT_SIGMA)
        first = add_business_seconds(created, frt_s)
        res_median = RES_MEDIAN_H[prio] * (NEEDS_HUMAN_RES_FACTOR if needs_human else 1.0)
        res_s = lognormal_seconds(rng, res_median, RES_SIGMA)
        reopened = rng.random() < REOPEN_P.get(risk, REOPEN_P_DEFAULT)
        if reopened:
            res_s += lognormal_seconds(rng, REOPEN_EXTRA_MEDIAN_H, REOPEN_EXTRA_SIGMA)
        resolved = add_business_seconds(first, res_s)
        csat = None
        if rng.random() < CSAT_RESPONSE_P:
            frt_h = business_seconds_between(created, first) / 3600
            raw = 4.6 - 0.12 * frt_h - 1.3 * reopened + rng.gauss(0, 0.8)
            csat = min(5, max(1, round(raw)))
        tickets.append({"created": created, "first": first, "resolved": resolved,
                        "intent": intent, "risk": risk, "needs_human": needs_human,
                        "priority": prio, "reopened": reopened, "csat": csat})
    tickets.sort(key=lambda t: t["created"])
    for i, t in enumerate(tickets, 1):
        t["ticket_id"] = f"T{i:04d}"
    return tickets


# ------------------------------------------------------------------ checks and output
def validate(tickets, n):
    assert len(tickets) == n, f"expected {n} rows, got {len(tickets)}"
    for t in tickets:
        assert t["created"] < t["first"] <= t["resolved"], t["ticket_id"]
        assert t["priority"] in PRIORITIES, t["ticket_id"]
        assert t["priority"] == priority_for(t["risk"], t["needs_human"]), t["ticket_id"]
        assert t["csat"] is None or 1 <= t["csat"] <= 5, t["ticket_id"]
        assert START_DATE <= t["created"].date() <= END_DATE, t["ticket_id"]
    assert len({t["ticket_id"] for t in tickets}) == n


def write_csv(tickets, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for t in tickets:
            w.writerow([t["ticket_id"], t["created"].strftime(FMT), t["first"].strftime(FMT),
                        t["resolved"].strftime(FMT), t["intent"], t["risk"],
                        str(t["needs_human"]).lower(), t["priority"],
                        str(t["reopened"]).lower(), "" if t["csat"] is None else t["csat"],
                        "email"])


def summary(tickets):
    n = len(tickets)
    print(f"SIMULATED DATA, not real customer data. rows={n}")
    counts = Counter(t["priority"] for t in tickets)
    print("priority: " + ", ".join(f"{p} {counts[p]} ({counts[p] / n:.1%})" for p in PRIORITIES))
    print("first response, business hours (median) and SLA breach rate:")
    for p in PRIORITIES:
        hrs = [business_seconds_between(t["created"], t["first"]) / 3600
               for t in tickets if t["priority"] == p]
        if not hrs:
            continue
        breaches = sum(h > SLA_H[p] for h in hrs)
        print(f"  {p:<7} median {statistics.median(hrs):5.2f} h | SLA {SLA_H[p]} h: "
              f"{breaches}/{len(hrs)} breached ({breaches / len(hrs):.1%})")
    reopened = sum(t["reopened"] for t in tickets)
    print(f"reopened: {reopened}/{n} ({reopened / n:.1%})")
    scores = [t["csat"] for t in tickets if t["csat"] is not None]
    mean = f"{statistics.mean(scores):.2f}" if scores else "n/a"
    print(f"csat: {len(scores)}/{n} answered ({len(scores) / n:.1%}), mean {mean}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Generate simulated support tickets")
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--n", type=int, default=400)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args(argv)
    tickets = generate(args.n, args.seed)
    validate(tickets, args.n)
    write_csv(tickets, args.out)
    summary(tickets)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
