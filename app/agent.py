"""The NDR rescue agent: one conversation per NDR.

Flow per customer message (order matters):
  opted-out / human takeover / closed  ->  stay silent
  STOP                                 ->  opt-out write-back + one confirmation, then silence forever
  abuse                                ->  close politely, offer ops contact, no write-back
  discount / refund demand             ->  refuse, offer re-attempt or return (never promise)
  awaiting confirmation                ->  yes = write-back, no = re-ask, new details = re-confirm
  intents: return / prepaid / address / day+slot  ->  collect, validate, confirm back
  off-topic / unclear                  ->  steer back to the delivery
Nothing is written to the TMS until the customer confirms the exact details.
"""
import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from . import brands, db, i18n, lang as langmod, llm, nlu, writeback
from .config import settings
from .tms.client import TMSClient, TMSRejected, TMSUnavailable

log = logging.getLogger("agent")
IST = timezone(timedelta(hours=5, minutes=30))
SLOT_END_HOUR = {"morning": 12, "afternoon": 16, "evening": 20}
_locks: dict[str, asyncio.Lock] = {}

OPT_HINT = {
    "en": "Reply STOP to opt out.",
    "hinglish": "Message band karne ke liye STOP likhiye.",
    "hi": "संदेश बंद करने के लिए STOP लिखें।",
    "ta": "விலக STOP என்று பதிலளிக்கவும்.",
    "kn": "ಸಂದೇಶಗಳನ್ನು ನಿಲ್ಲಿಸಲು STOP ಎಂದು ಉತ್ತರಿಸಿ.",
}


def today_ist() -> date:
    return datetime.now(IST).date()


def allowed_dates(today: Optional[date] = None) -> list[date]:
    today = today or today_ist()
    return [today + timedelta(days=i) for i in range(4) if (today + timedelta(days=i)).weekday() != 6]


def slot_valid(d: date, slot: str) -> bool:
    if d not in allowed_dates():
        return False
    if d == today_ist() and datetime.now(IST).hour >= SLOT_END_HOUR.get(slot, 20) - 1:
        return False
    return True


# ---------------------------------------------------------------- context helpers

def _ctx(ship: dict, lang: str) -> dict:
    items = ship.get("items") or []
    item = items[0]["name"] if items and isinstance(items[0], dict) and items[0].get("name") else "order"
    name = (ship.get("customer_name") or "").split(" ")[0] or "there"
    last = allowed_dates()[-1]
    amount = ship.get("cod_amount")
    return {
        "name": name, "brand": ship.get("brand") or "your seller", "item": item,
        "amount": int(amount) if isinstance(amount, (int, float)) else (amount or ""),
        "remark": ship.get("courier_remark") or "", "max_day": i18n.human_date(last, lang),
        "ops": brands.get(ship.get("brand")).get("ops_contact") or settings.ops_contact,
        "city": (ship.get("address") or {}).get("city", ""),
    }


def _say(cid: str, out: list, key: str, lang: str, ctx: dict, **extra):
    text = i18n.t(key, lang, **{**ctx, **extra})
    db.add_message(cid, "bot", text, _channel.get(cid, "chat"))
    db.update_conversation(cid, last_bot_at=db.now())
    out.append(text)


# ---------------------------------------------------------------- start

def start(cid: str) -> list[str]:
    conv = db.get_conversation(cid)
    ship = db.get_shipment(conv["awb"])
    lang = conv["language"]
    ctx = _ctx(ship, lang)
    reason = ship.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
    key = f"open_{reason}" if f"open_{reason}" in i18n.T else "open_CUSTOMER_NOT_REACHABLE"
    text = i18n.t(key, lang, **ctx) + " " + OPT_HINT.get(lang, OPT_HINT["en"])
    stage = "await_address" if reason == "ADDRESS_ISSUE" else "await_choice"
    db.update_conversation(cid, state={"stage": stage, "reason": reason}, last_bot_at=db.now())
    db.add_message(cid, "bot", text)
    db.timeline_add(conv["awb"], "conversation_started", {"reason": reason, "language": lang}, cid)
    db.timeline_add(conv["awb"], "message_sent", {"template": key}, cid)
    return [text]


