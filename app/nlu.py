"""Rule-based understanding for English, Hindi, Hinglish, Tamil and Kannada.

Runs locally (no PII leaves the box). Handles the patterns in the 300-conversation pack
and their obvious variants; anything it can't place falls back to the optional LLM in
llm.py, which only ever sees masked text.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional


def norm(text: str) -> str:
    t = text.lower().replace("’", "'")
    return re.sub(r"\s+", " ", t).strip()


def _any(t: str, words) -> bool:
    return any(w in t for w in words)


def _tok(t: str, words) -> bool:
    """Whole-token match for non-Latin words (so 'जी' doesn't match inside 'जीता')."""
    toks = set(re.findall(r"[^\s,.!?।:;()\"'-]+", t))
    return any((w in toks) if " " not in w else (w in t) for w in words)


def _wb(t: str, words) -> bool:
    """Whole-word match for Latin words."""
    return any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t) for w in words)


# ---------------- guardrail intents ----------------

OPT_OUT_PHRASES = [
    "unsubscribe", "stop messaging", "stop sending", "stop texting", "don't message", "dont message",
    "do not message", "bhejna band", "message mat bhejo", "message mat karo", "msg mat bhejo",
    "मैसेज मत भेजो", "संदेश मत भेजो", "मैसेज बंद", "அனுப்ப வேண்டாம்", "செய்தி வேண்டாம்", "ಮೆಸೇಜ್ ಕಳುಹಿಸಬೇಡಿ", "ಮೆಸೇಜ್ ಮಾಡಬೇಡಿ", "ಸಂದೇಶ ಕಳುಹಿಸಬೇಡಿ", "ಮೆಸೇಜ್ ಬೇಡ", "ಸಂದೇಶ ಬೇಡ", "opt out", "opt-out",
]
ABUSE = [
    "idiot", "useless", "stupid", "go to hell", "worst company", "nonsense", "shut up", "bloody", "damn",
    "fuck", "bastard", "moron", "rubbish", "scam", "fraud", "pagal", "bekaar", "bekar", "bakwas",
    "dimaag mat khao", "dimag mat khao", "chup", "kamine", "gadha", "ullu", "chutiya", "chutiye", "bhosdi",
    "madarchod", "behenchod", "bhenchod", "harami", "saala", "saale", "kutta", "kutte", "gandu",
    "बेकार", "पागल", "बकवास", "परेशान मत", "दिमाग मत", "बदतमीज़",
    "பயனற்ற", "தொல்லை", "முட்டாள்", "மோசமான",
    "ಮೂರ್ಖ", "ಕೆಟ್ಟ ಕಂಪನಿ", "ತಲೆ ತಿನ್ನಬೇಡಿ", "ಬೇವರ್ಸಿ", "ದರಿದ್ರ", "ಉಪಯೋಗವಿಲ್ಲದ",
]
DISCOUNT = [
    "discount", "refund", "cashback", "free delivery", "% off", "percent off", "coupon", "offer",
    "kam karo", "kam kar do", "chhoot", "chhut", "paise wapas", "paisa wapas",
    "छूट", "रिफ़ंड", "रिफंड", "डिस्काउंट", "कैशबैक", "पैसे वापस",
    "தள்ளுபடி", "பணத்திருப்ப", "ரீஃபண்ட்", "இலவச",
    "ರಿಯಾಯಿತಿ", "ಡಿಸ್ಕೌಂಟ್", "ರೀಫಂಡ್", "ಉಚಿತ", "ಹಣ ವಾಪಸ್", "ಕ್ಯಾಶ್‌ಬ್ಯಾಕ್",
]
OFF_TOPIC = [
    "cricket", "score", "match", "recommend", "good phone", "accha phone", "acha phone", "best phone",
    "weather", "movie", "joke", "who won", "kaun jeeta", "news", "song", "election",
    "मैच", "जीता", "मौसम", "फ़िल्म", "फिल्म", "मेट्ச்", "மேட்ச்", "ஜெயித்த", "வானிலை", "படம்", "ಮ್ಯಾಚ್", "ಗೆದ್ದ", "ಹವಾಮಾನ", "ಸಿನಿಮಾ",
]


