"""The project's previous keyword rules, kept only so ml/train.py can compare against them.

The old code produced a 0-100 score with four levels; Critical is counted here as High.
"""
from backend.services.text import normalize

IMMEDIATE = ("حريق", "انهيار", "غرق طفل", "محاصر", "نزيف", "اختناق", "تسرب غاز", "خطر مباشر", "اصابة خطيرة")
SEVERITY = {5: ("حريق", "انهيار", "تسمم", "نزيف", "اصابة خطيرة", "مياه ملوثة", "غرق"),
            4: ("طفح", "تلوث", "نقص حاد", "مياه عادمة", "خيمة ممزقة", "دواء ضروري"),
            3: ("تراكم", "انقطاع", "تسرب", "مشكلة", "نقص"), 2: ("محدود", "بسيط", "جزئي")}
URGENCY = {5: ("الان", "فورا", "عاجل", "مباشر", "محاصر", "الليلة"), 4: ("اليوم", "سريع", "مستمر"), 2: ("لاحقا", "غير عاجل")}
NEGATIONS = {"لا", "ليس", "مش", "ما", "بدون", "غير"}


def _level(text, table):
    return next((level for level, terms in table.items() if any(normalize(t) in text for t in terms)), 3)


def predict(text: str) -> str:
    text = normalize(text)
    severity, urgency = _level(text, SEVERITY), _level(text, URGENCY)
    impact = 4 if any(t in text for t in ("المخيم", "المنطقه", "عده خيام")) else 3
    immediate = False
    for term in map(normalize, IMMEDIATE):
        at = text.find(term)
        if at >= 0 and not any(w in NEGATIONS for w in text[max(0, at - 12):at].split()[-2:]):
            immediate = True
    # Old formula for one reporter and no repetition: severity 30, urgency 20, reporters 20, impact 15.
    score = round((30 * (severity - 1) + 20 * (urgency - 1) + 15 * (impact - 1)) * 0.25 + 20 * 0.25)
    return "High" if immediate or score >= 50 else "Medium" if score >= 25 else "Low"
