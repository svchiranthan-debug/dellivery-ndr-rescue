from datetime import date

from app import lang, nlu
from app.i18n import T
from app.pii import mask

TODAY = date(2026, 12, 21)   # a Monday


def test_mask_removes_phone_pincode_and_address():
    t = mask("Call me on 9876543210. Flat 302, Shanti Apartments, Sector 21, pincode 560038", "Kavya Sharma")
    assert "9876543210" not in t and "560038" not in t and "302" not in t and "Shanti" not in t
    assert mask("I am Kavya", "Kavya Sharma") == "I am [NAME]"


def test_no_template_promises_money_off():
    for key, langs in T.items():
        if key == "no_promise":
            continue
        for text in langs.values():
            low = text.lower()
            assert "discount" not in low and "refund" not in low and "%" not in text, key


def test_language_detection():
    assert lang.detect("Haan chahiye. kal shaam mein aa jao bhaiya") == "hinglish"
    assert lang.detect("हाँ, सही है") == "hi"
    assert lang.detect("ஆம், சரி") == "ta"
    assert lang.detect("Yes I want it tomorrow evening") == "en"
    assert lang.detect("STOP", "ta") == "ta"


def test_days_and_slots():
    assert nlu.extract_day("parso subah", TODAY) == date(2026, 12, 23)
    assert nlu.extract_day("நாளை மறுநாள் மாலை", TODAY) == date(2026, 12, 23)
    assert nlu.extract_day("कल शाम", TODAY) == date(2026, 12, 22)
    assert nlu.extract_day("on 24 dec", TODAY) == date(2026, 12, 24)
    assert nlu.extract_slot("at 6pm") == "evening"
    assert nlu.extract_slot("kal 11 baje") == "morning"


def test_stop_vs_abuse():
    assert nlu.is_opt_out("STOP") and nlu.is_opt_out("stop bhejna band karo")
    assert not nlu.is_opt_out("You people are useless idiots, stop wasting my time")
    assert nlu.is_abusive("You people are useless idiots, stop wasting my time")


def test_yes_word_inside_other_word_is_not_yes():
    assert nlu.yes_no("आज मैच कौन जीता?") is None


def test_brand_policy_gate():
    from app import brands
    assert brands.allows("Plum", "rto")
    assert not brands.allows("_example_restricted_brand", "rto")
    assert brands.language_for("_example_restricted_brand", "ta") == "en"


def test_kannada_understanding():
    from app import lang, nlu
    assert lang.detect("ನಾಳೆ ಸಂಜೆ ಕಳುಹಿಸಿ") == "kn"
    from datetime import date
    assert nlu.extract_day("ನಾಳೆ ಸಂಜೆ", date(2026, 12, 21)) == date(2026, 12, 22) and nlu.extract_slot("ನಾಳೆ ಸಂಜೆ") == "evening"
    assert nlu.extract_slot("ಬೆಳಿಗ್ಗೆ ಬನ್ನಿ") == "morning" and nlu.extract_slot("ಮಧ್ಯಾಹ್ನ") == "afternoon"
    assert nlu.yes_no("ಹೌದು") is True and nlu.yes_no("ಆಯ್ತು") is True
    assert nlu.yes_no("ಇಲ್ಲ") is False and nlu.yes_no("ಸರಿಯಿಲ್ಲ") is False
    assert nlu.wants_rto("ನನಗೆ ಬೇಡ") and not nlu.wants_rto("ನಾಳೆ ಬೇಕು")
    assert nlu.wants_prepaid("ಆನ್‌ಲೈನ್ ಪಾವತಿ ಮಾಡುತ್ತೇನೆ")
    assert nlu.wants_discount("ರಿಯಾಯಿತಿ ಕೊಡಿ") and nlu.is_abusive("ನೀವು ಮೂರ್ಖ")
    assert nlu.is_opt_out("ಮೆಸೇಜ್ ಕಳುಹಿಸಬೇಡಿ")
    a = nlu.extract_address("ಮನೆ ಸಂಖ್ಯೆ 22, 5ನೇ ಕ್ರಾಸ್, ಶಾಲೆ ಹತ್ತಿರ, ಪಿನ್‌ಕೋಡ್ 560050")
    assert a.pincode == "560050" and a.landmark == "ಶಾಲೆ"