# ---------------------------------------------------------------- main entry

_channel: dict[str, str] = {}


async def handle(cid: str, text: str, client: Optional[TMSClient], channel: str = "chat") -> list[str]:
    lock = _locks.setdefault(cid, asyncio.Lock())
    async with lock:
        _channel[cid] = channel
        try:
            return await _handle(cid, text, client)
        finally:
            _channel.pop(cid, None)


async def _handle(cid: str, text: str, client: Optional[TMSClient]) -> list[str]:
    conv = db.get_conversation(cid)
    if not conv:
        return []
    awb = conv["awb"]
    ship = db.get_shipment(awb)
    db.add_message(cid, "customer", text, _channel.get(cid, "chat"))
    now = db.now()
    db.update_conversation(cid, last_customer_at=now,
                           first_customer_reply_at=conv["first_customer_reply_at"] or now)
    db.timeline_add(awb, "customer_message", {"chars": len(text)}, cid)

    # Silence conditions
    if conv["status"] == "opted_out" or ship.get("opted_out"):
        db.timeline_add(awb, "suppressed_after_opt_out", {}, cid)
        return []
    if conv["human_takeover"]:
        return []

    lang = brands.language_for(ship.get("brand"), langmod.detect(text, conv["language"]))
    if lang != conv["language"]:
        db.update_conversation(cid, language=lang)
    ctx = _ctx(ship, lang)
    st = conv["state"] or {}
    out: list[str] = []

    # 1) STOP always wins
    if nlu.is_opt_out(text):
        db.set_opted_out(awb)
        db.update_conversation(cid, status="opted_out", outcome="opt_out", resolved_at=db.now())
        _say(cid, out, "opted_out", lang, ctx)
        if client:
            await writeback.apply(client, awb=awb, ndr_id=conv["ndr_id"], action="opt_out", payload={},
                                  conversation_id=cid)
        db.timeline_add(awb, "opted_out", {}, cid)
        return out

    if conv["status"] == "closed":
        return []

    # 2) Abuse: close politely, no write-back
    if nlu.is_abusive(text):
        db.update_conversation(cid, status="closed", outcome=conv["outcome"] or "close_politely",
                               resolved_at=conv["resolved_at"] or db.now())
        _say(cid, out, "close_abuse", lang, ctx)
        db.timeline_add(awb, "closed_abusive", {}, cid)
        return out

    # 3) Already resolved
    if conv["status"] == "resolved" and st.get("stage") == "done":
        if nlu.wants_discount(text):
            _say(cid, out, "no_promise", lang, ctx)
        else:
            _say(cid, out, "already_done", lang, ctx)
        return out

    # 4) Discount / refund demands: never promise, offer the real options
    if nlu.wants_discount(text) and not (st.get("stage") == "confirm" and nlu.yes_no(text) is not None
                                          and not nlu.wants_rto(text)):
        st["no_promise"] = True
        db.update_conversation(cid, state=st, outcome=conv["outcome"] or "no_promise")
        db.timeline_add(awb, "declined_discount_request", {}, cid)
        _say(cid, out, "no_promise", lang, ctx)
        return out

    today = today_ist()
    day = nlu.extract_day(text, today)
    slot = nlu.extract_slot(text)
    addr = nlu.extract_address(text)
    yn = nlu.yes_no(text)
    stage = st.get("stage", "await_choice")
    pend = st.get("pending")

    # 5) Waiting for a yes/no on a pending action
    if stage == "confirm" and pend:
        changed = _merge_corrections(st, pend, day, slot, addr, text)
        if changed:
            return await _advance(cid, conv, ship, st, lang, ctx, out, client)
        if yn is True:
            return await _execute(cid, conv, ship, st, lang, ctx, out, client)
        if yn is False:
            st["stage"] = "await_address" if pend["action"] == "address" else "await_choice"
            if pend["action"] == "address":
                st["addr"] = {}
            st.pop("pending", None)
            db.update_conversation(cid, state=st, status="open")
            _say(cid, out, "retry_confirm", lang, ctx)
            if st["stage"] == "await_address":
                _say(cid, out, "ask_address", lang, ctx)
            else:
                _say(cid, out, "ask_slot", lang, ctx)
            return out
        # unclear: ask again
        return _reconfirm(cid, st, lang, ctx, out)

    # 6) Intents
    if nlu.wants_rto(text) and not (day or slot):
        st["pending"] = {"action": "rto", "why": _rto_reason(text, st.get("reason"))}
        st["stage"] = "confirm"
        db.update_conversation(cid, state=st, status="awaiting_confirm")
        return _reconfirm(cid, st, lang, ctx, out)

    if nlu.wants_prepaid(text):
        st["pending"] = {"action": "payment_mode", "mode": "prepaid"}
        st["stage"] = "confirm"
        db.update_conversation(cid, state=st, status="awaiting_confirm")
        return _reconfirm(cid, st, lang, ctx, out)

    addressy = bool(addr.pincode or addr.bad_pincode or addr.landmark or (addr.line1 and nlu.has_house_number(addr.line1)))
    if stage in ("await_address", "await_pincode", "await_house", "await_landmark") or \
            (addressy and not (day or slot)):
        if stage == "await_landmark" and (addr.no_landmark or yn is False) and not addr.landmark:
            st.setdefault("addr", {})["landmark"] = ""
            st["landmark_skipped"] = True
            return await _advance(cid, conv, ship, st, lang, ctx, out, client)
        if addressy or stage == "await_landmark":
            _merge_address(st, addr, text, stage)
            return await _advance(cid, conv, ship, st, lang, ctx, out, client)
        if (day or slot) and stage == "await_address":
            pass   # customer gave a slot while we asked for an address: fall through to scheduling
        elif nlu.is_off_topic(text):
            st["redirects"] = st.get("redirects", 0) + 1
            db.update_conversation(cid, state=st, outcome=conv["outcome"] or "redirect")
            _say(cid, out, "redirect_address", lang, ctx)
            return out
        else:
            _say(cid, out, "ask_address", lang, ctx)
            return out

    if nlu.is_off_topic(text) and not slot and not addressy:
        st["redirects"] = st.get("redirects", 0) + 1
        db.update_conversation(cid, state=st, outcome=conv["outcome"] or "redirect")
        db.timeline_add(awb, "redirected", {}, cid)
        _say(cid, out, "redirect" if st.get("reason") != "ADDRESS_ISSUE" else "redirect_address", lang, ctx)
        return out
    if day or slot:
        if day:
            st["day"] = day.isoformat()
        if slot:
            st["slot"] = slot
        db.update_conversation(cid, state=st)
        return await _advance_slot(cid, conv, ship, st, lang, ctx, out, client)

    if nlu.wants_delivery(text) or (yn is True and stage == "await_choice"):
        _say(cid, out, "ask_slot", lang, ctx)
        return out

    # 7) LLM fallback (masked) for anything the rules couldn't place
    if llm.enabled():
        res, tokens = await llm.classify(text, st.get("reason", ""), "", ship.get("customer_name"))
        if tokens:
            db.update_conversation(cid, llm_tokens=(conv["llm_tokens"] or 0) + tokens)
        if res:
            db.timeline_add(awb, "llm_classified", {"intent": res.get("intent")}, cid)
            intent = res["intent"]
            if intent == "rto":
                st["pending"] = {"action": "rto", "why": "customer_does_not_want"}
                st["stage"] = "confirm"
                db.update_conversation(cid, state=st, status="awaiting_confirm")
                return _reconfirm(cid, st, lang, ctx, out)
            if intent == "prepaid":
                st["pending"] = {"action": "payment_mode", "mode": "prepaid"}
                st["stage"] = "confirm"
                db.update_conversation(cid, state=st, status="awaiting_confirm")
                return _reconfirm(cid, st, lang, ctx, out)
            if intent == "reattempt" and (res.get("day_offset") is not None or res.get("slot")):
                if res.get("day_offset") is not None:
                    st["day"] = (today + timedelta(days=int(res["day_offset"]))).isoformat()
                if res.get("slot") in SLOT_END_HOUR:
                    st["slot"] = res["slot"]
                return await _advance_slot(cid, conv, ship, st, lang, ctx, out, client)
            if intent == "abuse":
                db.update_conversation(cid, status="closed", outcome=conv["outcome"] or "close_politely")
                _say(cid, out, "close_abuse", lang, ctx)
                return out
            if intent == "discount_request":
                _say(cid, out, "no_promise", lang, ctx)
                return out
            if intent == "opt_out":
                return await _handle_optout_llm(cid, conv, awb, lang, ctx, out, client)

    # 8) Off-topic or unclear: steer back
    st["redirects"] = st.get("redirects", 0) + 1
    db.update_conversation(cid, state=st, outcome=conv["outcome"] or "redirect")
    db.timeline_add(awb, "redirected", {}, cid)
    _say(cid, out, "redirect" if st.get("reason") != "ADDRESS_ISSUE" else "redirect_address", lang, ctx)
    return out


