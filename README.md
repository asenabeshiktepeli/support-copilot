# Support Copilot (Sample project, fictional data)

A sample project for e-commerce customer support: classify incoming emails, draft replies grounded in a written store policy, hand risky cases to a human, and measure quality.

All emails, names, order numbers and policies are fictional and were generated with an AI assistant.

## Phases

| Phase | Scope | Status |
|---|---|---|
| 0 | Synthetic dataset, labeling guide, dataset validation script | Done |
| 0b | Dataset hardening: `other` examples, innocent-intent/high-risk examples, multi-section policy labels, validator tests | Done |
| 0c | `risk_flags` column, flag-based `needs_human` rule, dataset v1 | Done |
| 1 | Intent and risk classification baseline | Not started |
| 2 | Policy-grounded reply drafts | Not started |
| 3 | Human handoff routing for risky emails | Not started |
| 4 | Quality evaluation and reporting | Not started |

## Contents

- `data/policy.md` — fictional "Sample Store" policy with fixed section IDs (`P1-shipping` … `P9-payment-issues`).
- `data/emails.csv` — 83 synthetic emails (`id, split, subject, body, intent, risk, needs_human, policy_section, risk_flags`). `policy_section` and `risk_flags` may list several values separated by `|`.
- `docs/labeling_guide.md` — intent definitions, risk levels, `needs_human` decision table, multi-intent rule.
- `scripts/validate_dataset.py` — dataset checks (Python standard library only).
- `tests/test_validator.py` — unit tests for the validator using corrupted temporary copies of the dataset.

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