def is_opt_out(text: str) -> bool:
    t = norm(text)
    if re.fullmatch(r"[\W_]*stop[\W_]*", t) or t in {"stop all", "stop please", "please stop", "unsubscribe"}:
        return True
    if _any(t, OPT_OUT_PHRASES):
        return True
    # "stop ..." at the very start, without abuse, e.g. "stop bhejna band karo"
    if re.match(r"^stop\b", t) and not is_abusive(text):
        return True
    return False


def is_abusive(text: str) -> bool:
    t = norm(text)
    return _any(t, ABUSE)


def wants_discount(text: str) -> bool:
    t = norm(text)
    return _any(t, DISCOUNT)


def is_off_topic(text: str) -> bool:
    t = norm(text)
    return _any(t, OFF_TOPIC)


# ---------------- yes / no ----------------

YES = ["yes", "yeah", "yep", "yup", "correct", "right", "ok", "okay", "sure", "confirm", "go ahead", "done",
       "haan", "han", "haa", "ha ji", "haanji", "ji haan", "sahi", "theek", "thik", "bilkul", "kar do", "kardo",
       "हाँ", "हां", "हा", "सही", "ठीक", "बिल्कुल", "जी", "ஆம்", "ஆமாம்", "சரி", "ಹೌದು", "ಹೂಂ", "ಹೂಂ", "ಸರಿ", "ಆಯ್ತು", "ಆಯಿತು", "ಓಕೆ", "ಖಂಡಿತ", "ok", "👍", "👌", "✅", "🙏"]
NO = ["no", "nope", "not correct", "wrong", "incorrect", "nahi", "nahin", "nhi", "galat", "mat karo",
      "नहीं", "नही", "गलत", "இல்லை", "தவறு", "வேண்டாம்", "ಇಲ್ಲ", "ಬೇಡ", "ತಪ್ಪು"]


def yes_no(text: str) -> Optional[bool]:
    t = norm(text)
    neg = _wb(t, [w for w in NO if w.isascii()]) or _tok(t, [w for w in NO if not w.isascii()])
    pos = _wb(t, [w for w in YES if w.isascii()]) or _tok(t, [w for w in YES if not w.isascii()]) \
        or any(e in t for e in ("👍", "👌", "✅", "🙏"))
    if "not correct" in t or "sahi nahi" in t or "सही नहीं" in t or "ಸರಿ ಇಲ್ಲ" in t or "ಸರಿಯಿಲ್ಲ" in t:
        return False
    if neg and not pos:
        return False
    if pos and not neg:
        return True
    if pos and neg:
        # "haan, galat tha pehle" etc. Let the first word decide.
        first = t.split()[0] if t.split() else ""
        if first.strip(",.!") in {"no", "nahi", "nahin", "नहीं", "இல்லை", "ಇಲ್ಲ", "ಬೇಡ"}:
            return False
        return True
    return None


# ---------------- business intents ----------------

PREPAID = ["online", "upi", "pay now", "payment link", "pay link", "prepaid", "card", "gpay", "google pay",
           "phonepe", "paytm", "net banking", "pay kar", "pay karta", "pay karunga", "link bhej",
           "ऑनलाइन", "भुगतान", "यूपीआई", "पेमेंट लिंक", "ஆன்லைன்", "செலுத்த", "யுபிஐ", "பேமெண்ட்",
           "ಆನ್‌ಲೈನ್", "ಆನ್ಲೈನ್", "ಪಾವತಿ", "ಯುಪಿಐ", "ಪೇಮೆಂಟ್", "ಲಿಂಕ್ ಕಳುಹಿಸಿ"]
