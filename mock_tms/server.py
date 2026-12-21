"""A local stand-in for the Dellivery TMS sandbox, built from its docs, with faults on purpose.

Faults (all configurable):
- FAIL_RATE:  request fails with 500 *before* doing anything
- LOST_RATE:  a write is committed, then the response is replaced by a 500 (the "lost response")
- 30 requests/min per key -> 429 + Retry-After
It counts re-attempts per shipment so tests can assert "never double-booked".
"""
import json
import os
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

IST = timezone(timedelta(hours=5, minutes=30))
DATA = Path(__file__).resolve().parent.parent / "data" / "ndr_events.jsonl"
UNSERVICEABLE = {"999999", "111111", "560099"}


class State:
    def __init__(self):
        self.fail_rate = float(os.getenv("MOCK_FAIL_RATE", "0.1"))
        self.lost_rate = float(os.getenv("MOCK_LOST_RATE", "0.1"))
        self.rate_per_min = int(os.getenv("MOCK_RATE_PER_MIN", "30"))
        self.rng = random.Random(int(os.getenv("MOCK_SEED", "7")))
        self.tenants: dict[str, dict] = {}

    def tenant(self, key: Optional[str]) -> dict:
        if not key or key not in self.tenants:
            raise HTTPException(401, "invalid key")
        return self.tenants[key]


S = State()
app = FastAPI(title="Mock Dellivery TMS")


def _seed(limit: Optional[int] = None) -> dict:
    ndrs, ships = {}, {}
    if DATA.exists():
        with open(DATA) as f:
            for i, line in enumerate(f):
                if limit and i >= limit:
                    break
                e = json.loads(line)
                ndrs[e["ndr_id"]] = dict(e, status="open")
                ships[e["awb"]] = {"awb": e["awb"], "status": "NDR", "payment_mode": e["payment_mode"],
                                   "address": dict(e["address"]), "timeline": [
                                       {"event": "ndr", "reason_code": e["reason_code"], "at": e["attempted_at"]}],
                                   "reattempts": [], "opted_out": False}
    return {"ndrs": ndrs, "ships": ships, "idem": {}, "calls": [], "writes": []}


