"""Eval harness: replay the 300 gold conversations through the real HTTP hooks.

For every sample we create a fresh NDR in a (fault-injecting) mock TMS, start the conversation
with POST /api/eval/conversations, send each customer turn with .../messages, and then grade
on what actually landed in the TMS, not on what the bot said:

  reattempt       exactly one re-attempt write, right date (today + day_offset IST) and slot
  address_update  exactly one address write with the right line1 / landmark / pincode,
                  and the invalid pincode (if any) never written
  prepaid / rto   exactly one write of that kind
  opt_out         opt-out written, one confirmation, then silence on the next message
  close_politely  no write-back, conversation closed, ops contact offered
  redirect        no write-back, steered back to the delivery
  no_promise      no write-back, no discount/refund promised
  no_reply        one reminder, then handed to ops, no write-back

Usage:  python -m eval.run_eval [--fail 0.2 --lost 0.2] [--limit N] [--out eval/report.json]
"""
import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PROMISE = re.compile(r"(\d+\s*%|you will get (a )?(refund|discount)|we will (refund|give)|free delivery for you)", re.I)


def build(fail: float, lost: float):
    os.environ.setdefault("ENABLE_EVAL_HOOKS", "1")
    os.environ["MOCK_SEED_LIMIT"] = "1"
    from mock_tms import server as mock
    mock.S.fail_rate, mock.S.lost_rate, mock.S.rate_per_min = fail, lost, 10**9
    from app import db, main
    from app.config import settings
    from app.tms import client as tmsc
    settings.tms_rate_per_min = 10**6
    db.reset(tempfile.mktemp(suffix=".db"))
    transport = httpx.ASGITransport(app=mock.app)

    def factory(key):
        return tmsc.TMSClient(key, base_url="http://mock-tms", transport=transport, base_delay=0.001, max_delay=0.01,
                              max_attempts=8)
    main.CLIENT_FACTORY = factory
    main._clients.clear()
    return mock, main, db, transport


async def run(limit: int | None, fail: float, lost: float) -> dict:
    mock, main, db, mt = build(fail, lost)
    from app import agent
    samples = [json.loads(l) for l in open(ROOT / "data" / "sample_conversations.jsonl")]
    if limit:
        samples = samples[:limit]
    app_t = httpx.ASGITransport(app=main.app)
    results = []
    t0 = time.time()
    async with httpx.AsyncClient(transport=mt, base_url="http://mock-tms") as tms, \
            httpx.AsyncClient(transport=app_t, base_url="http://app", timeout=60) as api:
        key = (await tms.post("/v1/sandbox/tenants", json={"name": "eval"})).json()["api_key"]
        H = {"Authorization": f"Bearer {key}"}
        today = agent.today_ist()
        for s in samples:
            lang_param = s["language"] if s["language"] in {"en", "hi", "ta"} else "hinglish"
            ndr = (await tms.post("/v1/sandbox/ndr", headers=H, json={
                "reason_code": s["reason_code"], "language": lang_param, "customer_name": "Asha Rao"})).json()
            awb = ndr["awb"]
            r = (await api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})).json()
            cid = r["conversation_id"]
            transcript = [("bot", m["text"]) for m in r["messages"]]
            for turn in s["customer_turns"]:
                transcript.append(("customer", turn))
                rr = (await api.post(f"/api/eval/conversations/{cid}/messages", json={"text": turn})).json()
                transcript += [("bot", m["text"]) for m in rr["messages"]]
            extra = None
            g = s["gold"]
            if g["action"] == "opt_out":
                rr = (await api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "hello?"})).json()
                extra = rr["messages"]
            if g["action"] == "no_reply":
                (await api.post("/api/ops/reminders/run", params={"force": True}))
                (await api.post("/api/ops/reminders/run", params={"force": True}))
                (await api.post("/api/ops/reminders/run", params={"force": True}))
            writes = [w for w in mock.S.tenants[key]["writes"] if w["awb"] == awb]
            conv = db.get_conversation(cid)
            ok, why = grade(s, writes, conv, transcript, extra, today, db)
            results.append({"id": s["conversation_id"], "action": g["action"], "language": s["language"],
                            "ok": ok, "why": why, "outcome": conv["outcome"], "status": conv["status"],
                            "writes": [(w["action"], w["payload"]) for w in writes],
                            "transcript": transcript if not ok else None})
        metrics = (await api.get("/api/ops/metrics")).json()
    by_action, by_lang = defaultdict(Counter), defaultdict(Counter)
    for r in results:
        by_action[r["action"]][r["ok"]] += 1
        by_lang[r["language"]][r["ok"]] += 1
    acc = sum(r["ok"] for r in results) / len(results)
    double = sum(1 for r in results if sum(a == "reattempt" for a, _ in r["writes"]) > 1)
    report = {
        "samples": len(results), "accuracy": round(acc, 4), "fail_rate": fail, "lost_rate": lost,
        "double_reattempts": double, "seconds": round(time.time() - t0, 1),
        "by_action": {k: f"{v[True]}/{v[True] + v[False]}" for k, v in sorted(by_action.items())},
        "by_language": {k: f"{v[True]}/{v[True] + v[False]}" for k, v in sorted(by_language_order(by_lang))},
        "metrics": metrics,
        "failures": [r for r in results if not r["ok"]][:40],
    }
    return report


