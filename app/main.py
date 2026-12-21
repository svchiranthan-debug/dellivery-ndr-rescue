"""HTTP surface: customer chat, ops console, TMS webhook + poller, reminders, eval hooks."""
import asyncio
import logging
import statistics
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, db, lang as langmod, writeback
from .config import settings
from .pii import mask_phone
from .tms.client import TMSClient, TMSError, create_tenant, key_ref

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("app")
STATIC = Path(__file__).parent / "static"

# TMS keys live only in memory; the DB stores a hashed reference.
_keys: dict[str, str] = {}
_clients: dict[str, TMSClient] = {}
CLIENT_FACTORY = TMSClient   # swapped for an in-process mock in tests and the eval harness


def client_for_key(key: str) -> TMSClient:
    ref = key_ref(key)
    _keys[ref] = key
    if ref not in _clients:
        _clients[ref] = CLIENT_FACTORY(key)
    return _clients[ref]


def client_for_ref(ref: Optional[str]) -> Optional[TMSClient]:
    if ref and ref in _keys:
        return client_for_key(_keys[ref])
    if settings.tms_api_key:
        return client_for_key(settings.tms_api_key)
    return None


def client_for_awb(awb: str) -> Optional[TMSClient]:
    r = db.one("SELECT tms_key_ref FROM conversations WHERE awb=? ORDER BY created_at DESC LIMIT 1", (awb,))
    return client_for_ref(r["tms_key_ref"] if r else None)


# ------------------------------------------------------------------ conversation lifecycle

async def start_for_ndr(ndr: dict, key: str, language: str | None = None) -> tuple[str, list[str]]:
    db.upsert_shipment(ndr)
    awb = ndr["awb"]
    db.timeline_add(awb, "ndr_received", {"reason": ndr.get("reason_code"), "attempt_no": ndr.get("attempt_no"),
                                          "remark": ndr.get("courier_remark")})
    cust = ndr.get("customer") or {}
    from . import brands
    language = brands.language_for(ndr.get("brand"), langmod.from_preferred(language or cust.get("preferred_language") or ndr.get("language")))
    cid = db.create_conversation(awb, ndr.get("ndr_id") or awb, language, key_ref(key))
    phone_blocked = settings.opt_out_scope == "phone" and db.phone_opted_out(cust.get("phone"))
    if phone_blocked or (db.get_shipment(awb) or {}).get("opted_out"):
        db.update_conversation(cid, status="opted_out", outcome="opt_out")
        db.timeline_add(awb, "not_contacted_opted_out", {}, cid)
        return cid, []
    return cid, agent.start(cid)


async def ingest_once(key: str) -> int:
    """Poll the paginated NDR feed (webhook drops events, so we always poll too)."""
    client = client_for_key(key)
    n = 0
    async for ndr in client.iter_ndrs("open"):
        if not ndr.get("awb"):
            continue
        ndr_id = ndr.get("ndr_id") or ndr["awb"]
        if db.one("SELECT 1 FROM conversations WHERE ndr_id=?", (ndr_id,)):
            continue
        await start_for_ndr(ndr, key)
        n += 1
    return n


async def _background():
    while True:
        try:
            for cid, kind in agent.due_reminders():
                if kind == "reminder":
                    agent.send_reminder(cid)
                elif kind == "call":
                    agent.ring(cid)
                else:
                    agent.hand_off(cid)
            await writeback.retry_uncertain(client_for_awb)
            if settings.enable_poller and settings.tms_api_key:
                now = asyncio.get_event_loop().time()
                if now - getattr(_background, "last_poll", 0) >= settings.poll_interval_s:
                    _background.last_poll = now
                    n = await ingest_once(settings.tms_api_key)
                    if n:
                        log.info("poller started %d conversations", n)
        except Exception as e:  # never let the loop die
            log.warning("background loop error: %s", type(e).__name__)
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.conn()
    task = asyncio.create_task(_background())
    yield
    task.cancel()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def ops_auth(authorization: Optional[str] = Header(None)):
    if settings.ops_token and authorization != f"Bearer {settings.ops_token}":
        raise HTTPException(401, "ops token required")


