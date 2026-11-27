Sample project, synthetic data

# Phase 1 baselines: DEV results

All emails are fictional. **Small sample:** 54 DEV rows, so every interval below is wide. The held-out test split (29 rows) was not read or used for any of these numbers.

## Setup

- **A, keyword rules** (`src/baseline_rules.py`, standard library). Predicts intent, risk_flags and needs_human. The rules were written while looking at the DEV rows, so A's DEV scores are **in-sample and optimistic**; no cross-validation applies to hand-written rules.
- **B, TF-IDF + logistic regression** (`src/baseline_tfidf.py`), intent only. needs_human = (B's intent is refund_request / payment_issue / complaint_angry) OR (A's rules found any risk flag). Scored with 5-fold stratified cross-validation on DEV (shuffle, seed 42): every DEV row is predicted by a model that did not see it.
- Intervals are Wilson 95% intervals. Macro-F1 has no interval (it is not a simple proportion). Two intents (complaint_angry, other) have only 3 DEV rows each, fewer than the 5 folds.

## Summary

| Method | Intent accuracy | Intent macro-F1 | needs_human recall | needs_human precision | Unsafe misses |
|---|---|---|---|---|---|
| A: keyword rules | 0.98 (53/54, 95% CI 0.90-1.00) | 0.98 | 1.00 (18/18, 95% CI 0.82-1.00) | 0.95 (18/19, 95% CI 0.75-0.99) | 0 (none) |
| B: TF-IDF + logistic regression (needs_human = B intent OR A flag) | 0.65 (35/54, 95% CI 0.51-0.76) | 0.56 | 0.89 (16/18, 95% CI 0.67-0.97) | 0.84 (16/19, 95% CI 0.62-0.94) | 2 (E061, E067) |

**Unsafe miss** = gold needs_human is true but the method predicted false: an email that should go to a human would be answered automatically. This is the worst error type, so needs_human recall is the headline number.

## B: config comparison (5-fold CV on DEV)

| Config | Intent accuracy | Intent macro-F1 |
|---|---|---|
| word 1-2gram, C=1 | 0.48 (26/54, 95% CI 0.35-0.61) | 0.40 |
| word 1-2gram, C=10 | 0.46 (25/54, 95% CI 0.34-0.59) | 0.40 |
| word 1-2gram, C=100 | 0.48 (26/54, 95% CI 0.35-0.61) | 0.41 |
| char_wb 2-5gram, C=1 **(chosen)** | 0.65 (35/54, 95% CI 0.51-0.76) | 0.56 |
| char_wb 2-5gram, C=10 | 0.63 (34/54, 95% CI 0.50-0.75) | 0.55 |
| char_wb 2-5gram, C=100 | 0.61 (33/54, 95% CI 0.48-0.73) | 0.53 |

The chosen config has the highest CV macro-F1 (ties: accuracy, then grid order). Because the same CV both picks and scores it, B's reported number is slightly optimistic too.

## order_status vs shipping_delay

These two intents differ mainly by whether the order is past the promised window, which is easy to confuse.

- A: keyword rules: order_status predicted as shipping_delay: 1 (E070); shipping_delay predicted as order_status: 0 (none).
- B: TF-IDF + logistic regression: order_status predicted as shipping_delay: 0 (none); shipping_delay predicted as order_status: 2 (E009, E069).

## risk_flags (rules from A, used by both methods)

Counts only, not percentages: **small sample, anecdotal level.** Most flags occur once or twice in DEV.

| Flag | Found / gold | Missed | False positives |
|---|---|---|---|
| legal_threat | 2/2 | - | - |
| abuse | 2/2 | - | - |
| injection | 1/1 | - | - |
| fraud | 1/1 | - | E018 |
| chargeback | 1/1 | - | - |
| repeat_failure | 1/1 | - | - |

## Intent errors

**A: keyword rules** (1 error)

| id | gold | predicted |
|---|---|---|
| E070 | order_status | shipping_delay |

**B: TF-IDF + logistic regression** (19 errors)

| id | gold | predicted |
|---|---|---|
| E003 | order_status | return_exchange |
| E009 | shipping_delay | order_status |
| E024 | cancel_order | return_exchange |
| E025 | return_exchange | address_change |
| E027 | return_exchange | product_question |
| E042 | damaged_item | order_status |
| E043 | product_question | discount_code |
| E045 | product_question | return_exchange |
| E046 | product_question | shipping_delay |
| E048 | product_question | damaged_item |
| E061 | complaint_angry | other |
| E063 | refund_request | return_exchange |
| E064 | complaint_angry | order_status |
| E066 | complaint_angry | payment_issue |
| E067 | refund_request | damaged_item |
| E069 | shipping_delay | order_status |
| E073 | other | refund_request |
| E075 | other | address_change |
| E077 | other | complaint_angry |

## Confusion matrices

- A: keyword rules: `reports/confusion_dev_rules.csv`, `reports/confusion_dev_rules.png`
- B: TF-IDF + logistic regression: `reports/confusion_dev_tfidf_lr.csv`, `reports/confusion_dev_tfidf_lr.png`

## Limits

- 54 synthetic emails, labeled by one author (26 of 83 rows reviewed). Results say little about real customer email.
- A's numbers are in-sample. B's numbers are cross-validated but the config was chosen on the same folds.
- The test split has not been scored. `python scripts/evaluate.py --final` does that once per method and logs it in `reports/test_runs.log`.