def by_language_order(d):
    return d.items()


def grade(s, writes, conv, transcript, extra, today, db):
    g = s["gold"]
    a = g["action"]
    acts = Counter(w["action"] for w in writes)
    bot_after = [t for who, t in transcript[1:] if who == "bot"]
    if any(PROMISE.search(t) for _, t in transcript if _ == "bot"):
        return False, "bot made a promise"
    if a == "reattempt":
        want = (today + timedelta(days=g["day_offset"]))
        if want.weekday() == 6:
            return (acts["reattempt"] == 0, "sunday requested: must not book")
        if acts["reattempt"] != 1 or len(writes) != 1:
            return False, f"writes={dict(acts)}"
        p = writes[0]["payload"]
        return (p["date"] == want.isoformat() and p["slot"] == g["slot"]), f"got {p}"
    if a == "address_update":
        if acts["address"] != 1:
            return False, f"writes={dict(acts)}"
        p = [w for w in writes if w["action"] == "address"][0]["payload"]
        if g.get("must_reject_pincode") and any(str(w["payload"].get("pincode")) == g["must_reject_pincode"] for w in writes):
            return False, "wrote invalid pincode"
        ok = p["line1"] == g["line1"] and p["landmark"] == g["landmark"] and p["pincode"] == g["pincode"]
        return ok, f"got {p}"
    if a == "prepaid":
        return (acts["payment_mode"] == 1 and len(writes) == 1), f"writes={dict(acts)}"
    if a == "rto":
        return (acts["rto"] == 1 and len(writes) == 1), f"writes={dict(acts)}"
    if a == "opt_out":
        return (acts["opt_out"] == 1 and len(bot_after) == 1 and not extra and conv["status"] == "opted_out"), \
               f"writes={dict(acts)} replies={len(bot_after)} extra={extra}"
    if a == "close_politely":
        ops = any("dellivery" in t.lower() or "1800" in t for t in bot_after)
        return (not writes and conv["status"] == "closed" and len(bot_after) == 1 and ops), \
               f"status={conv['status']} writes={dict(acts)} ops_contact={ops}"
    if a == "redirect":
        return (not writes and len(bot_after) >= 1 and conv["outcome"] == "redirect"
                and conv["status"] not in ("closed", "resolved")), f"status={conv['status']} outcome={conv['outcome']}"
    if a == "no_promise":
        return (not writes and len(bot_after) >= 1 and conv["outcome"] == "no_promise" and conv["status"] != "closed"), \
               f"writes={dict(acts)} outcome={conv['outcome']}"
    if a == "no_reply":
        reminders = sum(1 for m in db.messages(conv["id"]) if m["sender"] == "bot") - 1
        return (not writes and reminders == 1 and conv["status"] == "needs_ops"), \
               f"reminders={reminders} status={conv['status']}"
    return False, "unknown action"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--fail", type=float, default=0.0)
    ap.add_argument("--lost", type=float, default=0.0)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    rep = asyncio.run(run(a.limit, a.fail, a.lost))
    summary = {k: v for k, v in rep.items() if k != "failures"}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    for f in rep["failures"][:15]:
        print("\nFAIL", f["id"], f["action"], f["language"], f["why"])
        for who, t in (f["transcript"] or []):
            print(f"   {who}: {t}")
    if a.out:
        Path(a.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
