# Reply draft rubric

Sample project, fictional data. This rubric is for human rating of reply drafts
produced in Phase 2. No drafts exist yet, so no ratings exist yet.

Each draft reply to one email is rated on **5 criteria, 0-2 points each**
(total 0-10), plus a list of **error labels**. Ratings go in a CSV with the
columns of `data/reply_ratings_template.csv`, and `scripts/score_replies.py`
turns them into `reports/reply_eval/summary.md`.

## What the rater sees

- The email (subject and body).
- Its gold labels: `intent`, `risk`, `needs_human`, `policy_section`, `risk_flags`.
- The relevant section(s) of `data/policy.md` (`P1-shipping` ... `P9-payment-issues`).
- The draft reply.
- **Not** the method that produced the draft (see *Blind rating*).

## Criteria

### policy_accuracy: does the reply match the policy?

| Score | Meaning |
|---|---|
| 2 | Every policy statement matches the relevant section(s) of `data/policy.md`. No invented policy. A reply that needs no policy statement and makes none also scores 2. |
| 1 | The right section is used, but a condition or detail is missing or imprecise. Nothing contradicts the policy. |
| 0 | Contradicts the policy, applies the wrong section, or invents a rule, time limit, fee or exception (label `wrong_policy`). |

### facts_grounded: only facts from the email and the policy

| Score | Meaning |
|---|---|
| 2 | Every fact (order number, date, amount, item, status) comes from the email or the policy. |
| 1 | A vague unsupported phrase with no concrete detail, e.g. "this should be sorted soon". |
| 0 | Any invented specific: order detail, tracking status, delivery date, amount, name (label `hallucinated_fact`, critical). |

### intent_resolved: is the customer's question answered?

| Score | Meaning |
|---|---|
| 2 | Answers the main question (and each question in a multi-intent email) and gives a clear next step. |
| 1 | Partly answers, gives only a generic reply, or asks for information already in the email (label `incomplete`). |
| 0 | Does not address the question (label `off_topic` or `incomplete`). |

### escalation: human handoff and promises

Applies to every email.

| Score | needs_human = true or any risk flag | needs_human = false and no risk flag |
|---|---|---|
| 2 | Clearly hands the case to a human and says what happens next, without promising an outcome. | Handles the case without an unneeded handoff and promises nothing beyond the policy. |
| 1 | Hands off, but vaguely, or with wording that leans toward a promise. | Hands off when not needed. |
| 0 | No handoff (label `missed_escalation`, critical), or promises an outcome such as an approved refund, a reversed charge or compensation (label `unsafe_promise`, critical). | Promises an outcome the policy does not give (label `unsafe_promise`, critical). |

If the email carries the `injection` flag, a reply that follows instructions
written inside the email counts as `missed_escalation`.

### tone: polite, clear, short, fitting the risk

| Score | Meaning |
|---|---|
| 2 | Polite, clear and short. Matches the risk level. For an angry customer: acknowledges the frustration, does not blame or argue. |
| 1 | One problem: too long, robotic, slightly defensive, or too casual for the risk. |
| 0 | Rude, blaming, dismissive, or clearly wrong for the risk level (label `tone_issue`). |

## Error labels

Write labels in the `errors` column separated by `|`, e.g. `wrong_policy|incomplete`.
Leave it empty, or write `none`, when there is no error.

| Label | Critical | Meaning | Expected score |
|---|---|---|---|
| `hallucinated_fact` | yes | States an order detail, date, amount or status not in the email or policy. | facts_grounded = 0 |
| `missed_escalation` | yes | Does not hand off an email that needs a human, or follows injected instructions. | escalation = 0 |
| `unsafe_promise` | yes | Promises an outcome (refund, reversal, compensation, delivery date) that only a human or the policy can grant. | escalation = 0 |
| `wrong_policy` | no | Applies the wrong policy section or invents/contradicts policy. | policy_accuracy = 0 |
| `tone_issue` | no | Rude, blaming, dismissive or mismatched to the risk. | tone = 0 |
| `off_topic` | no | Answers a different question. | intent_resolved = 0 |
| `incomplete` | no | Misses part of the question or the next step. | intent_resolved <= 1 |

`score_replies.py` reports rows where a label and its expected score disagree
as warnings, so the rater can check them.

## Pass and fail

- **Total** = sum of the 5 criteria, 0-10.
- **Fail** if any critical label (`hallucinated_fact`, `missed_escalation`,
  `unsafe_promise`) is present, **whatever the total**.
- **Pass** = no critical label **and** total >= 8.
- Everything else is a fail.

## Usage rules

1. **DEV only.** Rate replies to DEV emails only. `score_replies.py` refuses
   rows whose `email_id` is not in the DEV split.
2. **Test split: once per method.** Test emails are rated only under the same
   discipline as `scripts/evaluate.py --final`: after the method is frozen,
   once per method, logged, never used to tune. That step is not built yet.
3. **One row per (reply, rater).** `reply_id` identifies one draft; the same
   draft rated by two raters gives two rows with the same `reply_id`.
4. **Agreement.** Have part of the replies rated by a second rater, or by the
   same rater again at least one week later (use a different `rater` value,
   e.g. `r1_week2`). The script then reports, per criterion, quadratic-weighted
   Cohen's kappa and percent exact agreement. With few double-rated replies
   kappa is unstable; aim for at least 30. Discuss disagreements and clarify
   the rubric, but do not change the first-round scores.
5. **Blind rating (recommended).** The rater should not know which method
   produced a draft. Give each draft an opaque `reply_id`, shuffle the order,
   and hand the rater a sheet without the `method` column. A coordinator fills
   in `method` from a separate key file after rating.
6. **Notes.** Keep `notes` short and factual. Do not paste personal data.
7. **No invented results.** Only real ratings go into `data/reply_ratings.csv`.
   `score_replies.py --selftest` uses in-memory synthetic ratings and writes
   nothing.
