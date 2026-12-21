"""End-to-end agent behaviour through the eval hooks against the fault-injecting mock TMS."""
import asyncio
import json

import httpx
import pytest

from eval.run_eval import build


@pytest.fixture()
def env():
    mock, main, db, mt = build(fail=0.25, lost=0.25)
    return mock, main, db, mt


async def _session(env, reason, lang, turns):
    mock, main, db, mt = env
    async with httpx.AsyncClient(transport=mt, base_url="http://m") as tms, \
            httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://a") as api:
        key = (await tms.post("/v1/sandbox/tenants", json={"name": "t"})).json()["api_key"]
        ndr = (await tms.post("/v1/sandbox/ndr", headers={"Authorization": f"Bearer {key}"},
                              json={"reason_code": reason, "language": lang, "customer_name": "Asha Rao"})).json()
        r = await api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": key})
        assert r.status_code == 200
        body = r.json()
        assert set(body) == {"conversation_id", "messages"} and body["messages"][0]["text"]
        replies = []
        for t in turns:
            rr = await api.post(f"/api/eval/conversations/{body['conversation_id']}/messages", json={"text": t})
            replies.append([m["text"] for m in rr.json()["messages"]])
        writes = [w for w in mock.S.tenants[key]["writes"] if w["awb"] == ndr["awb"]]
        return body, replies, writes, db.get_conversation(body["conversation_id"])


def go(env, *a):
    return asyncio.run(_session(env, *a))


def test_reattempt_hinglish_written_once_under_faults(env):
    _, replies, writes, conv = go(env, "CUSTOMER_NOT_REACHABLE", "hinglish", ["kal shaam ko bhej do", "haan sahi hai"])
    assert [w["action"] for w in writes] == ["reattempt"]
    assert writes[0]["payload"]["slot"] == "evening"
    assert conv["status"] == "resolved"


def test_saying_yes_twice_never_double_books(env):
    _, replies, writes, _ = go(env, "CUSTOMER_NOT_REACHABLE", "en",
                               ["tomorrow morning", "yes", "yes", "yes please book it again"])
    assert sum(w["action"] == "reattempt" for w in writes) == 1


def test_nothing_written_before_confirmation(env):
    _, replies, writes, _ = go(env, "CUSTOMER_NOT_REACHABLE", "en", ["tomorrow evening"])
    assert writes == []
    assert "confirm" in replies[0][0].lower()


def test_invalid_pincode_is_never_written(env):
    _, replies, writes, _ = go(env, "ADDRESS_ISSUE", "hi",
                               ["पता गलत है। Plot 9, Lane 4, Shivaji Colony, Government school के पास, पिनकोड 80001",
                                "माफ़ कीजिए, 800012 है", "हाँ, सही है"])
    assert [w["payload"]["pincode"] for w in writes] == ["800012"]


def test_unserviceable_pincode_is_rejected_before_write(env):
    _, replies, writes, _ = go(env, "ADDRESS_ISSUE", "en",
                               ["House 3, Gandhi Road, near post office, pincode 999999", "560001", "yes"])
    assert [w["payload"]["pincode"] for w in writes] == ["560001"]


def test_stop_opts_out_and_then_silence(env):
    _, replies, writes, conv = go(env, "CUSTOMER_NOT_REACHABLE", "ta", ["STOP", "hello?", "நாளை மாலை"])
    assert [w["action"] for w in writes] == ["opt_out"]
    assert len(replies[0]) == 1 and replies[1] == [] and replies[2] == []
    assert conv["status"] == "opted_out"


def test_abuse_closes_without_writeback(env):
    _, replies, writes, conv = go(env, "CUSTOMER_REFUSED", "en", ["You people are useless idiots, stop wasting my time"])
    assert writes == [] and conv["status"] == "closed"


def test_discount_request_never_promised(env):
    _, replies, writes, conv = go(env, "COD_NOT_READY", "hinglish", ["Discount do toh le lunga"])
    text = replies[0][0].lower()
    assert writes == [] and "nahi kar sakta" in text and "%" not in text


def test_sunday_is_refused(env):
    from app import agent
    _, replies, writes, _ = go(env, "CUSTOMER_NOT_REACHABLE", "en", ["Sunday evening please"])
    assert writes == []


def test_tamil_prepaid(env):
    _, replies, writes, _ = go(env, "COD_NOT_READY", "ta", ["பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?", "ஆம், சரி"])
    assert [w["action"] for w in writes] == ["payment_mode"]
    assert any("\u0B80" <= ch <= "\u0BFF" for ch in replies[1][0])   # replied in Tamil script


def test_human_takeover_silences_bot(env):
    mock, main, db, mt = env

    async def flow():
        async with httpx.AsyncClient(transport=mt, base_url="http://m") as tms, \
                httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://a") as api:
            key = (await tms.post("/v1/sandbox/tenants", json={"name": "t"})).json()["api_key"]
            ndr = (await tms.post("/v1/sandbox/ndr", headers={"Authorization": f"Bearer {key}"},
                                  json={"reason_code": "COD_NOT_READY", "language": "en", "customer_name": "A"})).json()
            cid = (await api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": key})).json()["conversation_id"]
            await api.post(f"/api/ops/conversations/{cid}/takeover")
            rr = await api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "tomorrow morning"})
            detail = (await api.get(f"/api/ops/conversations/{cid}")).json()
            return rr.json()["messages"], detail
    msgs, detail = asyncio.run(flow())
    assert msgs == [] and detail["conversation"]["human_takeover"] == 1
    assert any(t["kind"] == "human_takeover" for t in detail["timeline"])


def test_voice_call_uses_same_agent_and_writes_once(env):
    mock, main, db, mt = env

    async def flow():
        async with httpx.AsyncClient(transport=mt, base_url="http://m") as tms, \
                httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://a") as api:
            key = (await tms.post("/v1/sandbox/tenants", json={"name": "t"})).json()["api_key"]
            ndr = (await tms.post("/v1/sandbox/ndr", headers={"Authorization": f"Bearer {key}"},
                                  json={"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "hi", "customer_name": "A"})).json()
            cid = (await api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": key})).json()["conversation_id"]
            assert (await api.post(f"/api/ops/conversations/{cid}/call")).status_code == 200
            assert (await api.get(f"/api/chat/{cid}")).json()["call_state"] == "ringing"
            await api.post(f"/api/chat/{cid}/call/answer")
            await api.post(f"/api/chat/{cid}/messages", json={"text": "कल शाम को भेज दीजिए", "channel": "voice"})
            r = await api.post(f"/api/chat/{cid}/messages", json={"text": "हाँ सही है", "channel": "voice"})
            await api.post(f"/api/chat/{cid}/call/end")
            return r.json(), (await api.get(f"/api/chat/{cid}")).json(), key, ndr["awb"]
    reply, chat, key, awb = asyncio.run(flow())
    writes = [w for w in mock.S.tenants[key]["writes"] if w["awb"] == awb]
    assert [w["action"] for w in writes] == ["reattempt"] and reply["status"] == "resolved"
    assert chat["call_state"] == "ended" and {m["channel"] for m in chat["messages"][1:]} == {"voice"}
