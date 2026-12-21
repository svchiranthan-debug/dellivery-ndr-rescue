# Walkthrough prep

## 1. Role-play: explaining a wrong reschedule to Ritu (Dellivery ops head)

> **Ritu:** A courier went to a customer on Wednesday morning. The customer says they asked for Thursday. Your bot got it wrong.

**What I'd say, in order:**

1. **Own it, give the facts.** "You're right, that one's on us. Shipment DLV… was booked for Wed 23 Dec, morning. Here's the full timeline from the console: the NDR came in at 10:57. The customer replied 'parso subah' at 11:04. The bot read 'parso' as day-after-tomorrow and showed back *'re-delivery on Wednesday, 23 Dec, morning, is that correct?'*, and the customer replied 'haan' at 11:05. Then the write-back went to the TMS once, with key …c0317."
2. **Customer impact first.** "The desk has already called the customer, and the re-attempt is moved to Thursday by hand. Fatima's team did that at 2:10."
3. **Root cause, honestly.** "The confirmation showed the date, but the customer meant the Thursday after a holiday. Or they said yes without reading. Either way, our confirmation wasn't strong enough to catch it."
4. **Fix and prevention.** "Three changes:
   - Confirmations now show the weekday *and* the date in the customer's language.
   - When the customer replies 'yes' to a confirmation within 2 seconds, we ask once more.
   - Every booked re-attempt gets an automatic message the evening before ('Your delivery is tomorrow morning. Reply CHANGE if that's wrong'), which turns a failed attempt into a fixable one."
5. **How we'll know.** "I'm adding a 'wrong slot' tag that the desk can set. We report wrong-slot rate weekly next to re-attempt success; the target is under 1% of bookings."
6. **What didn't happen.** "It wasn't booked twice, and the courier wasn't penalised for a double run. The idempotency key and the one-re-attempt-per-NDR rule held."

## 2. Scoping trade-offs I made
| Decision | Why | Cost |
|---|---|---|
| **Templated replies, rules first, LLM only as a masked fallback** | Legal (no PII to AI vendors), brands (no invented promises), cost (₹0 per message), and it's testable: 300/300 on the gold set. | Less natural phrasing, and rules need extending for new phrasings. The LLM fallback and an eval set guard that. |
| **Web chat instead of real WhatsApp** | WhatsApp template approval takes days. The web chat has the same message shape, so swapping the channel is one adapter. | No real delivery receipts or read ticks this week. |
| **Confirm before every write** | A wrong write costs a courier run and trust. One extra message is cheap. | One extra turn per rescue. |
| **One re-attempt per NDR from the bot; changes go to the desk** | "Never double-book" was the TMS team's #1 ask. | Some customers who change their mind need a human. |
| **Poll as the source of truth, webhook as a fast path** | Karan said the webhook drops events. | Up to 1 minute of latency on dropped webhooks. |
| **Voice call in the browser (Web Speech API) instead of a telephony provider** | ₹0, no account or number approval, works in Chrome today in hi-IN / ta-IN / en-IN, and runs through the same agent and write-back, so nothing new can double-book. | Not a real phone call yet. In production the same flow plugs into Exotel or Twilio with server-side speech-to-text; the agent and the confirm-then-write rule stay the same. |
| **SQLite** | One process, zero ops for a 5-day pilot. | Swap to Postgres before multi-instance. The DB layer is a single module. |
| **Opt-out per shipment by default, phone-level as a switch** | The TMS owns the opt-out flag per shipment. The sandbox reuses phone numbers across test NDRs, so phone-level would silence unrelated shipments in testing. | In production I'd flip `OPT_OUT_SCOPE=phone` after Legal confirms, so a customer who says STOP never hears from us on any order. |

## 3. What I'd measure in week 1 of a real rollout
- **Funnel per reason and language:** NDRs → messaged within 30 min → replied → outcome confirmed → TMS write OK → *delivered on re-attempt*. Each drop-off is a different fix.
- **Re-attempt success** (needs TMS delivery status 1 to 3 days later) vs. the desk's baseline.
- **RTO rate on pilot brands vs. a holdout** (e.g. 20% of NDRs left to the desk) so the improvement is causal, not seasonal.
- **Median and p90 time to resolve.**
- **Guardrail counters**, which must be zero: double re-attempts, messages after STOP, promise phrases in any outbound message, PII in prompts (sampled audit).
- **Unhandled-message rate:** messages that hit "clarify" or the LLM fallback, by language. This is the backlog for improving understanding.
- **Voice ladder:** of customers silent after the reminder, how many answer the call and how many of those are rescued. If calls rescue less than the desk, call less.
- **₹ saved vs. risk score:** does the RTO risk score actually rank? Compare the RTO rate in the top and bottom risk deciles.
- **Desk load:** hand-offs per 100 NDRs, takeover rate, and time the desk spends per hand-off.
- **Cost:** ₹ per contacted and ₹ per rescued (messaging + LLM). Target < ₹10.
- **TMS health:** 5xx rate, 429s, retries per write, writes resolved by read-back.
