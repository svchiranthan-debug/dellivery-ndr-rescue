# Dellivery NDR Rescue

An AI agent that reaches cash-on-delivery customers within minutes of a failed delivery, on a WhatsApp-style chat, in **English, Hindi, Hinglish, Tamil or Kannada**. It fixes what can be fixed (a new slot, a corrected address, paying online), confirms it back, and writes the outcome to the TMS **exactly once**, even when the TMS fails or loses responses. The NDR desk watches everything live and can take over any chat.

**Results on the 300 gold conversations, replayed end to end through the eval hooks:**

| Run | Outcome accuracy | Double-booked re-attempts |
|---|---|---|
| Clean TMS | **300 / 300** | 0 |
| TMS with 20% random 500s **and** 20% lost write responses | **300 / 300** | **0** |

By outcome: re-attempt 97/97, address 55/55, prepaid 31/31, RTO 26/26, no-reply 21/21, abuse 20/20, redirect 18/18, no-promise 17/17, opt-out 15/15. By language: en 94/94, hi 69/69, hinglish 88/88, ta 49/49. Cost per rescued shipment in the eval: **₹0.57** (messaging assumption ₹0.35 per conversation, ₹0 LLM).

```
                 webhook (fast path, drops events)
 TMS NDR feed ──┬───────────────────────────────┐
  (paginated)   └── poller every 60s (truth) ───┤
                                                ▼
                                   ┌────────────────────────┐   masked text only (optional)
                                   │  Agent orchestrator    │ ─────────────────────────────▶ LLM fallback
                                   │  rules NLU (4 langs)   │ ◀──── intent JSON ──────────┘
 Customer ◀── web chat ──────────▶ │  guardrails, confirm   │
 (WhatsApp-style)                  │  templated replies     │
                                   └──────────┬─────────────┘
                                              │ confirmed outcome
                                              ▼
                        ┌──────────────────────────────────────────┐
                        │ Write-back: Idempotency-Key from intent, │──▶ TMS  reattempt / address /
                        │ ledger, retry+backoff, 30/min bucket,    │       payment-mode / rto / opt-out
                        │ read-back when a response is lost        │
                        └──────────┬───────────────────────────────┘
                                   ▼
                     SQLite: shipments · conversations · messages · timeline · write-back ledger
                                   ▼
                        Ops desk: risk-sorted queue, transcript, timeline, takeover,
                        call customer, metrics (net ₹ saved, rescued %, TTR, ₹/rescue)
```

## What's in the box

| Requirement | Where | Notes |
|---|---|---|
| **M1** discovery note | [`docs/discovery.md`](docs/discovery.md) | Users, today's process, metrics, scope / non-scope, risks |
| **M2** TMS integration | [`app/tms/client.py`](app/tms/client.py), [`app/writeback.py`](app/writeback.py) | Per-key token bucket (30/min), Retry-After, exponential backoff with jitter on 5xx/timeouts, paginated NDR iterator, intent-derived Idempotency-Key reused on every retry, 409 = already applied, read-back when the outcome is unknown, ledger blocks a 2nd re-attempt per NDR |
| **M3** conversation agent | [`app/agent.py`](app/agent.py), [`app/nlu.py`](app/nlu.py), [`app/i18n.py`](app/i18n.py) | Reason-specific openers, replies in the customer's language and script, collects a structured outcome, **confirms back before writing**, corrections mid-confirmation ("No, make it evening"), one reminder then hand-off, polite close on refusal or abuse |
| **M4** write-back and timeline | [`app/writeback.py`](app/writeback.py), `timeline` table | Re-attempt scheduled / address updated / prepaid / RTO confirmed / opt-out; every event on a per-shipment timeline |
| **M5** ops console | `/console` ([`app/static/console.html`](app/static/console.html)) | Live list with filters (status, reason, language, outcome, search), transcript, shipment, write-back ledger, timeline, take over / hand back, reply as ops, metrics |
| **M6** safety | [`app/pii.py`](app/pii.py), templates | PII masked before any LLM call and never logged; replies are vetted templates (no discounts, refunds or free delivery, enforced by a test); STOP calls the opt-out endpoint and silences the shipment for good (`OPT_OUT_SCOPE=phone` extends it to every future NDR for that number) |
| **G1** eval harness and ₹ per rescue | [`eval/run_eval.py`](eval/run_eval.py) | Replays the 300 samples through the real hooks against a fault-injecting TMS and grades on **what landed in the TMS** |
| **G2** per-brand config | [`config/brands.json`](config/brands.json), [`app/brands.py`](app/brands.py) | Allowed actions, languages, tone, ops contact per brand |
| Bonus: voice call fallback | [`app/static/chat.html`](app/static/chat.html), `agent.due_reminders` | If a customer ignores the chat and the reminder, the agent **calls them**. The call runs in the browser at ₹0 (Web Speech API: hears and speaks Hindi, Tamil and Indian English), goes through the *same* agent, confirmation step and exactly-once write-back, and is marked `voice` in the transcript. Unanswered calls go to the desk. The desk can also ring any customer with one click |
| Bonus | | Pincode serviceability check before writing; replies in Tamil and Hindi script |
| Extra: Kannada | [`app/i18n.py`](app/i18n.py), [`app/nlu.py`](app/nlu.py) | Full Kannada script support (all flows, voice in kn-IN), switched on per brand in `config/brands.json`. Kannada isn't in the graded set; it's there because Bengaluru is one of the largest COD markets, and it shows a new language is a config + templates change |
| Extra: ₹ saved and RTO risk | `/api/ops/metrics`, `rto_risk()` in [`app/main.py`](app/main.py) | The desk's headline is **net ₹ saved** (avoided RTOs × ₹175 minus messaging cost). Every open chat gets an RTO risk score (reason, attempt number, COD value, silence) and the queue can sort riskiest first, so the desk calls the parcels most likely to come back |