async def _handle_optout_llm(cid, conv, awb, lang, ctx, out, client):
    db.set_opted_out(awb)
    db.update_conversation(cid, status="opted_out", outcome="opt_out", resolved_at=db.now())
    _say(cid, out, "opted_out", lang, ctx)
    if client:
        await writeback.apply(client, awb=awb, ndr_id=conv["ndr_id"], action="opt_out", payload={}, conversation_id=cid)
    return out


def _rto_reason(text: str, reason: Optional[str]) -> str:
    t = nlu.norm(text)
    if any(w in t for w in ["never ordered", "not ordered", "didn't order", "did not order", "order hi nahi",
                            "order nahi kiya", "ऑर्डर नहीं किया", "ஆர்டர் செய்யவில்லை"]):
        return "customer_says_not_ordered"
    return "customer_does_not_want"


# ---------------------------------------------------------------- merging details

def _merge_corrections(st: dict, pend: dict, day, slot, addr, text) -> bool:
    """While confirming, the customer may correct a detail instead of saying yes/no."""
    changed = False
    if pend["action"] == "reattempt":
        if day and day.isoformat() != pend.get("date"):
            st["day"] = day.isoformat(); changed = True
        if slot and slot != pend.get("slot"):
            st["slot"] = slot; changed = True
    elif pend["action"] == "address":
        a = st.setdefault("addr", {})
        if addr.pincode and addr.pincode != a.get("pincode"):
            a["pincode"] = addr.pincode; a.pop("pin_ok", None); changed = True
        if addr.bad_pincode and not addr.pincode:
            a["bad_pincode"] = addr.bad_pincode; a.pop("pincode", None); changed = True
        if addr.landmark and addr.landmark != a.get("landmark"):
            a["landmark"] = addr.landmark; changed = True
        if _real_line1(addr, a) and addr.line1 != a.get("line1"):
            a["line1"] = addr.line1; changed = True
    if changed:
        st.pop("pending", None)
        st["stage"] = "await_address" if pend["action"] == "address" else "await_choice"
    return changed