# ------------------------------------------------------------------ pages

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/console")


@app.get("/console", include_in_schema=False)
def console_page():
    return FileResponse(STATIC / "console.html")


@app.get("/chat", include_in_schema=False)
@app.get("/chat/{cid}", include_in_schema=False)
def chat_page(cid: Optional[str] = None):
    return FileResponse(STATIC / "chat.html")


@app.get("/healthz")
def healthz():
    return {"ok": True}


# ------------------------------------------------------------------ eval hooks (kept exactly as specified)

class EvalStart(BaseModel):
    awb: str
    tms_api_key: str


class TextIn(BaseModel):
    text: str
    channel: str = "chat"


@app.post("/api/eval/conversations")
async def eval_start(body: EvalStart):
    if not settings.enable_eval_hooks:
        raise HTTPException(404)
    client = client_for_key(body.tms_api_key)
    try:
        ndr = await client.get_ndr(body.awb)
    except TMSError as e:
        raise HTTPException(502, f"TMS error: {e}")
    if not ndr:
        raise HTTPException(404, "NDR not found for awb")
    cid, msgs = await start_for_ndr(ndr, body.tms_api_key)
    return {"conversation_id": cid, "messages": [{"text": m} for m in msgs]}


@app.post("/api/eval/conversations/{cid}/messages")
async def eval_message(cid: str, body: TextIn):
    if not settings.enable_eval_hooks:
        raise HTTPException(404)
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "conversation not found")
    replies = await agent.handle(cid, body.text, client_for_ref(conv["tms_key_ref"]))
    return {"messages": [{"text": m} for m in replies]}


# ------------------------------------------------------------------ customer channel (web chat)

@app.post("/api/chat/{cid}/messages")
async def chat_send(cid: str, body: TextIn):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404)
    channel = "voice" if body.channel == "voice" else "chat"
    replies = await agent.handle(cid, body.text[:1000], client_for_ref(conv["tms_key_ref"]), channel)
    conv = db.get_conversation(cid)
    return {"messages": [{"text": m} for m in replies], "status": conv["status"], "language": conv["language"]}


@app.post("/api/chat/{cid}/call/{event}")
def chat_call_event(cid: str, event: str):
    if event not in {"answer", "decline", "end", "missed"} or not db.get_conversation(cid):
        raise HTTPException(404)
    agent.call_event(cid, event)
    return {"ok": True}


@app.post("/api/ops/conversations/{cid}/call", dependencies=[Depends(ops_auth)])
def ops_call(cid: str):
    if not db.get_conversation(cid):
        raise HTTPException(404)
    if not agent.ring(cid, by="ops"):
        raise HTTPException(409, "Customer opted out or the chat is closed")
    return {"ok": True}


@app.get("/api/chat/{cid}")
def chat_get(cid: str):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404)
    ship = db.get_shipment(conv["awb"])
    items = ship.get("items") or []
    return {"conversation_id": cid, "brand": ship.get("brand"), "awb": conv["awb"], "status": conv["status"],
            "language": conv["language"], "call_state": conv.get("call_state") or "none",
            "customer": (ship.get("customer_name") or "").split(" ")[0],
            "item": items[0].get("name") if items and isinstance(items[0], dict) else None,
            "messages": db.messages(cid)}


# ------------------------------------------------------------------ TMS webhook + manual ingest

@app.post("/api/webhooks/tms")
async def tms_webhook(request: Request):
    payload = await request.json()
    ev = payload.get("data") or payload.get("ndr") or payload
    key = settings.tms_api_key
    if not key:
        raise HTTPException(503, "server TMS key not configured")
    awb = ev.get("awb")
    if not awb:
        return {"ok": True, "ignored": True}
    ndr = ev if ev.get("reason_code") else await client_for_key(key).get_ndr(awb)
    if not ndr:
        return {"ok": True, "ignored": True}
    if db.one("SELECT 1 FROM conversations WHERE ndr_id=?", (ndr.get("ndr_id") or awb,)):
        return {"ok": True, "duplicate": True}
    cid, _ = await start_for_ndr(ndr, key)
    return {"ok": True, "conversation_id": cid}