**Follow-up ladder for a silent customer:** chat → one reminder → voice call → hand-off to the desk (with the reason). Nothing is ever written to the TMS without the customer confirming.

| Ops desk | Customer chat | Voice call |
|---|---|---|
| ![Ops desk](docs/screens/ops-desk.png) | ![Customer chat](docs/screens/customer-chat.png) | ![Voice call](docs/screens/voice-call.png) |

## Test hooks (exactly as specified)

Enabled when `ENABLE_EVAL_HOOKS=1` (default on):

```
POST /api/eval/conversations              {"awb", "tms_api_key"}  -> {"conversation_id", "messages": [{"text"}]}
POST /api/eval/conversations/{id}/messages {"text"}               -> {"messages": [{"text"}]}  (after any TMS write-back)
```

The start hook reads the NDR from the TMS with the key it's given (`GET /v1/ndr?awb=`). That key is held in memory only; the database stores a hash reference.

## How the agent decides (per customer message)

1. **Opted out, human takeover, or closed**: say nothing.
2. **STOP** (and "stop bhejna band karo", "unsubscribe", …): call the opt-out endpoint, confirm once, stay silent forever. Note that "stop wasting my time, idiots" is abuse, not opt-out.
3. **Abuse**: one polite close with the ops contact, no write-back.
4. **Discount / refund / free-delivery demand**: refuse, and offer a re-attempt or a return. Never promise.
5. **Awaiting confirmation**: yes = write-back; no = ask again; a new detail = re-confirm.
6. **Intents**: return / prepaid / address (pincode format check, then serviceability via `GET /v1/pincodes/{pin}`, then house number, then landmark) / day + slot (today to +3 days IST, no Sunday, slot not already past).
7. **Off-topic** ("who won the match?"): steer back to the delivery.
8. Anything the rules can't place goes to an **optional LLM fallback** (Gemini or Claude) that sees **masked** text and only returns an intent. It never writes the reply.

Understanding runs locally (rules for 4 languages and scripts): Devanagari, Tamil script, and Roman Hinglish detection; relative days (kal, parso, कल, परसों, நாளை, நாளை மறுநாள்), weekdays, explicit dates, clock times ("5 baje", "6pm"), slots in every language; address parsing for line1, landmark ("near X", "X ke paas", "X के पास", "X அருகில்", "landmark X") and pincode with invalid-pincode detection.

## Run it

```bash
pip install -r requirements-dev.txt

# tests (30 unit and end-to-end tests, including lost-response idempotency)
pytest -q

# eval harness on the 300 samples, clean and under faults
python -m eval.run_eval
python -m eval.run_eval --fail 0.2 --lost 0.2 --out eval/report_faults.json
```

**Against the real sandbox:**

```bash
curl -X POST https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"me"}'
export TMS_API_KEY=...  ENABLE_POLLER=1
uvicorn app.main:app --port 8000
# console: http://localhost:8000/console     demo chat: http://localhost:8000/chat
```

**Fully offline, with the bundled mock TMS** (it misbehaves on purpose):

```bash
MOCK_SEED_LIMIT=20 MOCK_FAIL_RATE=0.15 MOCK_LOST_RATE=0.15 uvicorn mock_tms.server:app --port 8001 &
KEY=$(curl -s -X POST localhost:8001/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"demo"}' | python -c "import sys,json;print(json.load(sys.stdin)['api_key'])")
TMS_BASE_URL=http://localhost:8001 TMS_API_KEY=$KEY uvicorn app.main:app --port 8000
```

**Deploy:** `render.yaml` (Render free web service) or the `Dockerfile`. Set `TMS_API_KEY` in the dashboard. See [`.env.example`](.env.example) for all settings.

## Key engineering decisions
- **Idempotency is designed around intent, not requests.** The key is `hash(ndr_id, action, canonical payload)`, so a retry, a crash-restart or a duplicate webhook all produce the same key. The TMS dedupes on it, and our ledger refuses a second, *different* re-attempt for the same NDR.
- **Lost responses** (the tests' TMS "sometimes loses the response to a write that succeeded"): we retry with the same key, and a 409 counts as success. If retries run out, we `GET /v1/shipments/{awb}` and look for the change before deciding. Anything still unknown goes to the desk and to a background sweep that re-sends with the same key.
- **The bot can't promise what it shouldn't.** Customer-facing text comes only from templates in 4 languages, which keeps Legal and the brands safe and makes behaviour testable.
- **Confirm-then-write.** A wrong reschedule costs a courier run, so nothing is written until the customer has seen the exact weekday, date and slot (or the full address with pincode) and said yes.

## Repo map
```
app/            FastAPI app: agent, NLU, i18n templates, TMS client, write-back, PII masking, brand config, UI
mock_tms/       fault-injecting TMS built from the sandbox docs (500s, lost responses, 429s, pagination)
eval/           300-conversation harness graded on TMS state + reports
tests/          unit and end-to-end tests
docs/           discovery note, walkthrough prep, client brief, kick-off transcript
data/           pilot pack data (NDR events, sample conversations)
config/         per-brand configuration
```