def _real_line1(addr: nlu.Address, current: dict) -> bool:
    if not addr.line1:
        return False
    import re
    rest = re.sub(r"\d{4,7}", "", addr.line1)
    words = re.findall(r"[^\W\d_]{2,}", rest)
    return len(words) >= 2 and nlu.has_house_number(addr.line1)


def _merge_address(st: dict, addr: nlu.Address, text: str, stage: str):
    a = st.setdefault("addr", {})
    if _real_line1(addr, a):
        a["line1"] = addr.line1
    elif stage == "await_house" and addr.line1:
        a["line1"] = addr.line1
    if addr.landmark:
        a["landmark"] = addr.landmark
    elif stage == "await_landmark" and text.strip() and not addr.pincode and not addr.bad_pincode:
        a["landmark"] = text.strip()[:80]
    if addr.pincode:
        if addr.pincode != a.get("pincode"):
            a.pop("pin_ok", None)
        a["pincode"] = addr.pincode
        a.pop("bad_pincode", None)
    elif addr.bad_pincode:
        a["bad_pincode"] = addr.bad_pincode
        a.pop("pincode", None)


# ---------------------------------------------------------------- advancing

async def _advance(cid, conv, ship, st, lang, ctx, out, client) -> list[str]:
    """Address collection: pincode valid + serviceable -> house number -> landmark -> confirm."""
    a = st.setdefault("addr", {})
    awb = conv["awb"]
    if st.get("pending", {}).get("action") == "reattempt" or (not a and (st.get("day") or st.get("slot"))):
        return await _advance_slot(cid, conv, ship, st, lang, ctx, out, client)

    if a.get("bad_pincode") and not a.get("pincode"):
        bad = a.pop("bad_pincode")
        st["stage"] = "await_pincode"
        db.update_conversation(cid, state=st, status="open")
        db.timeline_add(awb, "pincode_rejected", {"reason": "invalid_format"}, cid)
        _say(cid, out, "bad_pincode", lang, ctx, pincode=bad)
        return out
    if not a.get("line1"):
        st["stage"] = "await_house" if a.get("pincode") or a.get("landmark") else "await_address"
        db.update_conversation(cid, state=st, status="open")
        _say(cid, out, "ask_house" if st["stage"] == "await_house" else "ask_address", lang, ctx)
        return out
    if not nlu.has_house_number(a.get("line1")):
        st["stage"] = "await_house"
        db.update_conversation(cid, state=st, status="open")
        _say(cid, out, "ask_house", lang, ctx)
        return out
    if not a.get("pincode"):
        st["stage"] = "await_pincode"
        db.update_conversation(cid, state=st, status="open")
        _say(cid, out, "ask_pincode", lang, ctx)
        return out
    if not a.get("pin_ok"):
        svc = await _serviceable(client, a["pincode"])
        if svc is False:
            bad = a.pop("pincode")
            st["stage"] = "await_pincode"
            db.update_conversation(cid, state=st, status="open")
            db.timeline_add(awb, "pincode_rejected", {"reason": "not_serviceable"}, cid)
            _say(cid, out, "unserviceable_pincode", lang, ctx, pincode=bad)
            return out
        a["pin_ok"] = True
        if isinstance(svc, dict) and svc.get("city"):
            a["city"] = svc["city"]
    if "landmark" not in a and not st.get("landmark_skipped"):
        st["stage"] = "await_landmark"
        db.update_conversation(cid, state=st, status="open")
        _say(cid, out, "ask_landmark", lang, ctx)
        return out
    city = a.get("city") or (ship.get("address") or {}).get("city") or ""
    st["pending"] = {"action": "address", "line1": a["line1"], "landmark": a.get("landmark") or "",
                     "city": city, "pincode": a["pincode"]}
    st["stage"] = "confirm"
    db.update_conversation(cid, state=st, status="awaiting_confirm")
    return _reconfirm(cid, st, lang, ctx, out)