class StartIn(BaseModel):
    awb: str


@app.post("/api/conversations/start", dependencies=[Depends(ops_auth)])
async def start_conversation(body: StartIn):
    if not settings.tms_api_key:
        raise HTTPException(503, "server TMS key not configured")
    ndr = await client_for_key(settings.tms_api_key).get_ndr(body.awb)
    if not ndr:
        raise HTTPException(404, "NDR not found")
    cid, msgs = await start_for_ndr(ndr, settings.tms_api_key)
    return {"conversation_id": cid, "messages": [{"text": m} for m in msgs], "chat_url": f"/chat/{cid}"}


class DemoIn(BaseModel):
    reason_code: str = "CUSTOMER_NOT_REACHABLE"
    language: str = "hinglish"
    customer_name: str = "Test Customer"


@app.post("/api/ops/demo", dependencies=[Depends(ops_auth)])
async def demo_ndr(body: DemoIn):
    """Create a fresh sandbox NDR and open a chat for it: the live-demo button in the console."""
    if not settings.tms_api_key:
        t = await create_tenant("dellivery-demo")
        settings.tms_api_key = t.get("api_key") or t.get("key") or t.get("token") or ""
    client = client_for_key(settings.tms_api_key)
    # The TMS sandbox only seeds en/hi/hinglish/ta customers; for other languages we create an English
    # NDR and open the chat in the requested language (the agent also switches on the first Kannada reply).
    sandbox_lang = body.language if body.language in {"en", "hi", "hinglish", "ta"} else "en"
    created = await client.sandbox_ndr(body.reason_code, sandbox_lang, body.customer_name)
    ndr = created.get("ndr") if isinstance(created, dict) and isinstance(created.get("ndr"), dict) else created
    if not isinstance(ndr, dict) or not ndr.get("awb"):
        raise HTTPException(502, f"unexpected sandbox response: {str(created)[:200]}")
    if not ndr.get("reason_code"):
        ndr = await client.get_ndr(ndr["awb"]) or ndr
    cid, msgs = await start_for_ndr(ndr, settings.tms_api_key, body.language if body.language != sandbox_lang else None)
    return {"conversation_id": cid, "chat_url": f"/chat/{cid}", "awb": ndr["awb"]}


@app.post("/api/ops/ingest", dependencies=[Depends(ops_auth)])
async def ingest_now():
    if not settings.tms_api_key:
        raise HTTPException(503, "server TMS key not configured")
    return {"started": await ingest_once(settings.tms_api_key)}


@app.post("/api/ops/reminders/run", dependencies=[Depends(ops_auth)])
def run_reminders(force: bool = False):
    done = []
    for cid, kind in agent.due_reminders(force=force):
        if kind == "reminder":
            if agent.send_reminder(cid):
                done.append({"conversation_id": cid, "action": "reminder"})
        elif kind == "call":
            if agent.ring(cid):
                done.append({"conversation_id": cid, "action": "call"})
        else:
            agent.hand_off(cid)
            done.append({"conversation_id": cid, "action": "handoff"})
    return {"done": done}


# ------------------------------------------------------------------ ops console API

REASON_RISK = {"CUSTOMER_REFUSED": 0.7, "CUSTOMER_NOT_REACHABLE": 0.5, "ADDRESS_ISSUE": 0.45,
               "COD_NOT_READY": 0.4, "FUTURE_DELIVERY_REQUESTED": 0.25}


def rto_risk(c: dict, ship: dict) -> float:
    """Simple, explainable RTO-risk score (0-1) so the desk works the riskiest open NDRs first."""
    if c["status"] in ("resolved", "opted_out") or c["outcome"] == "rto":
        return 0.0
    r = REASON_RISK.get(ship.get("reason_code"), 0.4)
    r += 0.15 if (ship.get("attempt_no") or 1) >= 2 else 0        # couriers usually RTO after attempt 2-3
    r += 0.1 if not c["first_customer_reply_at"] else -0.1         # silence is the strongest RTO signal
    r += 0.05 if (ship.get("cod_amount") or 0) >= 1000 else 0
    r += 0.1 if c["status"] == "needs_ops" else 0
    return round(max(0.0, min(1.0, r)), 2)


