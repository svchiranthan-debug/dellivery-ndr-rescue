"""SQLite store: shipments, conversations, messages, per-shipment timeline, write-back ledger."""
import json
import sqlite3
import threading
import time
import uuid
from typing import Any, Optional

from .config import settings

_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS shipments (
    awb TEXT PRIMARY KEY,
    ndr_id TEXT,
    brand TEXT,
    reason_code TEXT,
    courier_remark TEXT,
    attempt_no INTEGER,
    attempted_at TEXT,
    payment_mode TEXT,
    cod_amount REAL,
    customer_name TEXT,
    customer_phone TEXT,
    preferred_language TEXT,
    address_json TEXT,
    items_json TEXT,
    raw_json TEXT,
    opted_out INTEGER DEFAULT 0,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    awb TEXT,
    ndr_id TEXT,
    status TEXT,            -- open | awaiting_confirm | resolved | closed | opted_out | needs_ops | human
    state_json TEXT,        -- agent working memory (pending action, slots, language ...)
    language TEXT,
    outcome TEXT,           -- reattempt | address_update | prepaid | rto | opt_out | close_politely | no_reply ...
    outcome_json TEXT,
    tms_key_ref TEXT,       -- which TMS key this conversation uses (never the key itself in logs)
    reminders_sent INTEGER DEFAULT 0,
    human_takeover INTEGER DEFAULT 0,
    created_at REAL,
    first_customer_reply_at REAL,
    resolved_at REAL,
    last_bot_at REAL,
    last_customer_at REAL,
    llm_tokens INTEGER DEFAULT 0,
    call_state TEXT DEFAULT 'none'  -- none | ringing | active | ended | missed
);
CREATE INDEX IF NOT EXISTS idx_conv_awb ON conversations(awb);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT,
    sender TEXT,            -- bot | customer | ops | system
    text TEXT,
    channel TEXT DEFAULT 'chat',   -- chat | voice
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id);
CREATE TABLE IF NOT EXISTS timeline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    awb TEXT,
    conversation_id TEXT,
    kind TEXT,
    detail_json TEXT,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_tl_awb ON timeline(awb);