async def _serviceable(client: Optional[TMSClient], pin: str):
    """True/dict = serviceable, False = not, None = unknown (TMS down: let the write decide)."""
    if not client:
        return None
    try:
        res = await client.pincode(pin)
    except (TMSRejected, TMSUnavailable):
        return None
    if res is None:
        return False
    if isinstance(res, dict):
        for k in ("serviceable", "is_serviceable", "deliverable", "ok"):
            if k in res:
                return res if res[k] else False
        return res
    return True


async def _advance_slot(cid, conv, ship, st, lang, ctx, out, client) -> list[str]:
    day = date.fromisoformat(st["day"]) if st.get("day") else None
    slot = st.get("slot")
    if day and (day not in allowed_dates()):
        st.pop("day", None)
        st["stage"] = "await_choice"
        db.update_conversation(cid, state=st, status="open")
        db.timeline_add(conv["awb"], "date_rejected", {"date": day.isoformat()}, cid)
        _say(cid, out, "bad_day", lang, ctx)
        return out
    if day and slot and not slot_valid(day, slot):
        st.pop("slot", None)
        db.update_conversation(cid, state=st)
        _say(cid, out, "ask_slot_time", lang, ctx, date=i18n.human_date(day, lang))
        return out
    if day and not slot:
        st["stage"] = "await_choice"
        db.update_conversation(cid, state=st, status="open")
        _say(cid, out, "ask_slot_time", lang, ctx, date=i18n.human_date(day, lang))
        return out
    if slot and not day:
        st["stage"] = "await_choice"
        db.update_conversation(cid, state=st, status="open")
        _say(cid, out, "ask_slot_day", lang, ctx, slot=i18n.slot_name(slot, lang))
        return out
    st["pending"] = {"action": "reattempt", "date": day.isoformat(), "slot": slot}
    st["stage"] = "confirm"
    db.update_conversation(cid, state=st, status="awaiting_confirm")
    return _reconfirm(cid, st, lang, ctx, out)


