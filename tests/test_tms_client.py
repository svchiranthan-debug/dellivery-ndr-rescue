"""TMS client behaviour under the failures Karan warned about."""
import asyncio
import json
import time

import httpx
import pytest

from app.tms.client import TMSClient, TMSRejected, TMSUnavailable, idempotency_key


def make(handler, **kw):
    return TMSClient("sk_test", base_url="http://tms", transport=httpx.MockTransport(handler),
                     base_delay=0.001, max_delay=0.005, **kw)


def run(coro):
    return asyncio.run(coro)


def test_retries_5xx_then_succeeds():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(500) if calls["n"] < 3 else httpx.Response(200, json={"awb": "A1"})
    c = make(h)
    assert run(c.get_shipment("A1")) == {"awb": "A1"}
    assert calls["n"] == 3


def test_gives_up_after_max_attempts():
    c = make(lambda req: httpx.Response(503), max_attempts=3)
    with pytest.raises(TMSUnavailable):
        run(c.get_shipment("A1"))
    assert c.calls == 3


def test_429_honours_retry_after():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return httpx.Response(200, json={"ok": True})
    c = make(h)
    t0 = time.monotonic()
    run(c.get_shipment("A1"))
    assert time.monotonic() - t0 >= 0.9


def test_pagination_reads_every_page():
    pages = {1: ([{"awb": f"A{i}"} for i in range(50)], 2), 2: ([{"awb": f"B{i}"} for i in range(50)], 3),
             3: ([{"awb": "C0"}], None)}

    def h(req):
        p = int(req.url.params["page"])
        items, nxt = pages[p]
        return httpx.Response(200, json={"data": items, "next_page": nxt})
    c = make(h)

    async def collect():
        return [x async for x in c.iter_ndrs()]
    got = run(collect())
    assert len(got) == 101 and got[-1]["awb"] == "C0"


def test_write_reuses_idempotency_key_on_retry_after_lost_response():
    """The write lands, the response is lost (500); the retry must carry the same key."""
    seen_keys, applied = [], set()

    def h(req):
        k = req.headers.get("Idempotency-Key")
        seen_keys.append(k)
        if k in applied:
            return httpx.Response(200, json={"ok": True, "replayed": True})
        applied.add(k)
        return httpx.Response(500)          # committed, response lost
    c = make(h)
    key = idempotency_key("A1", "reattempt", {"date": "2026-12-22", "slot": "evening"}, "NDR1")
    res = run(c.write("A1", "reattempt", {"date": "2026-12-22", "slot": "evening"}, key))
    assert res["status"] == 200
    assert len(set(seen_keys)) == 1 and len(applied) == 1


def test_409_counts_as_already_applied():
    c = make(lambda req: httpx.Response(409, json={"error": "duplicate"}))
    res = run(c.write("A1", "rto", {"reason": "x"}, "k"))
    assert res["deduped"] is True


def test_422_is_not_retried():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(422, json={"error": "date must be today to 3 days ahead"})
    c = make(h)
    with pytest.raises(TMSRejected):
        run(c.write("A1", "reattempt", {"date": "2027-01-30", "slot": "morning"}, "k"))
    assert calls["n"] == 1


def test_idempotency_key_is_stable_and_specific():
    a = idempotency_key("A1", "reattempt", {"date": "2026-12-22", "slot": "evening"}, "N1")
    b = idempotency_key("A1", "reattempt", {"slot": "evening", "date": "2026-12-22"}, "N1")
    c = idempotency_key("A1", "reattempt", {"date": "2026-12-23", "slot": "evening"}, "N1")
    assert a == b and a != c


def test_rate_limiter_spaces_requests():
    from app.tms import client as mod
    b = mod.TokenBucket(per_min=120)    # 2/sec
    b.tokens = 0

    async def take3():
        t0 = time.monotonic()
        for _ in range(3):
            await b.take()
        return time.monotonic() - t0
    assert run(take3()) >= 1.2


def test_readback_uses_real_shipment_shape():
    from app.writeback import _looks_applied
    ship = {"awb": "A", "status": "NDR", "payment_mode": "COD", "opted_out": False, "next_attempt": None,
            "address": {"line1": "Flat 302, Shanti Apartments, Sector 21", "landmark": "SBI ATM", "city": "Mumbai",
                        "pincode": "560038"},
            "timeline": [{"event": "DELIVERY_FAILED", "detail": "ADDRESS_ISSUE"}]}
    assert not _looks_applied(ship, "opt_out", {})
    assert not _looks_applied(ship, "payment_mode", {"mode": "prepaid"})
    assert not _looks_applied(ship, "rto", {"reason": "x"})
    assert not _looks_applied(ship, "reattempt", {"date": "2026-12-22", "slot": "evening"})
    assert _looks_applied(ship, "address", {"line1": "Flat 302, Shanti Apartments, Sector 21", "pincode": "560038"})
    ship2 = dict(ship, opted_out=True, payment_mode="PREPAID", status="RTO_INITIATED",
                 next_attempt={"date": "2026-12-22", "slot": "evening"})
    assert _looks_applied(ship2, "opt_out", {}) and _looks_applied(ship2, "payment_mode", {"mode": "prepaid"})
    assert _looks_applied(ship2, "rto", {}) and _looks_applied(ship2, "reattempt", {"date": "2026-12-22", "slot": "evening"})