CREATE TABLE IF NOT EXISTS writebacks (
    idempotency_key TEXT PRIMARY KEY,
    awb TEXT,
    action TEXT,
    payload_json TEXT,
    status TEXT,            -- pending | done | failed | uncertain
    attempts INTEGER DEFAULT 0,
    last_error TEXT,
    response_json TEXT,
    created_at REAL,
    updated_at REAL
);
"""


def conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            _conn = sqlite3.connect(settings.db_path, check_same_thread=False, isolation_level=None)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.executescript(SCHEMA)
            for table, col, ddl in (("messages", "channel", "TEXT DEFAULT 'chat'"),
                                    ("conversations", "call_state", "TEXT DEFAULT 'none'")):
                cols = {r[1] for r in _conn.execute(f"PRAGMA table_info({table})")}
                if col not in cols:
                    _conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        return _conn


def reset(path: Optional[str] = None) -> None:
    """Used by tests: point at a fresh database."""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None
        if path:
            settings.db_path = path
        conn()


def q(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        return conn().execute(sql, args).fetchall()


def one(sql: str, args: tuple = ()) -> Optional[sqlite3.Row]:
    with _lock:
        return conn().execute(sql, args).fetchone()


def ex(sql: str, args: tuple = ()) -> int:
    with _lock:
        cur = conn().execute(sql, args)
        return cur.lastrowid


def now() -> float:
    return time.time()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# ---------- shipments ----------

def upsert_shipment(ndr: dict) -> None:
    cust = ndr.get("customer") or {}
    ex(
        """INSERT INTO shipments (awb, ndr_id, brand, reason_code, courier_remark, attempt_no, attempted_at,
               payment_mode, cod_amount, customer_name, customer_phone, preferred_language, address_json,
               items_json, raw_json, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(awb) DO UPDATE SET ndr_id=excluded.ndr_id, reason_code=excluded.reason_code,
               courier_remark=excluded.courier_remark, attempt_no=excluded.attempt_no,
               attempted_at=excluded.attempted_at, raw_json=excluded.raw_json""",
        (
            ndr["awb"], ndr.get("ndr_id"), ndr.get("brand"), ndr.get("reason_code"), ndr.get("courier_remark"),
            ndr.get("attempt_no"), ndr.get("attempted_at"), ndr.get("payment_mode"), ndr.get("cod_amount"),
            cust.get("name"), cust.get("phone"), cust.get("preferred_language"),
            json.dumps(ndr.get("address") or {}), json.dumps(ndr.get("items") or []), json.dumps(ndr), now(),
        ),
    )


def get_shipment(awb: str) -> Optional[dict]:
    r = one("SELECT * FROM shipments WHERE awb=?", (awb,))
    if not r:
        return None
    d = dict(r)
    d["address"] = json.loads(d.pop("address_json") or "{}")
    d["items"] = json.loads(d.pop("items_json") or "[]")
    return d


def set_opted_out(awb: str) -> None:
    ex("UPDATE shipments SET opted_out=1 WHERE awb=?", (awb,))


def phone_opted_out(phone: Optional[str]) -> bool:
    if not phone:
        return False
    return one("SELECT 1 FROM shipments WHERE customer_phone=? AND opted_out=1", (phone,)) is not None


# ---------- conversations ----------

def create_conversation(awb: str, ndr_id: str, language: str, tms_key_ref: str) -> str:
    cid = new_id("conv")
    ex(
        """INSERT INTO conversations (id, awb, ndr_id, status, state_json, language, tms_key_ref, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (cid, awb, ndr_id, "open", json.dumps({}), language, tms_key_ref, now()),
    )
    return cid


def get_conversation(cid: str) -> Optional[dict]:
    r = one("SELECT * FROM conversations WHERE id=?", (cid,))
    if not r:
        return None
    d = dict(r)
    d["state"] = json.loads(d.pop("state_json") or "{}")
    d["outcome_data"] = json.loads(d.pop("outcome_json") or "null")
    return d


def update_conversation(cid: str, **fields: Any) -> None:
    if "state" in fields:
        fields["state_json"] = json.dumps(fields.pop("state"), ensure_ascii=False)
    if "outcome_data" in fields:
        fields["outcome_json"] = json.dumps(fields.pop("outcome_data"), ensure_ascii=False)
    cols = ", ".join(f"{k}=?" for k in fields)
    ex(f"UPDATE conversations SET {cols} WHERE id=?", (*fields.values(), cid))


def add_message(cid: str, sender: str, text: str, channel: str = "chat") -> None:
    ex("INSERT INTO messages (conversation_id, sender, text, created_at, channel) VALUES (?,?,?,?,?)",
       (cid, sender, text, now(), channel))


def messages(cid: str) -> list[dict]:
    return [dict(r) for r in q("SELECT sender, text, created_at, channel FROM messages WHERE conversation_id=? ORDER BY id",
                               (cid,))]


# ---------- timeline ----------

def timeline_add(awb: str, kind: str, detail: Optional[dict] = None, cid: Optional[str] = None) -> None:
    ex(
        "INSERT INTO timeline (awb, conversation_id, kind, detail_json, created_at) VALUES (?,?,?,?,?)",
        (awb, cid, kind, json.dumps(detail or {}, ensure_ascii=False), now()),
    )


def timeline(awb: str) -> list[dict]:
    out = []
    for r in q("SELECT kind, detail_json, conversation_id, created_at FROM timeline WHERE awb=? ORDER BY id", (awb,)):
        d = dict(r)
        d["detail"] = json.loads(d.pop("detail_json") or "{}")
        out.append(d)
    return out