def bucket(c: dict) -> str:
    if c["status"] in ("needs_ops", "human") or c["human_takeover"]:
        return "needs_you"
    if c["status"] in ("open", "awaiting_confirm"):
        return "talking"
    if c["status"] == "resolved":
        return "booked"
    return "closed"


def _row(c) -> dict:
    ship = db.get_shipment(c["awb"]) or {}
    last = db.one("SELECT text, sender, created_at FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1",
                  (c["id"],))
    return {
        "id": c["id"], "awb": c["awb"], "brand": ship.get("brand"), "reason": ship.get("reason_code"),
        "language": c["language"], "status": c["status"], "outcome": c["outcome"],
        "customer": ship.get("customer_name"), "phone": mask_phone(ship.get("customer_phone")),
        "city": (ship.get("address") or {}).get("city"), "human": bool(c["human_takeover"]),
        "created_at": c["created_at"], "resolved_at": c["resolved_at"],
        "last_message": dict(last) if last else None,
        "risk": rto_risk(c, ship), "bucket": bucket(c), "call_state": c.get("call_state") or "none",
        "cod_amount": ship.get("cod_amount"), "attempt_no": ship.get("attempt_no"),
    }


@app.get("/api/ops/conversations", dependencies=[Depends(ops_auth)])
def list_conversations(status: Optional[str] = None, reason: Optional[str] = None, brand: Optional[str] = None,
                       language: Optional[str] = None, outcome: Optional[str] = None, q: Optional[str] = None,
                       bucket_name: Optional[str] = None, sort: str = "recent", limit: int = 200):
    sql = "SELECT c.* FROM conversations c JOIN shipments s ON s.awb=c.awb WHERE 1=1"
    args: list = []
    for col, val in (("c.status", status), ("s.reason_code", reason), ("s.brand", brand),
                     ("c.language", language), ("c.outcome", outcome)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    if q:
        sql += " AND (c.awb LIKE ? OR s.customer_name LIKE ?)"
        args += [f"%{q}%", f"%{q}%"]
    sql += " ORDER BY COALESCE(c.last_customer_at, c.last_bot_at, c.created_at) DESC LIMIT ?"
    args.append(min(limit, 1000))
    rows = [_row(dict(r)) for r in db.q(sql, tuple(args))]
    counts = {"needs_you": 0, "talking": 0, "booked": 0, "closed": 0}
    for r in rows:
        counts[r["bucket"]] += 1
    if bucket_name:
        rows = [r for r in rows if r["bucket"] == bucket_name]
    if sort == "risk":
        rows.sort(key=lambda r: -r["risk"])
    return {"items": rows, "counts": counts}


@app.get("/api/ops/conversations/{cid}", dependencies=[Depends(ops_auth)])
def conversation_detail(cid: str):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404)
    ship = db.get_shipment(conv["awb"]) or {}
    ship.pop("raw_json", None)
    ship["customer_phone"] = mask_phone(ship.get("customer_phone"))
    wbs = [dict(r) for r in db.q("SELECT idempotency_key, action, payload_json, status, attempts, last_error, updated_at "
                                 "FROM writebacks WHERE awb=? ORDER BY created_at", (conv["awb"],))]
    import json as _json
    for w in wbs:
        w["idempotency_key"] = "…" + w["idempotency_key"][-8:]
        w["payload_json"] = _json.dumps({k: v for k, v in _json.loads(w["payload_json"]).items() if not k.startswith("_")},
                                        ensure_ascii=False)
    return {"conversation": {k: v for k, v in conv.items() if k != "tms_key_ref"}, "shipment": ship,
            "messages": db.messages(cid), "timeline": db.timeline(conv["awb"]), "writebacks": wbs}


