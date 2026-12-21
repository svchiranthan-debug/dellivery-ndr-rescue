"""Client for the Dellivery TMS sandbox.

What the TMS does to us (from the kick-off call and docs) and what this client does about it:
- 30 requests/min per key, 429 + Retry-After  -> per-key token bucket, honour Retry-After
- random 500s, slow                            -> retry 5xx/timeouts/connection errors with
                                                  exponential backoff + full jitter
- paginated NDR feed (next_page null at end)   -> async iterator over every page
- write retried by a vendor = double booking   -> every write carries an Idempotency-Key that
                                                  is derived from the business intent, so a retry
                                                  (ours, or after a crash) reuses the same key
- a write can succeed while its response is    -> same key on retry; 409/duplicate treated as
  lost                                            success; if we still don't know, read the
                                                  shipment and look for the change
"""
import asyncio
import hashlib
import json
import logging
import random
import time
from typing import Any, AsyncIterator, Optional

import httpx

from ..config import settings

log = logging.getLogger("tms")

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class TMSError(Exception):
    def __init__(self, msg: str, status: Optional[int] = None, body: Any = None):
        super().__init__(msg)
        self.status = status
        self.body = body


class TMSRejected(TMSError):
    """4xx that retrying will not fix (bad date, unserviceable pincode, ...)."""


class TMSUnavailable(TMSError):
    """Gave up after retries; outcome of a write is unknown."""


class TokenBucket:
    def __init__(self, per_min: int):
        self.capacity = max(1, per_min)
        self.tokens = float(self.capacity)
        self.rate = self.capacity / 60.0
        self.updated = time.monotonic()
        self.blocked_until = 0.0
        self.lock = asyncio.Lock()

    async def take(self) -> None:
        async with self.lock:
            while True:
                now = time.monotonic()
                if now < self.blocked_until:
                    await asyncio.sleep(self.blocked_until - now)
                    continue
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await asyncio.sleep((1 - self.tokens) / self.rate)

    def back_off(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)
        self.tokens = 0


_buckets: dict[str, TokenBucket] = {}


def bucket_for(key: str) -> TokenBucket:
    k = hashlib.sha256(key.encode()).hexdigest()[:16]
    if k not in _buckets:
        _buckets[k] = TokenBucket(settings.tms_rate_per_min)
    return _buckets[k]


def key_ref(key: str) -> str:
    """Non-reversible reference to a key for storage/logging."""
    return "k_" + hashlib.sha256(key.encode()).hexdigest()[:10]


def idempotency_key(awb: str, action: str, payload: dict, scope: str = "") -> str:
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return "dlv-" + hashlib.sha256(f"{scope}|{awb}|{action}|{canon}".encode()).hexdigest()[:40]


def _items(body: Any) -> list:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for k in ("data", "items", "results", "ndrs", "ndr", "events", "records"):
            v = body.get(k)
            if isinstance(v, list):
                return v
    return []


