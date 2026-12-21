"""Optional LLM fallback for understanding messages the rules can't place.

Design choices:
- The LLM only *classifies*. It never writes text the customer sees, so it can't promise a
  discount or leak data in a reply. Replies come from i18n.py templates.
- Input is masked with pii.mask() first: no phone numbers, pincodes, house numbers or
  addresses reach the provider (Legal's requirement). Address parsing stays local.
- Off by default (LLM_PROVIDER=none); the rules cover the pilot pack. Tokens are counted
  so cost per rescued shipment includes them.
"""
import json
import logging
import re
from typing import Optional

import httpx

from .config import settings
from .pii import mask

log = logging.getLogger("llm")

PROMPT = """You classify one customer chat message about a failed COD parcel delivery in India.
Languages: English, Hindi, Hinglish (Roman Hindi), Tamil or Kannada. Personal data has been masked.
Context: failure reason = {reason}; the bot last asked: {last_q}
Message: <<<{msg}>>>
Return ONLY compact JSON with keys:
intent: one of reattempt, address_update, prepaid, rto, opt_out, abuse, discount_request, off_topic, yes, no, unclear
day_offset: integer 0-6 days from today if a delivery day is mentioned else null
weekday: monday..sunday if a weekday is named else null
slot: morning|afternoon|evening|null"""

VALID = {"reattempt", "address_update", "prepaid", "rto", "opt_out", "abuse", "discount_request", "off_topic",
         "yes", "no", "unclear"}


def enabled() -> bool:
    return (settings.llm_provider == "gemini" and bool(settings.gemini_api_key)) or \
           (settings.llm_provider == "anthropic" and bool(settings.anthropic_api_key))


async def classify(text: str, reason: str, last_q: str, customer_name: Optional[str] = None) -> tuple[Optional[dict], int]:
    """Returns (result, tokens_used). Never raises."""
    if not enabled():
        return None, 0
    prompt = PROMPT.format(reason=reason, last_q=last_q[:200], msg=mask(text, customer_name)[:500])
    try:
        if settings.llm_provider == "gemini":
            model = settings.llm_model or "gemini-2.0-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            async with httpx.AsyncClient(timeout=12) as c:
                r = await c.post(url, params={"key": settings.gemini_api_key}, json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})
            r.raise_for_status()
            data = r.json()
            out = data["candidates"][0]["content"]["parts"][0]["text"]
            tokens = int(data.get("usageMetadata", {}).get("totalTokenCount", 0))
        else:
            model = settings.llm_model or "claude-haiku-4-5"
            async with httpx.AsyncClient(timeout=12) as c:
                r = await c.post("https://api.anthropic.com/v1/messages", headers={
                    "x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"}, json={
                    "model": model, "max_tokens": 120, "temperature": 0,
                    "messages": [{"role": "user", "content": prompt}]})
            r.raise_for_status()
            data = r.json()
            out = data["content"][0]["text"]
            u = data.get("usage", {})
            tokens = int(u.get("input_tokens", 0)) + int(u.get("output_tokens", 0))
        m = re.search(r"\{.*\}", out, re.S)
        res = json.loads(m.group(0)) if m else None
        if not res or res.get("intent") not in VALID:
            return None, tokens
        return res, tokens
    except Exception as e:   # network, quota, bad JSON: fall back to rules' answer
        log.warning("llm classify failed: %s", type(e).__name__)
        return None, 0