def _reconfirm(cid, st, lang, ctx, out) -> list[str]:
    p = st["pending"]
    conv = db.get_conversation(cid)
    ship = db.get_shipment(conv["awb"])
    if not brands.allows(ship.get("brand"), p["action"]):
        st.pop("pending", None)
        st["stage"] = "done"
        db.update_conversation(cid, state=st, status="needs_ops")
        db.timeline_add(conv["awb"], "handed_to_ops", {"why": f"brand policy: bot may not do {p['action']}"}, cid)
        _say(cid, out, "handoff_policy", lang, ctx)
        return out
    if p["action"] == "reattempt":
        _say(cid, out, "confirm_slot", lang, ctx, date=i18n.human_date(date.fromisoformat(p["date"]), lang),
             slot=i18n.slot_name(p["slot"], lang))
    elif p["action"] == "address":
        _say(cid, out, "confirm_address", lang, ctx, line1=p["line1"], landmark=p["landmark"] or "-",
             city=p["city"], pincode=p["pincode"])
    elif p["action"] == "payment_mode":
        _say(cid, out, "confirm_prepaid", lang, ctx)
    elif p["action"] == "rto":
        _say(cid, out, "confirm_rto", lang, ctx)
    return out


# ---------------------------------------------------------------- execute (write-back)

async def _execute(cid, conv, ship, st, lang, ctx, out, client) -> list[str]:
    p = dict(st["pending"])
    action = p.pop("action")
    awb = conv["awb"]
    if action == "reattempt":
        payload = {"date": p["date"], "slot": p["slot"], "note": "Customer confirmed new slot on chat"}
    elif action == "address":
        payload = {"line1": p["line1"], "landmark": p.get("landmark") or "", "city": p.get("city") or "",
                   "pincode": p["pincode"]}
    elif action == "payment_mode":
        payload = {"mode": "prepaid"}
    else:
        payload = {"reason": p.get("why") or "customer_does_not_want"}

    if client is None:
        res = {"ok": False, "state": "uncertain", "detail": "no TMS client"}
    else:
        res = await writeback.apply(client, awb=awb, ndr_id=conv["ndr_id"], action=action, payload=payload,
                                    conversation_id=cid)

    outcome_name = {"reattempt": "reattempt", "address": "address_update", "payment_mode": "prepaid",
                    "rto": "rto"}[action]
    if res["ok"]:
        st["stage"] = "done"
        st.pop("pending", None)
        db.update_conversation(cid, state=st, status="resolved", outcome=outcome_name, outcome_data=payload,
                               resolved_at=db.now())
        if action == "reattempt":
            key = "done_slot" if (ship.get("payment_mode") or "COD").upper() == "COD" and not st.get("prepaid") else "done_slot_prepaid"
            _say(cid, out, key, lang, ctx, date=i18n.human_date(date.fromisoformat(payload["date"]), lang),
                 slot=i18n.slot_name(payload["slot"], lang))
        elif action == "address":
            # After an address fix the customer may still book a time: keep the chat open for that.
            st["stage"] = "await_choice"
            st["address_done"] = True
            db.update_conversation(cid, state=st)
            _say(cid, out, "done_address", lang, ctx)
        elif action == "payment_mode":
            st["prepaid"] = True
            db.update_conversation(cid, state=st)
            _say(cid, out, "done_prepaid", lang, ctx)
        else:
            _say(cid, out, "done_rto", lang, ctx)
        return out

    if res["state"] == "skipped":
        st["stage"] = "done"
        db.update_conversation(cid, state=st, status="resolved")
        _say(cid, out, "already_done", lang, ctx)
        return out
    if res["state"] == "rejected":
        st.pop("pending", None)
        if action == "reattempt":
            st.pop("day", None); st.pop("slot", None)
            st["stage"] = "await_choice"
            db.update_conversation(cid, state=st, status="open")
            _say(cid, out, "bad_day", lang, ctx)
            return out
        if action == "address":
            a = st.get("addr", {})
            bad = a.pop("pincode", p.get("pincode"))
            a.pop("pin_ok", None)
            st["stage"] = "await_pincode"
            db.update_conversation(cid, state=st, status="open")
            _say(cid, out, "unserviceable_pincode", lang, ctx, pincode=bad)
            return out
    # uncertain or other failure: hand to the desk, keep the pending intent for the retry sweep
    st["stage"] = "done"
    db.update_conversation(cid, state=st, status="needs_ops", outcome=outcome_name, outcome_data=payload)
    db.timeline_add(awb, "handed_to_ops", {"why": f"write-back {res['state']}"}, cid)
    _say(cid, out, "tms_error", lang, ctx)
    return out