@app.post("/api/ops/conversations/{cid}/takeover", dependencies=[Depends(ops_auth)])
def takeover(cid: str):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404)
    db.update_conversation(cid, human_takeover=1, status="human")
    from . import i18n
    text = i18n.t("human_joined", conv["language"])
    db.add_message(cid, "system", text)
    db.timeline_add(conv["awb"], "human_takeover", {}, cid)
    return {"ok": True}


@app.post("/api/ops/conversations/{cid}/release", dependencies=[Depends(ops_auth)])
def release(cid: str):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404)
    st = conv["state"] or {}
    new_status = "resolved" if st.get("stage") == "done" else "open"
    db.update_conversation(cid, human_takeover=0, status=new_status)
    db.timeline_add(conv["awb"], "returned_to_bot", {}, cid)
    return {"ok": True}


class OpsMsg(BaseModel):
    text: str
    outcome: Optional[str] = None   # ops can mark an outcome when they resolve by hand


@app.post("/api/ops/conversations/{cid}/messages", dependencies=[Depends(ops_auth)])
def ops_message(cid: str, body: OpsMsg):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404)
    if conv["status"] == "opted_out":
        raise HTTPException(409, "customer opted out; messaging is blocked")
    if not conv["human_takeover"]:
        takeover(cid)
    db.add_message(cid, "ops", body.text[:1000])
    db.timeline_add(conv["awb"], "ops_message", {}, cid)
    if body.outcome:
        db.update_conversation(cid, outcome=body.outcome, resolved_at=db.now())
    return {"ok": True}


@app.get("/api/ops/metrics", dependencies=[Depends(ops_auth)])
def metrics():
    rows = [dict(r) for r in db.q("SELECT c.*, s.reason_code FROM conversations c JOIN shipments s ON s.awb=c.awb")]
    contacted = [r for r in rows if r["outcome"] != "opt_out" or r["first_customer_reply_at"]]
    replied = [r for r in rows if r["first_customer_reply_at"]]
    rescued_set = {"reattempt", "address_update", "prepaid"}
    rescued = [r for r in rows if r["outcome"] in rescued_set and r["status"] in ("resolved", "open", "human")]
    resolved = [r for r in rows if r["status"] == "resolved"]
    ttr = [(r["resolved_at"] - r["created_at"]) / 60 for r in resolved if r["resolved_at"]]
    llm_tokens = sum(r["llm_tokens"] or 0 for r in rows)
    cost = len(contacted) * settings.cost_per_conversation_inr + llm_tokens / 1000 * settings.cost_per_1k_llm_tokens_inr
    by_reason: dict = {}
    for r in rows:
        b = by_reason.setdefault(r["reason_code"] or "?", {"contacted": 0, "rescued": 0, "rto": 0})
        b["contacted"] += 1
        b["rescued"] += r["outcome"] in rescued_set
        b["rto"] += r["outcome"] == "rto"
    outcomes: dict = {}
    for r in rows:
        outcomes[r["outcome"] or "pending"] = outcomes.get(r["outcome"] or "pending", 0) + 1
    return {
        "contacted": len(contacted), "replied": len(replied),
        "reply_rate": round(len(replied) / len(contacted), 3) if contacted else 0,
        "resolved": len(resolved), "rescued": len(rescued),
        "rescued_pct": round(100 * len(rescued) / len(contacted), 1) if contacted else 0,
        "rto_confirmed": outcomes.get("rto", 0), "opted_out": outcomes.get("opt_out", 0),
        "needs_ops": sum(r["status"] == "needs_ops" for r in rows), "human": sum(bool(r["human_takeover"]) for r in rows),
        "median_minutes_to_resolve": round(statistics.median(ttr), 1) if ttr else None,
        "cost_inr": round(cost, 2), "cost_per_rescued_inr": round(cost / len(rescued), 2) if rescued else None,
        "rto_cost_inr": settings.rto_cost_inr,
        "saved_inr": round(len(rescued) * settings.rto_cost_inr),
        "net_saved_inr": round(len(rescued) * settings.rto_cost_inr - cost),
        "voice_calls": sum((r.get("call_state") or "none") != "none" for r in rows),
        "outcomes": outcomes, "by_reason": by_reason,
        "writebacks": {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM writebacks GROUP BY status")},
    }
