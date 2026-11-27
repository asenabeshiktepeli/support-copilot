# Ticket metrics report

**SIMULATED DATA, not real customer data. Findings reflect the generator's assumptions and demonstrate the reporting pipeline, not real performance.**

## Data

- Source: `data/tickets_sim.csv`, made by `scripts/generate_tickets.py` (seed 42).
- 400 tickets, created 2026-09-01 to 2026-10-31, channel email.
- Durations are business hours (Mon-Fri 09:00-18:00, no holidays). SLA targets for first response: urgent 1 h, high 4 h, normal 8 h.
- Overall SLA breach: 24.8% (99/400; 95% CI 20.8%-29.2%). Reopened: 28/400 (7.0%). CSAT answered: 136/400 (34.0%), mean 3.88.

## By priority

| Priority | n | Median first response (h) | SLA breach (95% CI) | Median resolution (h) |
|---|---|---|---|---|
| urgent (SLA 1 h) | 55 | 0.50 | 10.9% (6/55; 95% CI 5.1%-21.8%) | 9.42 |
| high (SLA 4 h) | 80 | 2.05 | 21.2% (17/80; 95% CI 13.7%-31.4%) | 19.61 |
| normal (SLA 8 h) | 265 | 5.27 | 28.7% (76/265; 95% CI 23.6%-34.4%) | 12.31 |

## By arrival window

| Arrival | n | SLA breach (95% CI) |
|---|---|---|
| business hours | 263 | 25.1% (66/263; 95% CI 20.2%-30.7%) |
| weekday off-hours | 97 | 27.8% (27/97; 95% CI 19.9%-37.5%) |
| weekend | 40 | 15.0% (6/40; 95% CI 7.1%-29.1%) |

Differences between windows are within the confidence intervals; the lower weekend rate (n=40) is likely sampling noise.

## SLA breach by intent

Intent rates are confounded by priority: priority is set from risk and needs_human, and each priority has a different SLA target and response speed. For example complaint_angry tickets are mostly urgent, so a low breach rate there reflects the priority mix, not the intent itself. Read this table together with the priority table.

Rows with n < 10 are marked **small n**: too few tickets to read a rate from.

| Intent | n | SLA breach (95% CI) | Note |
|---|---|---|---|
| shipping_delay | 36 | 41.7% (15/36; 95% CI 27.1%-57.8%) |  |
| cancel_order | 20 | 40.0% (8/20; 95% CI 21.9%-61.3%) |  |
| product_question | 29 | 37.9% (11/29; 95% CI 22.7%-56.0%) |  |
| address_change | 33 | 36.4% (12/33; 95% CI 22.2%-53.4%) |  |
| other | 23 | 34.8% (8/23; 95% CI 18.8%-55.1%) |  |
| payment_issue | 24 | 25.0% (6/24; 95% CI 12.0%-44.9%) |  |
| refund_request | 52 | 19.2% (10/52; 95% CI 10.8%-31.9%) |  |
| return_exchange | 32 | 18.8% (6/32; 95% CI 8.9%-35.3%) |  |
| order_status | 45 | 17.8% (8/45; 95% CI 9.3%-31.3%) |  |
| damaged_item | 34 | 17.6% (6/34; 95% CI 8.3%-33.5%) |  |
| discount_code | 53 | 15.1% (8/53; 95% CI 7.9%-27.1%) |  |
| complaint_angry | 19 | 5.3% (1/19; 95% CI 0.9%-24.6%) |  |

## What this report shows

- The pipeline turns a ticket log into business-hour durations, SLA breach rates with Wilson intervals, weekly trends and CSAT by response time. Charts: `frt_by_priority.png`, `sla_by_priority.png`, `sla_by_arrival.png`, `weekly.png`, `csat_by_frt.png`.
- In this simulated log, the breach rate is highest for normal (28.7%) and lowest for urgent (10.9%). This depends on the generator's assumed medians relative to each SLA target, so it is an artifact of the assumptions, not a finding. The intervals are wide; see the table before comparing groups.
- Breach rate by arrival window: business hours 25.1% (n=263); weekday off-hours 27.8% (n=97); weekend 15.0% (n=40). Off-hours tickets start their clock at the next opening time, so they are not penalized for the night.
- Mean CSAT by first response bucket: 0-1 h 4.40 (n=20); 1-4 h 4.19 (n=53); 4-8 h 3.72 (n=36); 8+ h 3.07 (n=27). The generator lowers CSAT as response time grows, so this pattern is built in.

## Limitations

- Synthetic data: every rate, duration and CSAT score comes from assumptions written in `scripts/generate_tickets.py`, not from measurements.
- Label mix (intent, risk, needs_human) is resampled from only 54 DEV emails, so intent and priority shares inherit that small base.
- Only 34.0% of tickets have a CSAT score; survey responders may not represent all customers (here they are chosen at random, which real surveys are not).
- 400 tickets over 9 weeks: per-intent and per-week numbers rest on few tickets, and the first and last weeks are partial.
- No public holidays, time zones, agent staffing or queue effects are modeled.
