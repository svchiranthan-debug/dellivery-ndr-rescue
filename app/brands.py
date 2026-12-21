"""Per-brand configuration: which actions the bot may take, languages, tone, ops contact.

Loaded from config/brands.json (override path with BRANDS_FILE). Unknown brands get `_default`.
"""
import json
import os
from functools import lru_cache
from pathlib import Path

PATH = Path(os.getenv("BRANDS_FILE", Path(__file__).resolve().parent.parent / "config" / "brands.json"))


@lru_cache(maxsize=1)
def _all() -> dict:
    try:
        return json.loads(PATH.read_text())
    except Exception:
        return {"_default": {"allowed_actions": ["reattempt", "address", "payment_mode", "rto"],
                             "languages": ["en", "hi", "hinglish", "ta", "kn"], "tone": "warm"}}


def get(brand: str | None) -> dict:
    d = dict(_all().get("_default", {}))
    d.update(_all().get(brand or "", {}))
    return d


def allows(brand: str | None, action: str) -> bool:
    return action in get(brand).get("allowed_actions", [])


def language_for(brand: str | None, lang: str) -> str:
    langs = get(brand).get("languages") or ["en"]
    if lang in langs:
        return lang
    if lang == "hinglish" and "hi" in langs:
        return "hi"
    return "en" if "en" in langs else langs[0]