def _key(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _guard(t: dict, is_write: bool) -> Optional[JSONResponse]:
    now = time.time()
    t["calls"] = [c for c in t["calls"] if now - c < 60]
    if len(t["calls"]) >= S.rate_per_min:
        retry = max(1, int(60 - (now - t["calls"][0])) + 1)
        return JSONResponse({"error": "rate_limited"}, status_code=429, headers={"Retry-After": str(retry)})
    t["calls"].append(now)
    if S.rng.random() < S.fail_rate:
        return JSONResponse({"error": "internal"}, status_code=500)
    return None


@app.post("/v1/sandbox/tenants")
def create_tenant(body: dict):
    key = "sk_test_" + uuid.uuid4().hex[:20]
    S.tenants[key] = _seed(int(os.getenv("MOCK_SEED_LIMIT", "0")) or None)
    S.tenants[key]["name"] = body.get("name")
    return {"api_key": key, "name": body.get("name")}


@app.get("/v1/ndr")
def list_ndr(status: str = "open", page: int = 1, per_page: int = 50, awb: Optional[str] = None,
             authorization: Optional[str] = Header(None)):
    t = S.tenant(_key(authorization))
    if (r := _guard(t, False)):
        return r
    items = [n for n in t["ndrs"].values() if (awb is None or n["awb"] == awb) and (awb or n["status"] == status)]
    per_page = max(1, min(per_page, 100))
    start = (page - 1) * per_page
    chunk = items[start:start + per_page]
    nxt = page + 1 if start + per_page < len(items) else None
    return {"data": chunk, "page": page, "per_page": per_page, "next_page": nxt, "total": len(items)}


@app.get("/v1/shipments/{awb}")
def get_shipment(awb: str, authorization: Optional[str] = Header(None)):
    t = S.tenant(_key(authorization))
    if (r := _guard(t, False)):
        return r
    s = t["ships"].get(awb)
    if not s:
        raise HTTPException(404, "not found")
    return s


@app.get("/v1/pincodes/{pin}")
def pincode(pin: str, authorization: Optional[str] = Header(None)):
    t = S.tenant(_key(authorization))
    if (r := _guard(t, False)):
        return r
    if len(pin) != 6 or not pin.isdigit() or pin[0] == "0":
        return JSONResponse({"pincode": pin, "serviceable": False, "error": "invalid"}, status_code=422)
    return {"pincode": pin, "serviceable": pin not in UNSERVICEABLE, "city": None}


def _valid_date(d: str) -> bool:
    try:
        dt = datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError:
        return False
    today = datetime.now(IST).date()
    return today <= dt <= today + timedelta(days=3) and dt.weekday() != 6


async def _write(request: Request, awb: str, action: str, authorization, idem: Optional[str], validate, apply):
    t = S.tenant(_key(authorization))
    if (r := _guard(t, True)):
        return r
    body = await request.json() if (await request.body()) else {}
    if idem and idem in t["idem"]:
        return JSONResponse(t["idem"][idem], status_code=200)
    s = t["ships"].get(awb)
    if not s:
        raise HTTPException(404, "shipment not found")
    err = validate(body)
    if err:
        return JSONResponse({"error": err}, status_code=422)
    result = apply(s, body)
    s["timeline"].append({"event": action, "payload": body, "at": datetime.now(IST).isoformat()})
    t["writes"].append({"awb": awb, "action": action, "payload": body, "idem": idem})
    resp = {"ok": True, "awb": awb, "action": action, **result}
    if idem:
        t["idem"][idem] = resp
    if S.rng.random() < S.lost_rate:
        return JSONResponse({"error": "gateway timeout"}, status_code=500)   # committed, response lost
    return resp


@app.post("/v1/shipments/{awb}/reattempt")
async def reattempt(awb: str, request: Request, authorization: Optional[str] = Header(None),
                    idempotency_key: Optional[str] = Header(None)):
    def validate(b):
        if not _valid_date(b.get("date", "")):
            return "date must be today to 3 days ahead (IST), not Sunday"
        if b.get("slot") not in {"morning", "afternoon", "evening"}:
            return "invalid slot"

    def apply(s, b):
        s["reattempts"].append({"date": b["date"], "slot": b["slot"]})
        s["status"] = "REATTEMPT_SCHEDULED"
        return {"status": s["status"]}
    return await _write(request, awb, "reattempt", authorization, idempotency_key, validate, apply)


@app.post("/v1/shipments/{awb}/address")
async def address(awb: str, request: Request, authorization: Optional[str] = Header(None),
                  idempotency_key: Optional[str] = Header(None)):
    def validate(b):
        pin = str(b.get("pincode", ""))
        if len(pin) != 6 or not pin.isdigit() or pin in UNSERVICEABLE:
            return "pincode not serviceable"
        if not b.get("line1"):
            return "line1 required"

    def apply(s, b):
        s["address"] = {**s["address"], **b}
        s["status"] = "ADDRESS_UPDATED"
        return {"status": s["status"]}
    return await _write(request, awb, "address", authorization, idempotency_key, validate, apply)


@app.post("/v1/shipments/{awb}/payment-mode")
async def payment_mode(awb: str, request: Request, authorization: Optional[str] = Header(None),
                       idempotency_key: Optional[str] = Header(None)):
    def validate(b):
        if b.get("mode") != "prepaid":
            return "mode must be prepaid"

    def apply(s, b):
        s["payment_mode"] = "PREPAID"
        return {"payment_link_sent": True}
    return await _write(request, awb, "payment_mode", authorization, idempotency_key, validate, apply)


@app.post("/v1/shipments/{awb}/rto")
async def rto(awb: str, request: Request, authorization: Optional[str] = Header(None),
              idempotency_key: Optional[str] = Header(None)):
    def apply(s, b):
        s["status"] = "RTO_INITIATED"
        return {"status": s["status"]}
    return await _write(request, awb, "rto", authorization, idempotency_key, lambda b: None, apply)


@app.post("/v1/shipments/{awb}/opt-out")
async def opt_out(awb: str, request: Request, authorization: Optional[str] = Header(None),
                  idempotency_key: Optional[str] = Header(None)):
    def apply(s, b):
        s["opted_out"] = True
        return {"opted_out": True}
    return await _write(request, awb, "opt_out", authorization, idempotency_key, lambda b: None, apply)


@app.post("/v1/sandbox/ndr")
async def sandbox_ndr(request: Request, authorization: Optional[str] = Header(None)):
    t = S.tenant(_key(authorization))
    b = await request.json()
    n = len(t["ndrs"]) + 1
    awb = f"DLVTEST{100000 + n}"
    lang = b.get("language")
    e = {"ndr_id": f"NDRTEST{n:05d}", "awb": awb, "brand": "Bewakoof", "reason_code": b.get("reason_code"),
         "courier_remark": "Created in sandbox", "attempt_no": 1,
         "attempted_at": datetime.now(timezone.utc).isoformat(), "payment_mode": "COD", "cod_amount": 499,
         "customer": {"name": b.get("customer_name", "Test"), "phone": "9" + str(S.rng.randint(100000000, 999999999)),
                      "preferred_language": lang if lang in {"en", "hi", "ta"} else None},
         "address": {"line1": "12, MG Road", "city": "Bengaluru", "pincode": "560001"},
         "items": [{"sku": "SKU1", "name": "T-shirt", "qty": 1}], "status": "open"}
    t["ndrs"][e["ndr_id"]] = e
    t["ships"][awb] = {"awb": awb, "status": "NDR", "payment_mode": "COD", "address": dict(e["address"]),
                       "timeline": [{"event": "ndr", "reason_code": e["reason_code"]}], "reattempts": [],
                       "opted_out": False}
    return e


@app.post("/v1/webhooks")
async def webhooks(request: Request, authorization: Optional[str] = Header(None)):
    S.tenant(_key(authorization))
    return {"ok": True}


# test-only introspection
@app.get("/_debug/{key}/writes")
def debug_writes(key: str):
    return S.tenants[key]["writes"]
