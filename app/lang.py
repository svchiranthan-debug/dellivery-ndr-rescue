"""Language detection for en | hi (Devanagari) | hinglish (Roman Hindi) | ta (Tamil script) | kn (Kannada script)."""
import re

TAMIL = re.compile(r"[\u0B80-\u0BFF]")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
KANNADA = re.compile(r"[\u0C80-\u0CFF]")

HINGLISH_WORDS = {
    "hai", "hain", "nahi", "nahin", "nhi", "kal", "parso", "parson", "aaj", "haan", "han", "ha", "chahiye",
    "karo", "kar", "bhej", "bhejo", "bhejna", "tha", "thi", "mein", "main", "mai", "ghar", "aa", "jao",
    "theek", "thik", "sahi", "galat", "bhaiya", "bhai", "kya", "kyun", "kyu", "toh", "to", "do", "lunga",
    "lungi", "pehle", "wapas", "ho", "mat", "subah", "dopahar", "shaam", "sham", "raat", "ke", "paas",
    "ka", "ki", "ko", "se", "hoon", "hu", "sakta", "sakti", "abhi", "band", "phir", "kaun", "jeeta",
    "accha", "acha", "batao", "bekaar", "dimaag", "khao", "pagal", "baar", "kiya", "order", "nahin",
    "paisa", "paise", "nakad", "bhejiye", "dijiye", "ji", "haanji", "bilkul", "lekin", "par", "wala",
}
EN_HINT = {"the", "is", "please", "tomorrow", "yes", "no", "deliver", "want", "address", "correct", "i", "my"}


def detect(text: str, fallback: str = "en") -> str:
    if not text or not text.strip():
        return fallback
    if TAMIL.search(text):
        return "ta"
    if KANNADA.search(text):
        return "kn"
    if DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-zA-Z]+", text.lower())
    if not words:
        return fallback
    hits = sum(w in HINGLISH_WORDS for w in words)
    en = sum(w in EN_HINT for w in words)
    # "STOP", "ok", digits only etc: keep current language
    if hits == 0 and en == 0 and len(words) <= 2:
        return fallback
    if hits >= 2 or (hits >= 1 and hits > en):
        return "hinglish"
    return "en"


def from_preferred(pref: str | None) -> str:
    return pref if pref in {"en", "hi", "ta", "kn", "hinglish"} else "en"
