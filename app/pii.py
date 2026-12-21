"""PII masking for anything that leaves our process (LLM prompts) or lands in logs.

Legal asked for: no customer phone numbers or addresses in third-party AI logs.
We mask phones, emails, pincodes, house/flat numbers and the customer's name, and
replace any address-looking span with a placeholder. Address *parsing* never goes to
an LLM: it is done locally in nlu.py.
"""
import re
from typing import Optional

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PIN = re.compile(r"(?<!\d)\d{5,7}(?!\d)")
UPI = re.compile(r"\b[\w.-]+@(?:ok\w+|ybl|ibl|axl|upi|paytm|apl)\b", re.I)
HOUSE = re.compile(
    r"\b(?:flat|house|h\.?\s?no\.?|plot|door|block|apt|apartment|#)\s*[-:#]?\s*[A-Z]?-?\d+[A-Z]?\b"
    r"|\b[A-Z]-\d+\b",
    re.I,
)
ADDRESS_HINT = re.compile(
    r"(sector|nagar|colony|road|street|lane|cross|main|apartments?|layout|extension|phase|block|"
    r"marg|gali|mohalla|vihar|enclave|society|tower|floor)",
    re.I,
)


def mask(text: str, name: Optional[str] = None) -> str:
    if not text:
        return text
    t = EMAIL.sub("[EMAIL]", text)
    t = UPI.sub("[UPI]", t)
    t = PHONE.sub("[PHONE]", t)
    t = HOUSE.sub("[HOUSE_NO]", t)
    t = PIN.sub("[PINCODE]", t)
    if name:
        for part in {p for p in re.split(r"\s+", name) if len(p) > 2}:
            t = re.sub(re.escape(part), "[NAME]", t, flags=re.I)
    # Any comma-separated chunk that looks like an address line is replaced wholesale.
    chunks = t.split(",")
    if len(chunks) > 1 and sum(bool(ADDRESS_HINT.search(c)) or "[HOUSE_NO]" in c for c in chunks) >= 1:
        chunks = ["[ADDRESS]" if (ADDRESS_HINT.search(c) or "[HOUSE_NO]" in c) else c for c in chunks]
        t = ",".join(chunks)
    return t


def mask_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    return phone[:2] + "******" + phone[-2:] if len(phone) >= 6 else "****"