class TMSClient:
    def __init__(self, api_key: str, base_url: Optional[str] = None,
                 transport: Optional[httpx.AsyncBaseTransport] = None,
                 max_attempts: Optional[int] = None, base_delay: float = 0.5, max_delay: float = 8.0):
        if not api_key:
            raise ValueError("TMS api key required")
        self.key = api_key
        self.base = (base_url or settings.tms_base_url).rstrip("/")
        self.bucket = bucket_for(api_key)
        self.max_attempts = max_attempts or settings.tms_max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.calls = 0
        self._client = httpx.AsyncClient(
            base_url=self.base, timeout=settings.tms_timeout_s, transport=transport,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        )

    async def aclose(self):
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        await self.aclose()

    # ------------------------------------------------------------------ core
    async def _request(self, method: str, path: str, *, params=None, json_body=None,
                       idem_key: Optional[str] = None) -> tuple[int, Any]:
        headers = {}
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        last_err: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            await self.bucket.take()
            self.calls += 1
            try:
                r = await self._client.request(method, path, params=params, json=json_body, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_err = e
                log.warning("tms %s %s attempt %d transport error: %s", method, path, attempt, type(e).__name__)
                await self._sleep(attempt)
                continue
            body = self._body(r)
            if r.status_code == 429:
                ra = self._retry_after(r)
                self.bucket.back_off(ra)
                log.warning("tms 429 on %s %s, backing off %.1fs", method, path, ra)
                last_err = TMSError("rate limited", 429, body)
                continue
            if r.status_code in RETRY_STATUS:
                last_err = TMSError(f"tms {r.status_code}", r.status_code, body)
                log.warning("tms %s %s attempt %d -> %d", method, path, attempt, r.status_code)
                await self._sleep(attempt)
                continue
            return r.status_code, body
        raise TMSUnavailable(f"{method} {path} failed after {self.max_attempts} attempts: {last_err}",
                             getattr(last_err, "status", None), getattr(last_err, "body", None))

    async def _sleep(self, attempt: int):
        cap = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        await asyncio.sleep(random.uniform(cap / 2, cap))

    @staticmethod
    def _retry_after(r: httpx.Response) -> float:
        try:
            return max(0.5, float(r.headers.get("Retry-After", "2")))
        except ValueError:
            return 2.0

    @staticmethod
    def _body(r: httpx.Response) -> Any:
        try:
            return r.json()
        except Exception:
            return r.text

    async def _get(self, path: str, params=None) -> Any:
        status, body = await self._request("GET", path, params=params)
        if status == 404:
            return None
        if status >= 400:
            raise TMSRejected(f"GET {path} -> {status}", status, body)
        return body

    # ------------------------------------------------------------------ reads
    async def iter_ndrs(self, status: str = "open", per_page: int = 50) -> AsyncIterator[dict]:
        page: Optional[int] = 1
        seen_pages = set()
        while page and page not in seen_pages:
            seen_pages.add(page)
            body = await self._get("/v1/ndr", {"status": status, "page": page, "per_page": per_page})
            for item in _items(body):
                yield item
            nxt = body.get("next_page") if isinstance(body, dict) else None
            page = int(nxt) if nxt not in (None, "", False) else None

    async def get_ndr(self, awb: str) -> Optional[dict]:
        body = await self._get("/v1/ndr", {"awb": awb})
        items = _items(body)
        if items:
            # newest NDR for this awb
            return sorted(items, key=lambda x: x.get("attempted_at") or "")[-1]
        if isinstance(body, dict) and body.get("awb"):
            return body
        return None

    async def get_shipment(self, awb: str) -> Optional[dict]:
        return await self._get(f"/v1/shipments/{awb}")

    async def pincode(self, pin: str) -> Optional[dict]:
        return await self._get(f"/v1/pincodes/{pin}")

    # ------------------------------------------------------------------ writes
    async def write(self, awb: str, action: str, payload: dict, idem_key: str) -> dict:
        path = {
            "reattempt": f"/v1/shipments/{awb}/reattempt",
            "address": f"/v1/shipments/{awb}/address",
            "payment_mode": f"/v1/shipments/{awb}/payment-mode",
            "rto": f"/v1/shipments/{awb}/rto",
            "opt_out": f"/v1/shipments/{awb}/opt-out",
        }[action]
        status, body = await self._request("POST", path, json_body=payload, idem_key=idem_key)
        if status in (200, 201, 202, 204):
            return {"status": status, "body": body, "deduped": False}
        if status == 409:
            # Already applied with this Idempotency-Key (our earlier attempt whose response was lost)
            return {"status": status, "body": body, "deduped": True}
        raise TMSRejected(f"POST {path} -> {status}", status, body)

    # ------------------------------------------------------------------ misc
    async def register_webhook(self, url: str) -> Any:
        status, body = await self._request("POST", "/v1/webhooks", json_body={"url": url},
                                           idem_key=idempotency_key("-", "webhook", {"url": url}))
        return body

    async def sandbox_ndr(self, reason_code: str, language: str, customer_name: str) -> Any:
        status, body = await self._request("POST", "/v1/sandbox/ndr",
                                           json_body={"reason_code": reason_code, "language": language,
                                                      "customer_name": customer_name})
        return body


async def create_tenant(name: str, base_url: Optional[str] = None) -> dict:
    async with httpx.AsyncClient(base_url=(base_url or settings.tms_base_url), timeout=20) as c:
        for attempt in range(6):
            r = await c.post("/v1/sandbox/tenants", json={"name": name})
            if r.status_code < 500:
                return r.json()
            await asyncio.sleep(0.5 * 2 ** attempt)
    raise TMSUnavailable("could not create tenant")