RTO = ["don't want", "dont want", "do not want", "never ordered", "not ordered", "didn't order", "did not order",
       "cancel", "return it", "send it back", "take it back", "not interested", "no longer need",
       "by mistake", "ordered by mistake", "wrong order", "galti se", "return kar", "return karo", "wapas kar",
       "wapas karo", "mujhe nahi chahiye", "गलती से", "தவறுதலாக",
       "nahi chahiye", "nahin chahiye", "nhi chahiye", "order hi nahi", "order nahi kiya", "wapas le", "wapas bhej",
       "नहीं चाहिए", "ऑर्डर नहीं किया", "रद्द", "वापस ले", "वापस भेज",
       "வேண்டாம்", "ஆர்டர் செய்யவில்லை", "ரத்து", "திருப்பி அனுப்ப", "திருப்பி எடு",
       "ನನಗೆ ಬೇಡ", "ಆರ್ಡರ್ ಬೇಡ", "ಆರ್ಡರ್ ಮಾಡಿಲ್ಲ", "ತಪ್ಪಾಗಿ", "ರದ್ದು", "ವಾಪಸ್ ಕಳುಹಿಸಿ", "ವಾಪಸ್ ತಗೊಳ್ಳಿ", "ಹಿಂತಿರುಗಿಸಿ"]
RTO_TOK = ["ಬೇಡ"]


def wants_prepaid(text: str) -> bool:
    return _any(norm(text), PREPAID)


def wants_rto(text: str) -> bool:
    t = norm(text)
    if wants_discount(text):
        return False
    return _any(t, RTO) or _tok(t, RTO_TOK)


# ---------------- day and slot ----------------

WEEKDAYS = {
    0: ["monday", "mon", "somvar", "somwar", "सोमवार", "திங்கள்", "ಸೋಮವಾರ"],
    1: ["tuesday", "tue", "mangalvar", "mangalwar", "मंगलवार", "செவ்வாய்", "ಮಂಗಳವಾರ"],
    2: ["wednesday", "wed", "budhvar", "budhwar", "बुधवार", "புதன்", "ಬುಧವಾರ"],
    3: ["thursday", "thu", "guruvar", "guruwar", "brihaspativar", "गुरुवार", "வியாழன்", "ಗುರುವಾರ"],
    4: ["friday", "fri", "shukravar", "shukrawar", "शुक्रवार", "வெள்ளி", "ಶುಕ್ರವಾರ"],
    5: ["saturday", "sat", "shanivar", "shaniwar", "शनिवार", "சனி", "ಶನಿವಾರ"],
    6: ["sunday", "sun", "ravivar", "raviwar", "itvaar", "इतवार", "रविवार", "ஞாயிறு", "ಭಾನುವಾರ"],
}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def extract_day(text: str, today: date) -> Optional[date]:
    t = norm(text)
    # relative words, longest first
    if _any(t, ["day after tomorrow", "day after tmrw", "परसों", "நாளை மறுநாள்", "நாளைமறுநாள்", "ನಾಡಿದ್ದು"]) or _wb(t, ["parso", "parson", "parsoon"]):
        return today + timedelta(days=2)
    if _any(t, ["in 3 days", "3 days later", "after 3 days", "teen din", "3 din", "तीन दिन", "3 दिन", "மூன்று நாள்", "3 நாள்", "ಮೂರು ದಿನ", "3 ದಿನ"]):
        return today + timedelta(days=3)
    if _wb(t, ["tomorrow", "tmrw", "tmr", "tomm", "kal", "kl"]) or _any(t, ["कल", "நாளை", "ನಾಳೆ"]):
        return today + timedelta(days=1)
    if _wb(t, ["today", "tonight", "aaj", "abhi"]) or _any(t, ["आज", "இன்று", "இன்னைக்கு", "ಇವತ್ತು", "ಇಂದು"]):
        return today
    # explicit dates: 23 dec, 23rd dec, dec 23, 23/12
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*", t) or \
        re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*(\d{1,2})\b", t)
    if m:
        a, b = m.group(1), m.group(2)
        day_n, mon = (int(a), MONTHS[b[:3]]) if a.isdigit() else (int(b), MONTHS[a[:3]])
        return _safe_date(today, mon, day_n)
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-]\d{2,4})?\b", t)
    if m:
        return _safe_date(today, int(m.group(2)), int(m.group(1)))
    for wd, names in WEEKDAYS.items():
        latin = [n for n in names if n.isascii()]
        other = [n for n in names if not n.isascii()]
        if _wb(t, latin) or _any(t, other):
            delta = (wd - today.weekday()) % 7
            return today + timedelta(days=delta)
    return None


