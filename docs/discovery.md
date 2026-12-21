# Discovery note: NDR rescue pilot at Dellivery

*Forward deployed engineer, 5-day placement. Sources: client brief (Ritu Malhotra), kick-off call (Ritu, Karan, Fatima), TMS sandbox docs, 2,000 NDR events, 300 sample conversations.*

## Users
| User | What they need from us |
|---|---|
| **COD customer** whose first delivery failed | A quick message in their own language (English, Hindi script, Hinglish, Tamil) that fixes the problem in one or two replies. No spam, no pressure, a way to say STOP. |
| **NDR desk** (Fatima's 40-person team, Gurugram) | One screen with every conversation, filters, the ability to jump in, and a clear queue of what needs a human. |
| **Ops head** (Ritu) | Rescued %, RTO rate, time to resolve, and ₹ cost per rescued shipment (Finance asks above ₹10). |
| **TMS team** (Karan) | A client that doesn't hammer a fragile legacy system and never double-books a courier. |
| **Brands / Legal** | No discount or refund promises, no customer phone numbers or addresses sent to third-party AI, opt-out honoured for good. |

## Today's process
1. The courier marks an NDR (attempt failed). It lands in the TMS NDR feed (paginated). The webhook exists but drops events.
2. The desk works a spreadsheet and phones customers. They reach about **35%**, often after the shipment has already been marked for return.
3. Outcomes go back into the TMS by hand. Each failed rescue becomes an RTO costing the brand **₹150 to 200** in two-way freight. Pilot brands run at **31% RTO**.

What the data shows (2,000 NDRs): all COD. Customer not reachable 38%, address issue 23% (pincode mismatch is the biggest sub-cause), future delivery requested 14%, refused 13%, cash not ready 12%. Language preference: Hindi 34%, English 23%, Tamil 13%, unknown 31%.

## What we are building (scope)
- **Ingestion**: poll the NDR feed every minute (source of truth) and accept the webhook as a fast path. Dedupe on `ndr_id`.
- **Agent** on a WhatsApp-style web chat. It opens with a message specific to the failure reason, in the customer's preferred language, and switches to whatever language they reply in. It collects one structured outcome:
  - a new re-attempt slot (today to +3 days IST, no Sundays, morning/afternoon/evening);
  - a corrected address (house number, landmark, pincode checked for format and serviceability first);
  - a switch to prepaid (the TMS sends the payment link);
  - or a confirmed return (RTO).

  It **confirms every detail back before writing**.
- **Write-back** with an intent-derived Idempotency-Key, a local ledger, and read-back when a response is lost. Every event goes on a per-shipment timeline.
- **Ops console**: live list, filters, transcript, timeline, write-back ledger, human takeover and hand-back, metrics.
- **Guardrails**: STOP wins over everything (opt-out endpoint, then silence forever). Abuse gets a polite close with the ops contact. Discount or refund demands are refused with the real options. Off-topic messages are steered back. One reminder, then hand-off to the desk.

## Not in scope (this week)
Real WhatsApp Business API onboarding (template approval takes days; the web chat has the same shape). Outbound voice. Payments (the TMS owns the link). Changing a slot after it's booked (goes to the desk, to protect couriers). Prepaid NDRs (the data is 100% COD). Brand-specific copy beyond config.

## Success metrics
| Metric | Definition | Baseline | Pilot target (4 weeks) |
|---|---|---|---|
| **RTO rate** (pilot brands) | RTOs ÷ shipped COD | 31% | **< 24%** |
| **Re-attempt success** | delivered on the booked re-attempt ÷ re-attempts we booked | n/a | **> 70%** |
| **Median time to resolve** | NDR event → confirmed outcome | hours to days | **< 2 h** |
| Contact rate | customers messaged within 30 min of the NDR | ~35% reached by phone | > 95% messaged |
| Rescued % | conversations ending in re-attempt, address fix or prepaid ÷ contacted | n/a | tracked daily |
| Cost per rescued shipment | messaging + LLM ₹ ÷ rescued | n/a | **< ₹10** |
| Guardrail incidents | double-booked re-attempts, messages after STOP, promises made | n/a | **0** |

Week 1 is about instrumenting these; the re-attempt success rate needs delivery outcomes from the TMS 1 to 3 days later.

## Risks and what we do about them
| Risk | Mitigation |
|---|---|
| Retried write double-books a courier (has happened before) | Idempotency-Key from (NDR, action, payload). Local ledger blocks a second re-attempt per NDR. On lost responses: retry with the same key, then read the shipment back. Tested against a mock that loses 20% of write responses: **0 double bookings in 300 runs**. |
| TMS rate limit (30/min) and 500s | Per-key token bucket, Retry-After honoured, exponential backoff with jitter. Polling is incremental. |
| Wrong understanding (date, slot, pincode) leads to a wrong reschedule | Nothing is written until the customer confirms the exact day and date, slot, address and pincode back. Pincode is format-checked and serviceability-checked before the write. |
| PII leaking to AI vendors (Legal) | Understanding is rule-based and local. The optional LLM fallback only sees masked text (phones, pincodes, house numbers, names, address lines replaced). Replies are templates, never LLM-generated. |
| Promises of discounts or refunds (a brand once billed us) | Replies come only from vetted templates in 4 languages. A test asserts no template mentions discount or refund outside the refusal message. |
| Spamming customers | One reminder only. STOP calls the TMS opt-out endpoint and silences that shipment for good (`OPT_OUT_SCOPE=phone` extends it to every future NDR for the number). |
| "Not ordered" fights | Confirm once, then mark RTO. Don't argue (Ritu's rule). |
| Webhook drops events | Poll anyway; webhook is only a fast path. |