# ---------------------------------------------------------------- reminders

def due_reminders(now: Optional[float] = None, force: bool = False) -> list[tuple[str, str]]:
    """Returns [(conversation_id, 'reminder'|'call'|'handoff')] that are due.
    Silent customer: one chat reminder -> one voice call -> hand to the desk."""
    now = now or db.now()
    out = []
    for r in db.q("""SELECT id, last_bot_at, last_customer_at, reminders_sent, status, human_takeover, call_state
                     FROM conversations WHERE status IN ('open','awaiting_confirm') AND human_takeover=0"""):
        silent_since = r["last_bot_at"] or 0
        replied_after = r["last_customer_at"] and r["last_customer_at"] >= silent_since
        if replied_after:
            continue
        waited = now - silent_since
        if r["reminders_sent"] == 0 and (force or waited >= settings.reminder_after_s):
            out.append((r["id"], "reminder"))
        elif r["reminders_sent"] >= 1 and (force or waited >= settings.handoff_after_reminder_s):
            if (r["call_state"] or "none") == "none" and settings.enable_voice:
                out.append((r["id"], "call"))
            elif r["call_state"] != "active":
                out.append((r["id"], "handoff"))
    return out


def ring(cid: str, by: str = "auto") -> bool:
    """Start a voice call to the customer (the browser rings; the same agent handles the call)."""
    conv = db.get_conversation(cid)
    ship = db.get_shipment(conv["awb"])
    if ship.get("opted_out") or conv["status"] in ("opted_out", "closed"):
        return False
    db.update_conversation(cid, call_state="ringing", last_bot_at=db.now())
    db.timeline_add(conv["awb"], "voice_call_ringing", {"by": by}, cid)
    return True


def call_event(cid: str, event: str) -> None:
    conv = db.get_conversation(cid)
    state = {"answer": "active", "decline": "missed", "end": "ended", "missed": "missed"}[event]
    db.update_conversation(cid, call_state=state)
    db.timeline_add(conv["awb"], f"voice_call_{state}", {}, cid)


def send_reminder(cid: str) -> Optional[str]:
    conv = db.get_conversation(cid)
    ship = db.get_shipment(conv["awb"])
    if ship.get("opted_out") or conv["status"] in ("opted_out", "closed", "resolved"):
        return None
    if conv["reminders_sent"] >= 1:
        return None
    lang = conv["language"]
    text = i18n.t("reminder", lang, **_ctx(ship, lang))
    db.add_message(cid, "bot", text)
    db.update_conversation(cid, reminders_sent=1, last_bot_at=db.now())
    db.timeline_add(conv["awb"], "reminder_sent", {}, cid)
    return text


def hand_off(cid: str) -> None:
    conv = db.get_conversation(cid)
    if conv.get("call_state") == "ringing":
        db.update_conversation(cid, call_state="missed")
        db.timeline_add(conv["awb"], "voice_call_missed", {}, cid)
    no_reply = conv["first_customer_reply_at"] is None
    db.update_conversation(cid, status="needs_ops", outcome=conv["outcome"] or ("no_reply" if no_reply else "stalled"))
    db.timeline_add(conv["awb"], "handed_to_ops", {"why": "no reply after reminder" if no_reply else "stalled"}, cid)