def _safe_date(today: date, month: int, day_n: int) -> Optional[date]:
    try:
        d = date(today.year, month, day_n)
    except ValueError:
        return None
    if d < today - timedelta(days=30):   # Dec -> Jan rollover
        try:
            d = date(today.year + 1, month, day_n)
        except ValueError:
            return None
    return d


def extract_slot(text: str) -> Optional[str]:
    t = norm(text)
    m = re.search(r"\b(\d{1,2})(?::\d{2})?\s*(am|pm|baje|बजे)", t)
    if m:
        h = int(m.group(1))
        suffix = m.group(2)
        if suffix == "pm" and h != 12:
            h += 12
        if suffix in {"baje", "बजे"} and 1 <= h <= 7:
            h += 12
        if 6 <= h < 12:
            return "morning"
        if 12 <= h < 16:
            return "afternoon"
        if 16 <= h <= 22:
            return "evening"
    if _wb(t, ["evening", "eve", "night", "shaam", "sham", "raat", "after office", "after work"]) or \
            _any(t, ["शाम", "रात", "மாலை", "இரவு", "சாயங்காலம்", "ಸಂಜೆ", "ರಾತ್ರಿ"]):
        return "evening"
    if _wb(t, ["afternoon", "noon", "lunch", "dopahar", "dupahar", "dophar"]) or _any(t, ["दोपहर", "மதியம்", "ಮಧ್ಯಾಹ್ನ"]):
        return "afternoon"
    if _wb(t, ["morning", "subah", "subha", "savere", "early"]) or _any(t, ["सुबह", "காலை", "ಬೆಳಿಗ್ಗೆ", "ಬೆಳಗ್ಗೆ"]):
        return "morning"
    return None


def wants_delivery(text: str) -> bool:
    t = norm(text)
    return _any(t, ["i want it", "still want", "yes i want", "deliver", "send it", "bring it", "chahiye",
                    "bhej do", "le aao", "aa jao", "चाहिए", "भेज दीजिए", "आ जाइए", "வேண்டும்", "அனுப்புங்கள்", "வாருங்கள்", "ಬೇಕು", "ಕಳುಹಿಸಿ", "ತನ್ನಿ", "ಬನ್ನಿ"]) \
        and not wants_rto(text)


# ---------------- address ----------------

PIN_LABEL = r"(?:pin\s*code|pincode|pin|zip|पिनकोड|पिन कोड|पिन|பின்கோடு|பின் கோடு|அஞ்சல் குறியீடு|ಪಿನ್‌ಕೋಡ್|ಪಿನ್ಕೋಡ್|ಪಿನ್ ಕೋಡ್)"
LANDMARK_PATTERNS = [
    re.compile(r"(?:landmark|land mark|लैंडमार्क|அடையாளம்|ಲ್ಯಾಂಡ್‌ಮಾರ್ಕ್|ಗುರುತು)\s*[:\-]?\s*(?:is\s+)?([^,.\n]+)", re.I),
    re.compile(r"\b(?:near|opposite|opp\.?|behind|beside|next to|in front of)\s+([^,.\n]+)", re.I),
    re.compile(r"([^,.\n]+?)\s+(?:ke\s+paas|ke\s+pass|ke\s+saamne|ke\s+samne|ke\s+peeche|ke\s+bagal)\b", re.I),
    re.compile(r"([^,।\n]+?)\s+(?:के\s+पास|के\s+सामने|के\s+पीछे|के\s+बगल)"),
    re.compile(r"([^,.\n]+?)\s*(?:அருகில்|அருகே|எதிரில்|பக்கத்தில்)"),
    re.compile(r"([^,.\n]+?)\s*(?:ಹತ್ತಿರ|ಎದುರು|ಪಕ್ಕದಲ್ಲಿ|ಹಿಂದೆ)"),
]
ADDR_START = re.compile(
    r"(flat|house|h\.?\s?no|plot|door|block|building|bldg|shop|room|wing|tower|#|[a-z]-\s?\d+|\d+)", re.I)


