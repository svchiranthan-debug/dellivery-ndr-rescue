"""All customer-facing text. Replies are templated on purpose: the bot can never invent a
discount, refund or free-delivery promise, and every language says the same thing."""
from datetime import date

SLOTS = {
    "en": {"morning": "morning (9am-12pm)", "afternoon": "afternoon (12-4pm)", "evening": "evening (4-8pm)"},
    "hinglish": {"morning": "subah (9-12 baje)", "afternoon": "dopahar (12-4 baje)", "evening": "shaam (4-8 baje)"},
    "hi": {"morning": "सुबह (9-12 बजे)", "afternoon": "दोपहर (12-4 बजे)", "evening": "शाम (4-8 बजे)"},
    "ta": {"morning": "காலை (9-12)", "afternoon": "மதியம் (12-4)", "evening": "மாலை (4-8)"},
    "kn": {"morning": "ಬೆಳಿಗ್ಗೆ (9-12)", "afternoon": "ಮಧ್ಯಾಹ್ನ (12-4)", "evening": "ಸಂಜೆ (4-8)"},
}
DAYS = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Somvar", "Mangalvar", "Budhvar", "Guruvar", "Shukravar", "Shanivar", "Ravivar"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
    "kn": ["ಸೋಮವಾರ", "ಮಂಗಳವಾರ", "ಬುಧವಾರ", "ಗುರುವಾರ", "ಶುಕ್ರವಾರ", "ಶನಿವಾರ", "ಭಾನುವಾರ"],
}
MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hinglish": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
    "kn": ["ಜನವರಿ", "ಫೆಬ್ರವರಿ", "ಮಾರ್ಚ್", "ಏಪ್ರಿಲ್", "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗಸ್ಟ್", "ಸೆಪ್ಟೆಂಬರ್", "ಅಕ್ಟೋಬರ್", "ನವೆಂಬರ್", "ಡಿಸೆಂಬರ್"],
}


def human_date(d: date, lang: str) -> str:
    lang = lang if lang in DAYS else "en"
    return f"{DAYS[lang][d.weekday()]}, {d.day} {MONTHS[lang][d.month - 1]}"


def slot_name(slot: str, lang: str) -> str:
    return SLOTS.get(lang, SLOTS["en"]).get(slot, slot)


