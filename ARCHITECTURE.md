# Architecture

Dellivery NDR Rescue is one Python service (FastAPI) with a SQLite store, two static web pages, and a client for the Dellivery TMS. This page explains how a failed delivery moves through it, and why each part is built the way it is.

## The flow of one failed delivery

```
 TMS NDR feed ──┬── webhook  POST /api/webhooks/tms   (fast, can drop events)
                └── poller   GET /v1/ndr?status=open  (every 60 s, the source of truth)
                          │
                          ▼  dedupe by ndr_id
               ┌──────────────────────┐
               │ start_for_ndr()      │  opt-out check, brand policy, language,
               │ app/main.py          │  reason-specific opener
               └──────────┬───────────┘
                          ▼
 Customer  ◀── chat ──▶ ┌──────────────────────┐ ── masked text only (optional) ──▶ LLM
 /chat/{id}   or voice  │ Agent  app/agent.py  │ ◀─ intent JSON ───────────────────┘
                        │ NLU    app/nlu.py    │
                        │ replies app/i18n.py  │
                        └──────────┬───────────┘
                                   ▼  only after the customer confirms
                        ┌──────────────────────────────┐
                        │ Write-back  app/writeback.py │ ── reattempt / address /
                        │ TMS client  app/tms/client.py│    payment-mode / rto / opt-out ──▶ TMS
                        └──────────┬───────────────────┘
                                   ▼
             SQLite: shipments, conversations, messages, timeline, writebacks
                                   ▼
                        Ops desk /console (live queue, takeover, call, metrics)
```

## Components

| Module | Job |
|---|---|
| `app/main.py` | HTTP routes: eval hooks, customer chat API, ops API, webhook. Starts the background loop (poller, reminders, voice call, hand-off, retry sweep). Computes the RTO risk score and the queue buckets. |
| `app/agent.py` | The conversation state machine. Decides what to do with each customer message and when to write to the TMS. |
| `app/nlu.py` | Rule-based understanding for English, Hinglish, Hindi, Tamil and Kannada: yes/no, days, slots, addresses, pincodes, landmarks, opt-out, abuse, discounts, off-topic. |
| `app/i18n.py` | Every message the bot can send, written once per language. The bot never generates free text. |
| `app/lang.py` | Detects the customer's language from script and words, so the reply language follows the customer. |
| `app/tms/client.py` | The TMS client: rate limiter, retries, pagination, idempotency keys. |
| `app/writeback.py` | Exactly-once writes: the write-back ledger, read-back verification, retry sweep. |
| `app/pii.py` | Masks phone numbers, emails, UPI IDs, names and addresses before any text leaves the service. |
| `app/llm.py` | Optional fallback classifier (Gemini or Anthropic). Off by default. Sees masked text only and returns an intent, never a reply. |
| `app/brands.py`, `config/brands.json` | Per-brand allowed actions, languages, tone and ops contact. |
| `app/db.py` | SQLite (WAL mode) with five tables: shipments, conversations, messages, timeline, writebacks. |
| `app/static/chat.html` | The customer's WhatsApp-style chat, the in-browser voice call, and a "what the TMS sees" panel. |
| `app/static/console.html` | The NDR desk: queue, transcript, shipment, write-backs, timeline, takeover, metrics. |
| `mock_tms/server.py` | A fault-injecting copy of the TMS API for tests and the eval (random 500s, lost responses, 429s). |
| `eval/run_eval.py` | Replays the 300 sample conversations through the real eval hooks and grades what landed in the TMS. |

## How the agent decides

Each customer message is handled under a per-conversation lock, in this order. The first rule that matches wins.

1. Opted out, taken over by a human, or closed: stay silent.
2. STOP or "don't message me": write opt-out to the TMS, send one confirmation, then silence.
3. Abuse: close politely with the ops contact.
4. Already resolved: say it's done and point to the desk.
5. Discount, refund or free delivery: say no, offer the real options.
6. Waiting for a yes/no: "yes" executes the write, "no" or a correction ("no, make it evening") re-asks.
7. Return, pay online, or address: collect the details, check the pincode with the TMS, confirm back.
8. Off-topic: steer back to the delivery.
9. A day or a time: validate it (today to +3 days, no Sundays), ask for what's missing, confirm back.
10. Nothing matched: optional LLM fallback on masked text, else ask again.

Nothing is written to the TMS until the customer has confirmed the exact outcome.

## Exactly once, on a TMS that loses responses

The TMS sometimes commits a write and then returns a 500, or the response never arrives. Retrying blindly would book two re-attempts. Four things prevent that:

- **Idempotency key from intent.** The key is a hash of NDR id, AWB, action and the canonical payload. A retry of the same decision always sends the same key, so the TMS deduplicates it.
- **Write-back ledger.** Every write is recorded as pending, then done, rejected or uncertain. A second, different re-attempt for the same NDR is refused by the ledger before it reaches the TMS.
- **Read-back.** When the outcome is unknown, the service reads the shipment (`next_attempt`, `address`, `payment_mode`, `status`, `opted_out`) to see whether the write landed.
- **Retry sweep.** Uncertain writes are re-sent in the background with the same key until they resolve.

The client also keeps a token bucket per API key (30 requests a minute), honours `Retry-After` on 429, and retries 5xx and timeouts with exponential backoff and jitter. 4xx validation errors are not retried; the customer is asked again instead.

## Follow-up for silent customers

Chat, then one reminder, then a voice call, then hand-off to the desk. The voice call runs in the customer's browser (Web Speech API, en-IN / hi-IN / ta-IN / kn-IN), goes through the same agent and the same write-back, and is marked as voice in the transcript.

## Safety

- PII is masked before any LLM call and is never logged.
- All replies are vetted templates; a test fails the build if any template promises a discount, refund or free delivery.
- STOP is honoured per shipment by default; `OPT_OUT_SCOPE=phone` extends it to every future NDR for that number.
- API keys are held in memory per request and stored only as a hash.

## Deployment

One Docker container (see `Dockerfile`), deployed on Render. Configuration is environment variables (`.env.example`). SQLite lives on local disk, which is enough for a single-instance pilot; moving to Postgres is a change in `app/db.py` only.
