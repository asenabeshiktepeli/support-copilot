# Support Copilot (Sample project, fictional data)

A sample project for e-commerce customer support: classify incoming emails, draft replies grounded in a written store policy, hand risky cases to a human, and measure quality.

All emails, names, order numbers and policies are fictional and were generated with an AI assistant.

## Phases

| Phase | Scope | Status |
|---|---|---|
| 0 | Synthetic dataset, labeling guide, dataset validation script | Done |
| 0b | Dataset hardening: `other` examples, innocent-intent/high-risk examples, multi-section policy labels, validator tests | Done |
| 0c | `risk_flags` column, flag-based `needs_human` rule, dataset v1 | Done |
| 1 | Intent and risk classification baseline (no language model) | Done: test split scored once per method (2026-12-08) |
| 2 | Policy-grounded reply drafts | Not started |
| 3 | Human handoff routing for risky emails | Not started |
| 4 | Quality evaluation and reporting | Not started |

## Support Quality Lab

The ticket data in this section is simulated by a script; it does not come from real customers. The analysis turns a ticket log into first-response times and SLA breach rates measured in business hours, with Wilson 95% intervals. The results show the method, not real support performance. See the report in [reports/tickets/summary.md](reports/tickets/summary.md) and the rubric for rating AI-drafted replies in [docs/reply_rubric.md](docs/reply_rubric.md).

## Contents

- `data/policy.md` — fictional "Sample Store" policy with fixed section IDs (`P1-shipping` … `P9-payment-issues`).
- `data/emails.csv` — 83 synthetic emails (`id, split, subject, body, intent, risk, needs_human, policy_section, risk_flags`). `policy_section` and `risk_flags` may list several values separated by `|`.
- `docs/labeling_guide.md` — intent definitions, risk levels, `needs_human` decision table, multi-intent rule.
- `scripts/validate_dataset.py` — dataset checks (Python standard library only).
- `tests/test_validator.py` — unit tests for the validator using corrupted temporary copies of the dataset.
- `src/baseline_rules.py` — baseline A: keyword/phrase rules for intent, `risk_flags` and `needs_human` (standard library).
- `src/baseline_tfidf.py` — baseline B: TF-IDF + logistic regression for intent; `needs_human` = B's intent is a human intent OR A found a risk flag.
- `src/metrics.py` — accuracy, macro-F1, needs_human recall/precision, Wilson 95% intervals.
- `scripts/evaluate.py` — `--dev` (default) and `--final` evaluation.
- `reports/baseline_dev.md` — DEV results, with confusion matrices in `reports/confusion_dev_*.csv|png`.
- `tests/test_evaluate.py` — `--final` refuses a second run for the same method; Wilson interval check.
- `data/tickets_sim.csv` — 400 simulated support tickets (no real customers).
- `scripts/generate_tickets.py` — generates the simulated tickets.
- `scripts/analyze_tickets.py` — first-response-time and SLA reports (business hours, Wilson 95% intervals) → `reports/tickets/`.
- `docs/reply_rubric.md` — rubric for rating AI-drafted replies.
- `data/reply_ratings_template.csv` and `scripts/score_replies.py` — rating sheet template and scorer.

## Phase 1 results (held-out test)

Two baselines, no language model or API. The test split (29 rows) was scored once per method on 2026-12-08 with the config chosen on DEV; both runs are logged in `reports/test_runs.log` with the SHA-256 of `data/emails.csv`, and the full output is in `reports/test_final.txt`.

| Method | DEV intent accuracy (54 rows) | TEST intent accuracy (29 rows, 95% CI) | TEST needs_human recall | Unsafe misses (test) |
|---|---|---|---|---|
| A: keyword rules | 53/54 | **19/29 = 0.66** (0.47-0.80) | 10/10 | 0 |
| B: TF-IDF + LR | 35/54 (5-fold CV) | **22/29 = 0.76** (0.58-0.88) | 9/10 | 1 (E072) |

What this shows:

- A's DEV score was in-sample, as noted before the test run: its rules were written while looking at the DEV rows. On unseen emails it drops from 0.98 to 0.66. The DEV number overstated it.
- B classifies intent better on the test split but misses one email that needed a person (E072). For a support inbox, that miss matters more than a few points of accuracy.
- With 29 test rows the intervals are wide and overlap. These numbers do not show that either method is better on real email.
- The test split has now been used. Any further change to the methods needs a new, unseen test set.

## Evaluate

```
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts/evaluate.py --dev
```

`--final` scores the held-out test split once per method and appends a line (timestamp, method, SHA-256 of `data/emails.csv`) to `reports/test_runs.log`. A second `--final` for the same method is refused. Only the project owner should run it.

## Dataset splits

Dataset v1: 83 rows (54 dev / 29 test). The test split is held out; it must not be changed or used for tuning after the first model run.

- `dev`: 54 emails, used for development.
- `test`: 29 emails. **Held-out test set, do not tune on it.**
- Held-out test set: 29 rows, 95% intervals will be wide, reported as such.

## Validate

```
python scripts/validate_dataset.py
python -m unittest discover -s tests
```

Exit code 0 means all checks passed; 1 means at least one check failed.

Label review: the author reviewed a sample of 26 of the 83 rows. The remaining rows are unreviewed.