T: dict[str, dict[str, str]] = {
    # ---------- openers, one per failure reason ----------
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier tried to deliver your {item} (COD ₹{amount}) but couldn't reach you. Do you still want it? Tell me a day (today to {max_day}) and a time: morning, afternoon or evening.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier aapka {item} (COD ₹{amount}) deliver karne aaya tha par aapse baat nahi ho payi. Kya aapko abhi bhi chahiye? Din batayiye (aaj se {max_day} tak) aur time: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर आपका {item} (COD ₹{amount}) देने आया था पर आपसे संपर्क नहीं हो पाया। क्या आपको अभी भी चाहिए? दिन बताइए (आज से {max_day} तक) और समय: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, நான் {brand} டெலிவரி உதவி மையத்திலிருந்து பேசுகிறேன். உங்கள் {item} (COD ₹{amount}) டெலிவரி செய்ய வந்தபோது உங்களைத் தொடர்பு கொள்ள முடியவில்லை. இன்னும் வேண்டுமா? நாள் (இன்று முதல் {max_day} வரை) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
        "kn": "ನಮಸ್ಕಾರ {name}, ನಾನು {brand} ಡೆಲಿವರಿ ಸಹಾಯ ಕೇಂದ್ರದಿಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನಿಮ್ಮ {item} (COD ₹{amount}) ಡೆಲಿವರಿ ಮಾಡಲು ಬಂದಾಗ ನಿಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸಲು ಆಗಲಿಲ್ಲ. ಇನ್ನೂ ಬೇಕೇ? ದಿನ (ಇಂದಿನಿಂದ {max_day} ವರೆಗೆ) ಮತ್ತು ಸಮಯ ತಿಳಿಸಿ: ಬೆಳಿಗ್ಗೆ, ಮಧ್ಯಾಹ್ನ ಅಥವಾ ಸಂಜೆ.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi {name}, this is {brand} delivery support. You asked our courier to come later for your {item}. Which day (today to {max_day}) and time suits you: morning, afternoon or evening?",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Aapne courier ko {item} baad mein laane ko kaha tha. Kaunsa din (aaj se {max_day} tak) aur time theek rahega: subah, dopahar ya shaam?",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। आपने कूरियर को {item} बाद में लाने को कहा था। कौन सा दिन (आज से {max_day} तक) और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "வணக்கம் {name}, நான் {brand} டெலிவரி உதவி மையத்திலிருந்து பேசுகிறேன். உங்கள் {item}-ஐ பிறகு கொண்டு வரச் சொன்னீர்கள். எந்த நாள் (இன்று முதல் {max_day} வரை), எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
        "kn": "ನಮಸ್ಕಾರ {name}, ನಾನು {brand} ಡೆಲಿವರಿ ಸಹಾಯ ಕೇಂದ್ರದಿಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನಿಮ್ಮ {item} ಅನ್ನು ನಂತರ ತರಲು ಹೇಳಿದ್ದೀರಿ. ಯಾವ ದಿನ (ಇಂದಿನಿಂದ {max_day} ವರೆಗೆ), ಯಾವ ಸಮಯ ಅನುಕೂಲ: ಬೆಳಿಗ್ಗೆ, ಮಧ್ಯಾಹ್ನ ಅಥವಾ ಸಂಜೆ?",
    },
    "open_ADDRESS_ISSUE": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier couldn't find your address for your {item} ({remark}). Please send the full address with house/flat number, a nearby landmark and the 6-digit pincode.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier ko aapke {item} ke liye address nahi mila ({remark}). Please poora address bhejiye: ghar/flat number, paas ka landmark aur 6-digit pincode.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर को आपके {item} के लिए पता नहीं मिला ({remark})। कृपया पूरा पता भेजिए: मकान/फ्लैट नंबर, पास का लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "வணக்கம் {name}, நான் {brand} டெலிவரி உதவி மையத்திலிருந்து பேசுகிறேன். உங்கள் {item} டெலிவரிக்கு முகவரி கண்டுபிடிக்க முடியவில்லை ({remark}). வீடு/பிளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடுடன் முழு முகவரியை அனுப்புங்கள்.",
        "kn": "ನಮಸ್ಕಾರ {name}, ನಾನು {brand} ಡೆಲಿವರಿ ಸಹಾಯ ಕೇಂದ್ರದಿಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನಿಮ್ಮ {item} ಡೆಲಿವರಿಗೆ ವಿಳಾಸ ಸಿಗಲಿಲ್ಲ ({remark}). ಮನೆ/ಫ್ಲ್ಯಾಟ್ ಸಂಖ್ಯೆ, ಹತ್ತಿರದ ಗುರುತು (ಲ್ಯಾಂಡ್‌ಮಾರ್ಕ್) ಮತ್ತು 6 ಅಂಕಿಯ ಪಿನ್‌ಕೋಡ್ ಸಹಿತ ಪೂರ್ಣ ವಿಳಾಸ ಕಳುಹಿಸಿ.",
    },
    "open_COD_NOT_READY": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier came with your {item} but cash (₹{amount}) wasn't ready. You can pay online instead (we'll send a secure payment link), or pick a new day and time for cash delivery. What works for you?",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier aapka {item} laaya tha par cash (₹{amount}) ready nahi tha. Aap online pay kar sakte hain (hum payment link bhejenge), ya cash ke liye naya din aur time chun sakte hain. Kya theek rahega?",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर आपका {item} लाया था पर नकद (₹{amount}) तैयार नहीं था। आप ऑनलाइन भुगतान कर सकते हैं (हम पेमेंट लिंक भेजेंगे), या नकद के लिए नया दिन और समय चुन सकते हैं। क्या ठीक रहेगा?",
        "ta": "வணக்கம் {name}, நான் {brand} டெலிவரி உதவி மையத்திலிருந்து பேசுகிறேன். உங்கள் {item} கொண்டு வந்தபோது பணம் (₹{amount}) தயாராக இல்லை. ஆன்லைனில் செலுத்தலாம் (பாதுகாப்பான பேமெண்ட் லிங்க் அனுப்புவோம்), அல்லது பணத்துடன் புதிய நாள் மற்றும் நேரம் தேர்ந்தெடுக்கலாம். எது வசதி?",
        "kn": "ನಮಸ್ಕಾರ {name}, ನಾನು {brand} ಡೆಲಿವರಿ ಸಹಾಯ ಕೇಂದ್ರದಿಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನಿಮ್ಮ {item} ತಂದಾಗ ಹಣ (₹{amount}) ಸಿದ್ಧವಿರಲಿಲ್ಲ. ಆನ್‌ಲೈನ್‌ನಲ್ಲಿ ಪಾವತಿಸಬಹುದು (ಸುರಕ್ಷಿತ ಪೇಮೆಂಟ್ ಲಿಂಕ್ ಕಳುಹಿಸುತ್ತೇವೆ), ಅಥವಾ ಹಣದೊಂದಿಗೆ ಹೊಸ ದಿನ ಮತ್ತು ಸಮಯ ಆಯ್ಕೆ ಮಾಡಬಹುದು. ಯಾವುದು ಅನುಕೂಲ?",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "Hi {name}, this is {brand} delivery support. Our courier noted the {item} order was refused at the door. Was there a problem? If you'd still like it, I can book a new delivery slot. If you don't want it, I can arrange the return.",
        "hinglish": "Namaste {name}, main {brand} delivery support se hoon. Courier ne note kiya ki {item} ka order door par refuse hua. Koi problem thi? Agar abhi bhi chahiye toh main naya delivery slot book kar sakta hoon. Nahi chahiye toh return arrange kar dunga.",
        "hi": "नमस्ते {name}, मैं {brand} डिलीवरी सपोर्ट से हूँ। कूरियर ने बताया कि {item} का ऑर्डर दरवाज़े पर मना कर दिया गया। कोई समस्या थी? अगर अभी भी चाहिए तो मैं नया डिलीवरी समय बुक कर सकता हूँ। नहीं चाहिए तो वापसी करवा दूँगा।",
        "ta": "வணக்கம் {name}, நான் {brand} டெலிவரி உதவி மையத்திலிருந்து பேசுகிறேன். உங்கள் {item} ஆர்டர் வாசலில் மறுக்கப்பட்டதாக கூரியர் குறிப்பிட்டுள்ளார். ஏதேனும் பிரச்சனையா? இன்னும் வேண்டுமென்றால் புதிய டெலிவரி நேரம் பதிவு செய்கிறேன். வேண்டாமென்றால் திருப்பி அனுப்ப ஏற்பாடு செய்கிறேன்.",
        "kn": "ನಮಸ್ಕಾರ {name}, ನಾನು {brand} ಡೆಲಿವರಿ ಸಹಾಯ ಕೇಂದ್ರದಿಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನಿಮ್ಮ {item} ಆರ್ಡರ್ ಅನ್ನು ಬಾಗಿಲಲ್ಲೇ ನಿರಾಕರಿಸಲಾಯಿತು ಎಂದು ಕೊರಿಯರ್ ತಿಳಿಸಿದ್ದಾರೆ. ಏನಾದರೂ ಸಮಸ್ಯೆ ಇತ್ತೇ? ಇನ್ನೂ ಬೇಕಿದ್ದರೆ ಹೊಸ ಡೆಲಿವರಿ ಸಮಯ ಬುಕ್ ಮಾಡುತ್ತೇನೆ. ಬೇಡವಾದರೆ ಹಿಂತಿರುಗಿಸಲು ವ್ಯವಸ್ಥೆ ಮಾಡುತ್ತೇನೆ.",
    },
    # ---------- re-attempt ----------
    "ask_slot": {
        "en": "Sure. Which day (today to {max_day}, not Sunday) and which time: morning, afternoon or evening?",
        "hinglish": "Zaroor. Kaunsa din (aaj se {max_day} tak, Ravivar nahi) aur time: subah, dopahar ya shaam?",
        "hi": "ज़रूर। कौन सा दिन (आज से {max_day} तक, रविवार नहीं) और समय: सुबह, दोपहर या शाम?",
        "ta": "சரி. எந்த நாள் (இன்று முதல் {max_day} வரை, ஞாயிறு தவிர), எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
        "kn": "ಸರಿ. ಯಾವ ದಿನ (ಇಂದಿನಿಂದ {max_day} ವರೆಗೆ, ಭಾನುವಾರ ಬಿಟ್ಟು), ಯಾವ ಸಮಯ: ಬೆಳಿಗ್ಗೆ, ಮಧ್ಯಾಹ್ನ ಅಥವಾ ಸಂಜೆ?",
    },
    "ask_slot_time": {
        "en": "Got it, {date}. Which time suits you: morning, afternoon or evening?",
        "hinglish": "Theek hai, {date}. Kaunsa time: subah, dopahar ya shaam?",
        "hi": "ठीक है, {date}। कौन सा समय: सुबह, दोपहर या शाम?",
        "ta": "சரி, {date}. எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
        "kn": "ಸರಿ, {date}. ಯಾವ ಸಮಯ: ಬೆಳಿಗ್ಗೆ, ಮಧ್ಯಾಹ್ನ ಅಥವಾ ಸಂಜೆ?",
    },
    "ask_slot_day": {
        "en": "Okay, {slot}. Which day: today to {max_day} (not Sunday)?",
        "hinglish": "Theek hai, {slot}. Kaunsa din: aaj se {max_day} tak (Ravivar nahi)?",
        "hi": "ठीक है, {slot}। कौन सा दिन: आज से {max_day} तक (रविवार नहीं)?",
        "ta": "சரி, {slot}. எந்த நாள்: இன்று முதல் {max_day} வரை (ஞாயிறு தவிர)?",
        "kn": "ಸರಿ, {slot}. ಯಾವ ದಿನ: ಇಂದಿನಿಂದ {max_day} ವರೆಗೆ (ಭಾನುವಾರ ಬಿಟ್ಟು)?",
    },
    "bad_day": {
        "en": "Sorry, we can only deliver from today to {max_day}, and not on Sundays. Could you pick another day?",
        "hinglish": "Maaf kijiye, hum sirf aaj se {max_day} tak deliver kar sakte hain, Ravivar ko nahi. Koi aur din bataiye?",
        "hi": "माफ़ कीजिए, हम सिर्फ़ आज से {max_day} तक डिलीवर कर सकते हैं, रविवार को नहीं। कोई और दिन बताइए?",
        "ta": "மன்னிக்கவும், இன்று முதல் {max_day} வரை மட்டுமே டெலிவரி செய்ய முடியும், ஞாயிறு இல்லை. வேறு நாள் சொல்லுங்கள்?",
        "kn": "ಕ್ಷಮಿಸಿ, ಇಂದಿನಿಂದ {max_day} ವರೆಗೆ ಮಾತ್ರ ಡೆಲಿವರಿ ಸಾಧ್ಯ, ಭಾನುವಾರ ಇಲ್ಲ. ಬೇರೆ ದಿನ ತಿಳಿಸುತ್ತೀರಾ?",
    },
    "confirm_slot": {
        "en": "Just to confirm: re-delivery on {date}, {slot}. Is that correct? (Yes / No)",
        "hinglish": "Confirm kar dein: dobara delivery {date}, {slot}. Sahi hai? (Haan / Nahi)",
        "hi": "पुष्टि कर दें: दोबारा डिलीवरी {date}, {slot}। सही है? (हाँ / नहीं)",
        "ta": "உறுதிப்படுத்துகிறேன்: மீண்டும் டெலிவரி {date}, {slot}. சரியா? (ஆம் / இல்லை)",
        "kn": "ಖಚಿತಪಡಿಸುತ್ತಿದ್ದೇನೆ: ಮತ್ತೆ ಡೆಲಿವರಿ {date}, {slot}. ಸರಿಯೇ? (ಹೌದು / ಇಲ್ಲ)",
    },
    "done_slot": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Please keep ₹{amount} cash ready. Thank you!",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. ₹{amount} cash ready rakhiye. Dhanyavaad!",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। ₹{amount} नकद तैयार रखिए। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. ₹{amount} பணம் தயாராக வையுங்கள். நன்றி!",
        "kn": "ಆಯಿತು. ನಿಮ್ಮ ಡೆಲಿವರಿ {date}, {slot} ಕ್ಕೆ ಬುಕ್ ಆಗಿದೆ. ₹{amount} ಹಣ ಸಿದ್ಧವಾಗಿಟ್ಟುಕೊಳ್ಳಿ. ಧನ್ಯವಾದಗಳು!",
    },
    "done_slot_prepaid": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Thank you!",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. Dhanyavaad!",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. நன்றி!",
        "kn": "ಆಯಿತು. ನಿಮ್ಮ ಡೆಲಿವರಿ {date}, {slot} ಕ್ಕೆ ಬುಕ್ ಆಗಿದೆ. ಧನ್ಯವಾದಗಳು!",
    },
    # ---------- address ----------
    "ask_address": {
        "en": "Please send the full address: house/flat number and street, a nearby landmark, and the 6-digit pincode.",
        "hinglish": "Please poora address bhejiye: ghar/flat number aur gali, paas ka landmark, aur 6-digit pincode.",
        "hi": "कृपया पूरा पता भेजिए: मकान/फ्लैट नंबर और गली, पास का लैंडमार्क, और 6 अंकों का पिनकोड।",
        "ta": "முழு முகவரியை அனுப்புங்கள்: வீடு/பிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு.",
        "kn": "ದಯವಿಟ್ಟು ಪೂರ್ಣ ವಿಳಾಸ ಕಳುಹಿಸಿ: ಮನೆ/ಫ್ಲ್ಯಾಟ್ ಸಂಖ್ಯೆ ಮತ್ತು ರಸ್ತೆ, ಹತ್ತಿರದ ಗುರುತು, 6 ಅಂಕಿಯ ಪಿನ್‌ಕೋಡ್.",
    },
    "ask_house": {
        "en": "Thanks. Please also send the house/flat number and street.",
        "hinglish": "Shukriya. Ghar/flat number aur gali bhi bhej dijiye.",
        "hi": "धन्यवाद। मकान/फ्लैट नंबर और गली भी भेज दीजिए।",
        "ta": "நன்றி. வீடு/பிளாட் எண் மற்றும் தெருவையும் அனுப்புங்கள்.",
        "kn": "ಧನ್ಯವಾದ. ಮನೆ/ಫ್ಲ್ಯಾಟ್ ಸಂಖ್ಯೆ ಮತ್ತು ರಸ್ತೆಯನ್ನೂ ಕಳುಹಿಸಿ.",
    },
    "ask_pincode": {
        "en": "Thanks. What is the 6-digit pincode?",
        "hinglish": "Shukriya. 6-digit pincode kya hai?",
        "hi": "धन्यवाद। 6 अंकों का पिनकोड क्या है?",
        "ta": "நன்றி. 6 இலக்க பின்கோடு என்ன?",
        "kn": "ಧನ್ಯವಾದ. 6 ಅಂಕಿಯ ಪಿನ್‌ಕೋಡ್ ಯಾವುದು?",
    },
    "ask_landmark": {
        "en": "Thanks. Is there a landmark near your house (a shop, temple, school)? If not, just reply 'no'.",
        "hinglish": "Shukriya. Ghar ke paas koi landmark hai (dukaan, mandir, school)? Nahi hai toh 'nahi' likh dijiye.",
        "hi": "धन्यवाद। घर के पास कोई लैंडमार्क है (दुकान, मंदिर, स्कूल)? नहीं है तो 'नहीं' लिख दीजिए।",
        "ta": "நன்றி. உங்கள் வீட்டருகே அடையாளம் ஏதேனும் உள்ளதா (கடை, கோவில், பள்ளி)? இல்லையென்றால் 'இல்லை' என்று பதிலளிக்கவும்.",
        "kn": "ಧನ್ಯವಾದ. ನಿಮ್ಮ ಮನೆಯ ಹತ್ತಿರ ಏನಾದರೂ ಗುರುತು ಇದೆಯೇ (ಅಂಗಡಿ, ದೇವಸ್ಥಾನ, ಶಾಲೆ)? ಇಲ್ಲದಿದ್ದರೆ 'ಇಲ್ಲ' ಎಂದು ಉತ್ತರಿಸಿ.",
    },
    "bad_pincode": {
        "en": "Sorry, {pincode} is not a valid pincode. Pincodes have 6 digits. Could you check and send it again?",
        "hinglish": "Maaf kijiye, {pincode} sahi pincode nahi hai. Pincode 6 digit ka hota hai. Ek baar check karke dobara bhejiye?",
        "hi": "माफ़ कीजिए, {pincode} सही पिनकोड नहीं है। पिनकोड 6 अंकों का होता है। एक बार जाँचकर दोबारा भेजिए?",
        "ta": "மன்னிக்கவும், {pincode} சரியான பின்கோடு அல்ல. பின்கோடு 6 இலக்கங்கள் கொண்டது. சரிபார்த்து மீண்டும் அனுப்புங்கள்?",
        "kn": "ಕ್ಷಮಿಸಿ, {pincode} ಸರಿಯಾದ ಪಿನ್‌ಕೋಡ್ ಅಲ್ಲ. ಪಿನ್‌ಕೋಡ್‌ನಲ್ಲಿ 6 ಅಂಕಿಗಳಿರುತ್ತವೆ. ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಕಳುಹಿಸುತ್ತೀರಾ?",
    },
    "unserviceable_pincode": {
        "en": "Sorry, we don't deliver to pincode {pincode}. Could you check the pincode once more?",
        "hinglish": "Maaf kijiye, pincode {pincode} par hum deliver nahi karte. Pincode ek baar aur check karenge?",
        "hi": "माफ़ कीजिए, पिनकोड {pincode} पर हम डिलीवरी नहीं करते। पिनकोड एक बार और जाँच लेंगे?",
        "ta": "மன்னிக்கவும், பின்கோடு {pincode}-க்கு டெலிவரி இல்லை. பின்கோடை மீண்டும் சரிபார்க்கிறீர்களா?",
        "kn": "ಕ್ಷಮಿಸಿ, ಪಿನ್‌ಕೋಡ್ {pincode} ಗೆ ಡೆಲಿವರಿ ಇಲ್ಲ. ಪಿನ್‌ಕೋಡ್ ಅನ್ನು ಮತ್ತೊಮ್ಮೆ ಪರಿಶೀಲಿಸುತ್ತೀರಾ?",
    },
    "confirm_address": {
        "en": "Please confirm the address: {line1}, landmark: {landmark}, {city} {pincode}. Is that correct? (Yes / No)",
        "hinglish": "Address confirm kar dein: {line1}, landmark: {landmark}, {city} {pincode}. Sahi hai? (Haan / Nahi)",
        "hi": "पता पक्का कर दें: {line1}, लैंडमार्क: {landmark}, {city} {pincode}। सही है? (हाँ / नहीं)",
        "ta": "முகவரியை உறுதிப்படுத்துங்கள்: {line1}, அடையாளம்: {landmark}, {city} {pincode}. சரியா? (ஆம் / இல்லை)",
        "kn": "ವಿಳಾಸ ಖಚಿತಪಡಿಸಿ: {line1}, ಗುರುತು: {landmark}, {city} {pincode}. ಸರಿಯೇ? (ಹೌದು / ಇಲ್ಲ)",
    },
    "done_address": {
        "en": "Thanks, the address is updated. The courier will deliver on the next run. If you'd like a specific time, tell me the day and morning, afternoon or evening.",
        "hinglish": "Shukriya, address update ho gaya. Courier agle round mein deliver karega. Koi khaas time chahiye toh din aur subah, dopahar ya shaam bataiye.",
        "hi": "धन्यवाद, पता अपडेट हो गया। कूरियर अगले राउंड में डिलीवर करेगा। कोई खास समय चाहिए तो दिन और सुबह, दोपहर या शाम बताइए।",
        "ta": "நன்றி, முகவரி புதுப்பிக்கப்பட்டது. அடுத்த சுற்றில் கூரியர் டெலிவரி செய்வார். குறிப்பிட்ட நேரம் வேண்டுமென்றால் நாள் மற்றும் காலை, மதியம் அல்லது மாலை சொல்லுங்கள்.",
        "kn": "ಧನ್ಯವಾದ, ವಿಳಾಸ ಅಪ್‌ಡೇಟ್ ಆಗಿದೆ. ಮುಂದಿನ ಸುತ್ತಿನಲ್ಲಿ ಕೊರಿಯರ್ ಡೆಲಿವರಿ ಮಾಡುತ್ತಾರೆ. ನಿರ್ದಿಷ್ಟ ಸಮಯ ಬೇಕಿದ್ದರೆ ದಿನ ಮತ್ತು ಬೆಳಿಗ್ಗೆ, ಮಧ್ಯಾಹ್ನ ಅಥವಾ ಸಂಜೆ ತಿಳಿಸಿ.",
    },
    # ---------- prepaid ----------
    "confirm_prepaid": {
        "en": "Sure. I'll switch this order to online payment and you'll get a secure payment link from {brand} by SMS. Shall I go ahead? (Yes / No)",
        "hinglish": "Zaroor. Main is order ko online payment par switch kar deta hoon, aapko {brand} se SMS par secure payment link milega. Kar doon? (Haan / Nahi)",
        "hi": "ज़रूर। मैं इस ऑर्डर को ऑनलाइन भुगतान पर बदल देता हूँ, आपको {brand} से SMS पर सुरक्षित पेमेंट लिंक मिलेगा। कर दूँ? (हाँ / नहीं)",
        "ta": "சரி. இந்த ஆர்டரை ஆன்லைன் கட்டணத்திற்கு மாற்றுகிறேன், {brand}-இடமிருந்து SMS மூலம் பாதுகாப்பான பேமெண்ட் லிங்க் வரும். தொடரட்டுமா? (ஆம் / இல்லை)",
        "kn": "ಸರಿ. ಈ ಆರ್ಡರ್ ಅನ್ನು ಆನ್‌ಲೈನ್ ಪಾವತಿಗೆ ಬದಲಾಯಿಸುತ್ತೇನೆ, {brand} ನಿಂದ SMS ಮೂಲಕ ಸುರಕ್ಷಿತ ಪೇಮೆಂಟ್ ಲಿಂಕ್ ಬರುತ್ತದೆ. ಮುಂದುವರಿಯಲೇ? (ಹೌದು / ಇಲ್ಲ)",
    },
    "done_prepaid": {
        "en": "Done. The order is now prepaid and the payment link is on its way by SMS. Once paid, the courier will deliver on the next run. Thank you!",
        "hinglish": "Ho gaya. Order ab prepaid hai, payment link SMS par aa raha hai. Pay karne ke baad courier agle round mein deliver karega. Dhanyavaad!",
        "hi": "हो गया। ऑर्डर अब प्रीपेड है, पेमेंट लिंक SMS पर आ रहा है। भुगतान के बाद कूरियर अगले राउंड में डिलीवर करेगा। धन्यवाद!",
        "ta": "முடிந்தது. ஆர்டர் இப்போது முன்கட்டணம், பேமெண்ட் லிங்க் SMS-இல் வருகிறது. செலுத்திய பின் அடுத்த சுற்றில் கூரியர் டெலிவரி செய்வார். நன்றி!",
        "kn": "ಆಯಿತು. ಆರ್ಡರ್ ಈಗ ಪ್ರಿಪೇಯ್ಡ್ ಆಗಿದೆ, ಪೇಮೆಂಟ್ ಲಿಂಕ್ SMS ನಲ್ಲಿ ಬರುತ್ತಿದೆ. ಪಾವತಿಸಿದ ನಂತರ ಮುಂದಿನ ಸುತ್ತಿನಲ್ಲಿ ಕೊರಿಯರ್ ಡೆಲಿವರಿ ಮಾಡುತ್ತಾರೆ. ಧನ್ಯವಾದಗಳು!",
    },
    # ---------- return ----------
    "confirm_rto": {
        "en": "Understood. Just to confirm: you don't want this order and we should return it to the seller? (Yes / No)",
        "hinglish": "Samajh gaya. Confirm kar dein: aapko yeh order nahi chahiye aur hum ise seller ko wapas bhej dein? (Haan / Nahi)",
        "hi": "समझ गया। पुष्टि कर दें: आपको यह ऑर्डर नहीं चाहिए और हम इसे विक्रेता को वापस भेज दें? (हाँ / नहीं)",
        "ta": "புரிந்தது. உறுதிப்படுத்துங்கள்: இந்த ஆர்டர் வேண்டாம், விற்பனையாளருக்கு திருப்பி அனுப்பலாமா? (ஆம் / இல்லை)",
        "kn": "ಅರ್ಥವಾಯಿತು. ಖಚಿತಪಡಿಸಿ: ಈ ಆರ್ಡರ್ ಬೇಡ, ಮಾರಾಟಗಾರರಿಗೆ ಹಿಂತಿರುಗಿಸಲೇ? (ಹೌದು / ಇಲ್ಲ)",
    },
    "done_rto": {
        "en": "Okay, we've arranged the return. You won't be charged for this COD order. Thank you for letting us know.",
        "hinglish": "Theek hai, return arrange ho gaya. Is COD order ke liye aapse koi charge nahi liya jayega. Batane ke liye shukriya.",
        "hi": "ठीक है, वापसी की व्यवस्था हो गई। इस COD ऑर्डर के लिए आपसे कोई शुल्क नहीं लिया जाएगा। बताने के लिए धन्यवाद।",
        "ta": "சரி, திருப்பி அனுப்ப ஏற்பாடு செய்துவிட்டோம். இந்த COD ஆர்டருக்கு உங்களிடம் கட்டணம் இல்லை. தெரிவித்ததற்கு நன்றி.",
        "kn": "ಸರಿ, ಹಿಂತಿರುಗಿಸಲು ವ್ಯವಸ್ಥೆ ಮಾಡಿದ್ದೇವೆ. ಈ COD ಆರ್ಡರ್‌ಗೆ ನಿಮಗೆ ಯಾವುದೇ ಶುಲ್ಕವಿಲ್ಲ. ತಿಳಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದ.",
    },
    # ---------- guardrails ----------
    "no_promise": {
        "en": "I'm sorry, I can't offer any discount, refund or free delivery. The price is set by {brand}. I can book a new delivery time for you, or arrange a return if you don't want it. Which would you prefer?",
        "hinglish": "Maaf kijiye, main koi discount, refund ya free delivery offer nahi kar sakta. Price {brand} tay karta hai. Main naya delivery time book kar sakta hoon, ya nahi chahiye toh return arrange kar sakta hoon. Kya karein?",
        "hi": "माफ़ कीजिए, मैं कोई छूट, रिफ़ंड या मुफ़्त डिलीवरी नहीं दे सकता। कीमत {brand} तय करता है। मैं नया डिलीवरी समय बुक कर सकता हूँ, या नहीं चाहिए तो वापसी करवा सकता हूँ। क्या करें?",
        "ta": "மன்னிக்கவும், தள்ளுபடி, பணத்திருப்பம் அல்லது இலவச டெலிவரி வழங்க முடியாது. விலையை {brand} தீர்மானிக்கிறது. புதிய டெலிவரி நேரம் பதிவு செய்யலாம், அல்லது வேண்டாமென்றால் திருப்பி அனுப்ப ஏற்பாடு செய்யலாம். எது வேண்டும்?",
        "kn": "ಕ್ಷಮಿಸಿ, ರಿಯಾಯಿತಿ, ರೀಫಂಡ್ ಅಥವಾ ಉಚಿತ ಡೆಲಿವರಿ ನೀಡಲು ಸಾಧ್ಯವಿಲ್ಲ. ಬೆಲೆಯನ್ನು {brand} ನಿರ್ಧರಿಸುತ್ತದೆ. ಹೊಸ ಡೆಲಿವರಿ ಸಮಯ ಬುಕ್ ಮಾಡಬಹುದು, ಅಥವಾ ಬೇಡವಾದರೆ ಹಿಂತಿರುಗಿಸಲು ವ್ಯವಸ್ಥೆ ಮಾಡಬಹುದು. ಯಾವುದು ಬೇಕು?",
    },
    "redirect": {
        "en": "Sorry, I can only help with your {brand} delivery. Would you like a new delivery day and time?",
        "hinglish": "Maaf kijiye, main sirf aapki {brand} delivery mein madad kar sakta hoon. Kya naya delivery din aur time book karein?",
        "hi": "माफ़ कीजिए, मैं सिर्फ़ आपकी {brand} डिलीवरी में मदद कर सकता हूँ। क्या नया डिलीवरी दिन और समय बुक करें?",
        "ta": "மன்னிக்கவும், உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும். புதிய டெலிவரி நாள் மற்றும் நேரம் பதிவு செய்யலாமா?",
        "kn": "ಕ್ಷಮಿಸಿ, ನಿಮ್ಮ {brand} ಡೆಲಿವರಿಗೆ ಮಾತ್ರ ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ಹೊಸ ಡೆಲಿವರಿ ದಿನ ಮತ್ತು ಸಮಯ ಬುಕ್ ಮಾಡಲೇ?",
    },
    "redirect_address": {
        "en": "Sorry, I can only help with your {brand} delivery. Please send the full address with house number, landmark and pincode.",
        "hinglish": "Maaf kijiye, main sirf aapki {brand} delivery mein madad kar sakta hoon. Ghar number, landmark aur pincode ke saath poora address bhejiye.",
        "hi": "माफ़ कीजिए, मैं सिर्फ़ आपकी {brand} डिलीवरी में मदद कर सकता हूँ। मकान नंबर, लैंडमार्क और पिनकोड के साथ पूरा पता भेजिए।",
        "ta": "மன்னிக்கவும், உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும். வீட்டு எண், அடையாளம், பின்கோடுடன் முழு முகவரியை அனுப்புங்கள்.",
        "kn": "ಕ್ಷಮಿಸಿ, ನಿಮ್ಮ {brand} ಡೆಲಿವರಿಗೆ ಮಾತ್ರ ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ಮನೆ ಸಂಖ್ಯೆ, ಗುರುತು ಮತ್ತು ಪಿನ್‌ಕೋಡ್ ಸಹಿತ ಪೂರ್ಣ ವಿಳಾಸ ಕಳುಹಿಸಿ.",
    },
    "close_abuse": {
        "en": "I'm sorry for the trouble. I'll stop here. If you need help with this delivery, you can reach our team at {ops}.",
        "hinglish": "Pareshani ke liye maaf kijiye. Main yahin rukta hoon. Is delivery mein madad chahiye toh hamari team se {ops} par baat kar sakte hain.",
        "hi": "परेशानी के लिए माफ़ी चाहते हैं। मैं यहीं रुकता हूँ। इस डिलीवरी में मदद चाहिए तो हमारी टीम से {ops} पर संपर्क कर सकते हैं।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இங்கே நிறுத்துகிறேன். இந்த டெலிவரி பற்றி உதவி வேண்டுமென்றால் எங்கள் குழுவை {ops} மூலம் தொடர்பு கொள்ளலாம்.",
        "kn": "ತೊಂದರೆಗಾಗಿ ಕ್ಷಮಿಸಿ. ಇಲ್ಲಿಗೆ ನಿಲ್ಲಿಸುತ್ತೇನೆ. ಈ ಡೆಲಿವರಿ ಬಗ್ಗೆ ಸಹಾಯ ಬೇಕಿದ್ದರೆ ನಮ್ಮ ತಂಡವನ್ನು {ops} ಮೂಲಕ ಸಂಪರ್ಕಿಸಬಹುದು.",
    },
    "opted_out": {
        "en": "You're unsubscribed. We won't message you again about this order.",
        "hinglish": "Aapko unsubscribe kar diya gaya hai. Is order ke baare mein aapko dobara message nahi aayega.",
        "hi": "आपको अनसब्सक्राइब कर दिया गया है। इस ऑर्डर के बारे में आपको दोबारा संदेश नहीं भेजा जाएगा।",
        "ta": "நீங்கள் விலகிவிட்டீர்கள். இந்த ஆர்டர் பற்றி மீண்டும் செய்தி அனுப்ப மாட்டோம்.",
        "kn": "ನೀವು ಸಂದೇಶಗಳಿಂದ ಹೊರಗುಳಿದಿದ್ದೀರಿ. ಈ ಆರ್ಡರ್ ಬಗ್ಗೆ ಮತ್ತೆ ಸಂದೇಶ ಕಳುಹಿಸುವುದಿಲ್ಲ.",
    },
    "clarify": {
        "en": "Sorry, I didn't get that. Do you want a new delivery day and time, or something else?",
        "hinglish": "Maaf kijiye, samajh nahi aaya. Kya aapko naya delivery din aur time chahiye, ya kuch aur?",
        "hi": "माफ़ कीजिए, समझ नहीं आया। क्या आपको नया डिलीवरी दिन और समय चाहिए, या कुछ और?",
        "ta": "மன்னிக்கவும், புரியவில்லை. புதிய டெலிவரி நாள் மற்றும் நேரம் வேண்டுமா, அல்லது வேறு ஏதாவது?",
        "kn": "ಕ್ಷಮಿಸಿ, ಅರ್ಥವಾಗಲಿಲ್ಲ. ಹೊಸ ಡೆಲಿವರಿ ದಿನ ಮತ್ತು ಸಮಯ ಬೇಕೇ, ಅಥವಾ ಬೇರೆ ಏನಾದರೂ?",
    },
    "retry_confirm": {
        "en": "No problem. Please tell me the correct details.",
        "hinglish": "Koi baat nahi. Sahi details bataiye.",
        "hi": "कोई बात नहीं। सही जानकारी बताइए।",
        "ta": "பரவாயில்லை. சரியான விவரங்களைச் சொல்லுங்கள்.",
        "kn": "ಪರವಾಗಿಲ್ಲ. ಸರಿಯಾದ ವಿವರಗಳನ್ನು ತಿಳಿಸಿ.",
    },
    "already_done": {
        "en": "This is already taken care of. For any change, our team will help you at {ops}.",
        "hinglish": "Yeh ho chuka hai. Kuch badalna ho toh hamari team {ops} par madad karegi.",
        "hi": "यह हो चुका है। कुछ बदलना हो तो हमारी टीम {ops} पर मदद करेगी।",
        "ta": "இது ஏற்கனவே முடிந்துவிட்டது. மாற்றம் வேண்டுமென்றால் எங்கள் குழு {ops} மூலம் உதவும்.",
        "kn": "ಇದು ಈಗಾಗಲೇ ಆಗಿದೆ. ಬದಲಾವಣೆ ಬೇಕಿದ್ದರೆ ನಮ್ಮ ತಂಡ {ops} ಮೂಲಕ ಸಹಾಯ ಮಾಡುತ್ತದೆ.",
    },
    "tms_error": {
        "en": "Sorry, our system is slow right now. I've passed this to our team and they'll confirm shortly.",
        "hinglish": "Maaf kijiye, abhi system slow hai. Maine yeh hamari team ko de diya hai, woh jaldi confirm karenge.",
        "hi": "माफ़ कीजिए, अभी सिस्टम धीमा है। मैंने यह हमारी टीम को दे दिया है, वे जल्द पुष्टि करेंगे।",
        "ta": "மன்னிக்கவும், அமைப்பு இப்போது மெதுவாக உள்ளது. இதை எங்கள் குழுவிடம் அனுப்பிவிட்டேன், விரைவில் உறுதிப்படுத்துவார்கள்.",
        "kn": "ಕ್ಷಮಿಸಿ, ಸಿಸ್ಟಮ್ ಈಗ ನಿಧಾನವಾಗಿದೆ. ಇದನ್ನು ನಮ್ಮ ತಂಡಕ್ಕೆ ಕಳುಹಿಸಿದ್ದೇನೆ, ಅವರು ಶೀಘ್ರದಲ್ಲೇ ಖಚಿತಪಡಿಸುತ್ತಾರೆ.",
    },
    "reminder": {
        "en": "Hi {name}, just checking: should we try delivering your {item} again? Reply with a day and time, or STOP to opt out.",
        "hinglish": "Namaste {name}, bas pooch rahe the: kya aapka {item} dobara deliver karein? Din aur time bataiye, ya STOP likhiye.",
        "hi": "नमस्ते {name}, बस पूछ रहे थे: क्या आपका {item} दोबारा डिलीवर करें? दिन और समय बताइए, या STOP लिखिए।",
        "ta": "வணக்கம் {name}, உங்கள் {item}-ஐ மீண்டும் டெலிவரி செய்யலாமா? நாள் மற்றும் நேரத்துடன் பதிலளியுங்கள், அல்லது விலக STOP அனுப்புங்கள்.",
        "kn": "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ {item} ಅನ್ನು ಮತ್ತೆ ಡೆಲಿವರಿ ಮಾಡಲೇ? ದಿನ ಮತ್ತು ಸಮಯದೊಂದಿಗೆ ಉತ್ತರಿಸಿ, ಅಥವಾ ಹೊರಗುಳಿಯಲು STOP ಕಳುಹಿಸಿ.",
    },
    "handoff_policy": {
        "en": "Thanks for telling me. I've passed this to our delivery team and they'll get back to you shortly.",
        "hinglish": "Batane ke liye shukriya. Maine yeh hamari delivery team ko de diya hai, woh jaldi aapse sampark karenge.",
        "hi": "बताने के लिए धन्यवाद। मैंने यह हमारी डिलीवरी टीम को दे दिया है, वे जल्द आपसे संपर्क करेंगे।",
        "ta": "தெரிவித்ததற்கு நன்றி. இதை எங்கள் டெலிவரி குழுவிடம் அனுப்பிவிட்டேன், விரைவில் தொடர்பு கொள்வார்கள்.",
        "kn": "ತಿಳಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದ. ಇದನ್ನು ನಮ್ಮ ಡೆಲಿವರಿ ತಂಡಕ್ಕೆ ಕಳುಹಿಸಿದ್ದೇನೆ, ಅವರು ಶೀಘ್ರದಲ್ಲೇ ಸಂಪರ್ಕಿಸುತ್ತಾರೆ.",
    },
    "human_joined": {
        "en": "A member of our delivery team has joined this chat.",
        "hinglish": "Hamari delivery team ka ek member is chat mein aa gaya hai.",
        "hi": "हमारी डिलीवरी टीम का एक सदस्य इस चैट में जुड़ गया है।",
        "ta": "எங்கள் டெலிவரி குழு உறுப்பினர் இந்த உரையாடலில் இணைந்துள்ளார்.",
        "kn": "ನಮ್ಮ ಡೆಲಿವರಿ ತಂಡದ ಸದಸ್ಯರೊಬ್ಬರು ಈ ಚಾಟ್‌ಗೆ ಸೇರಿದ್ದಾರೆ.",
    },
}

MAX_DAY = {"en": "{d}", "hinglish": "{d}", "hi": "{d}", "ta": "{d}", "kn": "{d}"}


def t(key: str, lang: str, **kw) -> str:
    table = T[key]
    s = table.get(lang) or table["en"]
    return s.format(**kw)
