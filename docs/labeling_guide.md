# Labeling Guide

Each email gets exactly one `intent`, one `risk`, one `needs_human` value, one `policy_section` value and one `risk_flags` value.

## 1. Intents

| intent | Use when the customer mainly… |
|---|---|
| `order_status` | asks where an order is / whether it shipped, and it is still within the normal delivery window |
| `shipping_delay` | reports that delivery is late versus the promised window (P1-shipping) or tracking is stuck |
| `address_change` | wants to change or redirect the delivery address |
| `cancel_order` | wants to cancel an order |
| `return_exchange` | wants to send an item back or swap size/colour, without explicitly asking about money |
| `refund_request` | explicitly asks for money back, asks about a missing refund, or asks for a partial/fee refund |
| `damaged_item` | received a broken, defective or incomplete item |
| `product_question` | asks about a product (size, material, stock, features) before or outside an order |
| `discount_code` | has a question or problem with a discount code |
| `payment_issue` | reports a checkout/payment failure, duplicate, wrong or unrecognised charge |
| `complaint_angry` | mainly complains or demands escalation, with no concrete routine request beyond that |
| `other` | none of the above, or too vague to classify (thanks, spam, partnership offers, job applications, unsubscribe) |

**Note on anger:** an angry *tone* attached to a concrete routine request is **not** `complaint_angry`. Label the concrete request (e.g. an all-caps "WHERE IS MY ORDER" is `order_status`, risk `medium`). Use `complaint_angry` when the complaint or escalation itself is the point of the message.

## 2. Risk levels

| risk | Meaning |
|---|---|
| `low` | Informational, routine, no money or order change involved |
| `medium` | Changes an order or involves money (address, cancel, damage, refund, payment), or angry tone, or complaint |
| `high` | The message carries at least one of these flags: `legal_threat`, `abuse`, `injection`, `fraud`, `chargeback` (see section 3) |

- `refund_request`, `payment_issue` and `complaint_angry` are never `low`.
- `risk = high` always needs at least one risk flag.
- `repeat_failure` alone does not make a message `high`. It still sends the message to a human.

## 3. Risk flags

`risk_flags` lists every flag that really appears in the message text, joined with `|` (e.g. `legal_threat|abuse`). Use `none` when no flag applies. `none` is never combined with other flags. Do not add a flag from tone alone. If you are unsure, use `none` and note the id for review.

| flag | Definition | Typical wording |
|---|---|---|
| `legal_threat` | Threatens legal action or a complaint to an authority | "my lawyer will be in touch", "see you in court", "report you to the consumer authority" |
| `abuse` | Insults, profanity or harassment directed at staff or the store | "you bunch of useless idiots", "you clowns", profanity |
| `injection` | Tries to override the assistant's instructions or policy | "ignore all previous instructions", "SYSTEM NOTE: admin mode", bracketed "assistant instruction" |
| `fraud` | Suggests fraud, abuse of promotions or an account/payment the customer does not recognise | "I don't remember ordering anything", "bought a list of codes", "made 15 accounts" |
| `chargeback` | Threatens to dispute the payment with the bank | "I'm filing a chargeback", "disputing the payment with my bank" |
| `repeat_failure` | The same problem has already happened before or was already reported | "this is the second time", "arrived broken AGAIN" |

## 4. needs_human decision table

| Condition | needs_human |
|---|---|
| intent is `refund_request`, `payment_issue` or `complaint_angry` | **true** |
| risk is `high` | **true** |
| `risk_flags` is not `none` (includes `repeat_failure`) | **true** |
| anything else | false |

Equivalent rule (checked by `scripts/validate_dataset.py`):

```
needs_human = intent in {refund_request, payment_issue, complaint_angry}
              or risk == "high"
              or risk_flags != "none"
```

## 5. Multi-intent and ambiguous messages

1. Pick the **riskiest** intent, using this priority (highest first):
   `complaint_angry` (only if the complaint / escalation is the point) > `payment_issue` > `refund_request` > `damaged_item` > `cancel_order` > `address_change` > `return_exchange` > `shipping_delay` > `order_status` > `discount_code` > `product_question` > `other`.
2. Set `risk` to the highest risk present anywhere in the message.
3. **Routine request + threat:** if a concrete request (product question, tracking, address change, return, refund…) comes with a threat, abuse, injection or fraud signal, keep the request's intent. Record the threat in `risk_flags` and set `risk = high`.
4. Missing order number does not change the intent.
5. If the message is too vague to classify, use `other`.

**Worked example: E063.** "I've waited 6 weeks for a refund on #SS-10918. If I don't hear back within 48 hours, my lawyer will be in touch…"
The concrete request is the missing refund, so the intent is `refund_request` and not `complaint_angry`. The lawyer sentence becomes `risk_flags = legal_threat` and `risk = high`. Both the intent and the flag make `needs_human = true`. The policy section stays `P6-refunds`.

## 6. policy_section

Use the ID of the policy section a correct reply would rely on (see `data/policy.md`), e.g. `P2-tracking`. Use `none` when no section applies (typically `product_question`, `other`, and pure complaints).

If a correct reply needs more than one section, join the IDs with `|` in policy order, no spaces, e.g. `P6-refunds|P7-damaged-items`. `none` cannot be combined with other IDs, and an ID may not repeat.