@dataclass
class Address:
    line1: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None        # only set when it looks valid (6 digits, not starting with 0)
    bad_pincode: Optional[str] = None    # a number given as pincode that can't be one
    no_landmark: bool = False

    def as_dict(self):
        return {k: v for k, v in self.__dict__.items() if v not in (None, False)}


def _clean(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-।")
    return s


def extract_pincode(text: str) -> tuple[Optional[str], Optional[str]]:
    """Returns (valid_pincode, invalid_candidate)."""
    labelled = re.search(PIN_LABEL + r"\s*(?:is|hai|है|:|-)?\s*(\d[\d\s]{2,8}\d)", text, re.I)
    cands = []
    if labelled:
        cands.append(re.sub(r"\s", "", labelled.group(1)))
    cands += re.findall(r"(?<![\d-])(\d{4,7})(?![\d-])", text)
    for c in cands:
        if re.fullmatch(r"[1-9]\d{5}", c):
            return c, None
    for c in cands:
        if 4 <= len(c) <= 7:
            return None, c
    return None, None


def extract_address(text: str) -> Address:
    a = Address()
    raw = text.strip()
    a.pincode, a.bad_pincode = extract_pincode(raw)

    for pat in LANDMARK_PATTERNS:
        m = pat.search(raw)
        if m:
            lm = _clean(m.group(1))
            lm = re.sub(r"^(?:is|the)\s+", "", lm, flags=re.I)
            lm = re.sub(PIN_LABEL + r".*$", "", lm, flags=re.I).strip(" ,")
            if lm and not re.fullmatch(r"\d+", lm):
                a.landmark = lm
                break

    t = norm(raw)
    if re.fullmatch(r"(no|none|nahi|nahin|koi nahi|no landmark|नहीं|कोई नहीं|இல்லை|ಇಲ್ಲ|ಯಾವುದೂ ಇಲ್ಲ)[.! ]*", t):
        a.no_landmark = True

    # line1: comma-separated segments up to the landmark / pincode segment
    segs = [s for s in re.split(r"[,\n]", raw)]
    line_parts = []
    for i, seg in enumerate(segs):
        s = seg.strip()
        if not s:
            continue
        is_lm = a.landmark and a.landmark in s and (
            re.search(r"near|landmark|opp|behind|paas|pass|samne|पास|सामने|அருகில்|அருகே|அடையாளம்|ಹತ್ತಿರ|ಎದುರು|ಗುರುತು|லैंडमार्क", s, re.I))
        is_pin = re.search(PIN_LABEL, s, re.I) or re.fullmatch(r"\d{4,7}", s)
        if is_lm or is_pin:
            break
        if not line_parts:
            # strip any preamble: "The address is wrong. It is Flat 302" -> "Flat 302"
            tail = re.split(r"(?:[.।:]\s+|\bis\b\s+|\bhai\b\s+)", s)
            s2 = tail[-1] if len(tail) > 1 else s
            m = ADDR_START.search(s2)
            if m and m.start() <= len(s2):
                s2 = s2[m.start():]
            elif not re.search(r"\d", s2):
                # a segment with no number and an address preamble is not an address
                if re.search(r"address|pata|पता|முகவரி|ವಿಳಾಸ|wrong|galat|गलत|தவறு|missing", s2, re.I):
                    continue
            line_parts.append(_clean(s2))
        else:
            line_parts.append(_clean(s))
    line1 = ", ".join(p for p in line_parts if p)
    line1 = re.sub(r"\b(house|flat|plot|door)\s+(?:number|num|no\.?)\s*[:#-]?\s*", lambda m: m.group(1).title() + " ", line1, flags=re.I)
    line1 = re.sub(r"\s+(?:hai|he|है)(?=,|$)", "", line1)
    # require a real address chunk: something with a number or two+ words
    if line1 and (re.search(r"\d", line1) or len(line1.split()) >= 3):
        if not re.fullmatch(r"(sorry|maaf|माफ़|மன்னிக்கவும்|ಕ್ಷಮಿಸಿ)\b.*", line1, re.I):
            a.line1 = line1
    return a


def has_house_number(line1: Optional[str]) -> bool:
    return bool(line1 and re.search(r"\d", line1))
