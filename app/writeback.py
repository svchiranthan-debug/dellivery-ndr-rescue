"""Idempotent write-back of conversation outcomes to the TMS, plus the local ledger.

Two layers of protection against double re-attempts:
1. Local ledger keyed by an intent-derived Idempotency-Key. A key that is already `done`
   is never sent again; one NDR can only ever get one re-attempt from us.
2. The same key goes in the Idempotency-Key header on every retry, so the TMS dedupes
   even when our process saw an error for a write that actually succeeded.
When retries run out we read the shipment back to find out what really happened.
"""
import json
import logging
from typing import Optional

from . import db
from .tms.client import TMSClient, TMSRejected, TMSUnavailable, idempotency_key

log = logging.getLogger("writeback")


def _ledger(key: str) -> Optional[dict]:
    r = db.one("SELECT * FROM writebacks WHERE idempotency_key=?", (key,))
    return dict(r) if r else None


def _save(key: str, awb: str, action: str, payload: dict, status: str, err: str = "", resp=None, inc=True):
    existing = _ledger(key)
    if existing:
        db.ex("""UPDATE writebacks SET status=?, attempts=attempts+?, last_error=?, response_json=?, updated_at=?
                 WHERE idempotency_key=?""",
              (status, 1 if inc else 0, err, json.dumps(resp, default=str) if resp is not None else existing["response_json"],
               db.now(), key))
    else:
        db.ex("""INSERT INTO writebacks (idempotency_key, awb, action, payload_json, status, attempts, last_error,
                 response_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
              (key, awb, action, json.dumps(payload, ensure_ascii=False), status, 1 if inc else 0, err,
               json.dumps(resp, default=str) if resp is not None else None, db.now(), db.now()))


def _looks_applied(shipment: Optional[dict], action: str, payload: dict) -> bool:
    """Read-back after a lost response, using the real shipment shape:
    {status, payment_mode, address{line1,landmark,city,pincode}, next_attempt, opted_out, timeline[{event,detail}]}"""
    if not isinstance(shipment, dict):
        return False
    events = " ".join(f"{e.get('event', '')} {e.get('detail', '')}" for e in shipment.get("timeline") or []
                      if isinstance(e, dict)).upper()
    status = str(shipment.get("status", "")).upper()
    if action == "reattempt":
        na = shipment.get("next_attempt")
        if isinstance(na, dict):
            return na.get("date") == payload["date"] and na.get("slot") == payload["slot"]
        if isinstance(na, str):
            return payload["date"] in na and payload["slot"] in na.lower()
        return "REATTEMPT" in events and payload["date"] in events
    if action == "address":
        a = shipment.get("address") or {}
        return str(a.get("pincode")) == str(payload["pincode"]) and \
            (a.get("line1") or "").strip().lower() == payload["line1"].strip().lower()
    if action == "payment_mode":
        return str(shipment.get("payment_mode", "")).upper() == "PREPAID"
    if action == "rto":
        return "RTO" in status or "RTO" in events
    if action == "opt_out":
        return shipment.get("opted_out") is True
    return False


async def apply(client: TMSClient, *, awb: str, ndr_id: str, action: str, payload: dict,
                conversation_id: Optional[str] = None) -> dict:
    """Returns {"ok": bool, "state": done|rejected|uncertain|skipped, "detail": ...}."""
    key = idempotency_key(awb, action, payload, scope=ndr_id or "")
    prior = _ledger(key)
    if prior and prior["status"] == "done":
        db.timeline_add(awb, "writeback_skipped_duplicate", {"action": action, "key": key[-8:]}, conversation_id)
        return {"ok": True, "state": "done", "detail": "already applied", "deduped": True}

    if action == "reattempt":
        other = db.one("""SELECT idempotency_key, payload_json FROM writebacks
                          WHERE awb=? AND action='reattempt' AND status='done'""", (awb,))
        if other and other["idempotency_key"] != key:
            other_p = json.loads(other["payload_json"])
            if other_p.get("_ndr", ndr_id) == ndr_id:
                db.timeline_add(awb, "writeback_blocked_second_reattempt",
                                {"requested": payload, "existing": other_p}, conversation_id)
                return {"ok": False, "state": "skipped", "detail": "a re-attempt is already booked for this NDR"}

    body = {k: v for k, v in payload.items() if not k.startswith("_")}
    stored = dict(payload, _ndr=ndr_id)
    _save(key, awb, action, stored, "pending", inc=False)
    db.timeline_add(awb, "writeback_requested", {"action": action, "payload": body, "key": key[-8:]}, conversation_id)
    try:
        res = await client.write(awb, action, body, key)
        _save(key, awb, action, stored, "done", resp=res.get("body"))
        db.timeline_add(awb, f"tms_{action}_ok", {"status": res["status"], "deduped": res["deduped"]}, conversation_id)
        return {"ok": True, "state": "done", "detail": res}
    except TMSRejected as e:
        _save(key, awb, action, stored, "rejected", err=f"{e.status} {str(e.body)[:300]}")
        db.timeline_add(awb, f"tms_{action}_rejected", {"status": e.status, "body": str(e.body)[:300]}, conversation_id)
        return {"ok": False, "state": "rejected", "detail": e.body, "status": e.status}
    except TMSUnavailable as e:
        # Outcome unknown. Read back: maybe the write landed and only the response was lost.
        try:
            ship = await client.get_shipment(awb)
        except Exception:
            ship = None
        if _looks_applied(ship, action, body):
            _save(key, awb, action, stored, "done", err="verified by read-back after lost response", resp=ship)
            db.timeline_add(awb, f"tms_{action}_ok", {"verified_by_readback": True}, conversation_id)
            return {"ok": True, "state": "done", "detail": "verified by read-back"}
        _save(key, awb, action, stored, "uncertain", err=str(e)[:300])
        db.timeline_add(awb, f"tms_{action}_uncertain", {"error": str(e)[:200]}, conversation_id)
        return {"ok": False, "state": "uncertain", "detail": str(e)}


async def retry_uncertain(client_for) -> int:
    """Background sweep: re-send writes whose outcome is unknown, with the same key (safe)."""
    n = 0
    for r in db.q("SELECT * FROM writebacks WHERE status IN ('uncertain','pending') AND updated_at < ?",
                  (db.now() - 60,)):
        p = json.loads(r["payload_json"])
        client = client_for(r["awb"])
        if client is None:
            continue
        res = await apply(client, awb=r["awb"], ndr_id=p.get("_ndr", ""), action=r["action"], payload=
                          {k: v for k, v in p.items() if k != "_ndr"})
        n += res["ok"]
    return n
