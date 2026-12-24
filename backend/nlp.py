"""Small, explainable Arabic humanitarian text analysis for synthetic reports.

This module deliberately uses no hosted service or trained language model. Its
similarity and risk outputs are decision support only and require human review.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone


CATEGORY_TERMS = {
    "Waste": ("نفايات", "زباله", "قمامه", "مكب", "حاويه", "تراكم القمامة", "trash"),
    "Sewage": ("صرف صحي", "مجاري", "مياه عادمة", "طفح", "بالوعة", "sewage"),
    "WaterShortage": ("نقص مياه", "انقطاع المياه", "ما في مي", "مافي مي", "عطش", "مياه الشرب"),
    "WaterContamination": ("تلوث المياه", "مياه ملوثة", "ريحة المياه", "لون الماء", "contaminated water"),
    "Flooding": ("فيضان", "سيول", "مطر", "تجمع مياه", "غرق", "شتوية", "rain"),
    "Shelter": ("خيمة", "خيام", "مأوى", "سقف", "نايلون", "انهيار", "shelter"),
    "FoodShortage": ("نقص غذاء", "نقص طعام", "خبز", "وجبات", "food"),
    "MedicalSupplies": ("دواء", "أدوية", "مستلزمات طبية", "ضماد", "علاج", "medicine"),
    "HealthEnvironment": ("مرض", "حمى", "حشرات", "قوارض", "تسمم", "صحي", "وباء"),
    "Power": ("كهرباء", "انقطاع الكهرباء", "مولد", "إنارة", "طاقة"),
    "Hygiene": ("نظافة", "صابون", "حمام", "مراحيض", "حفاظات", "hygiene"),
    "Other": (),
}

_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_NON_WORD = re.compile(r"[^\w\u0600-\u06ff]+", re.UNICODE)
# Negation and emergency terms intentionally remain in the token stream.
STOPWORDS = {"في", "من", "الى", "على", "عن", "مع", "هذا", "هذه", "هناك", "الذي", "التي"}
NEGATIONS = {"لا", "ليس", "مش", "ما", "بدون", "غير"}
_SYNONYMS = {
    "زباله": "نفايات", "قمامه": "نفايات", "قمامة": "نفايات", "القمامة": "نفايات",
    "مي": "مياه", "المياه": "مياه", "المي": "مياه", "المجاري": "صرف", "مجاري": "صرف",
    "خيم": "خيام", "الخيم": "خيام", "الخيمه": "خيام", "الخيمة": "خيام",
    "طحين": "غذاء", "خبز": "غذاء", "وجبات": "غذاء", "طعام": "غذاء", "اكل": "غذاء",
    "ادويه": "دواء", "أدوية": "دواء", "علاج": "دواء", "ضمادات": "دواء",
}
IMMEDIATE_TERMS = (
    "حريق", "انهيار", "غرق طفل", "محاصر", "نزيف", "اختناق", "تسرب غاز", "خطر مباشر", "اصابة خطيرة",
)
SEVERITY_TERMS = {
    5: ("حريق", "انهيار", "تسمم", "نزيف", "اصابة خطيرة", "مياه ملوثة", "غرق"),
    4: ("طفح", "تلوث", "نقص حاد", "مياه عادمة", "خيمة ممزقة", "دواء ضروري"),
    3: ("تراكم", "انقطاع", "تسرب", "مشكلة", "نقص"),
    2: ("محدود", "بسيط", "جزئي"),
}
URGENCY_TERMS = {5: ("الان", "فورا", "عاجل", "مباشر", "محاصر", "الليلة"),
                 4: ("اليوم", "سريع", "مستمر"), 2: ("لاحقا", "غير عاجل")}


def normalize_arabic(value: str | None) -> str:
    value = unicodedata.normalize("NFC", value or "").lower()
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = _DIACRITICS.sub("", value).replace("ـ", "")
    value = value.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي", "ة": "ه"}))
    value = re.sub(r"(.)\1{2,}", r"\1", value)
    tokens = [token for token in _NON_WORD.sub(" ", value).split() if token not in STOPWORDS]
    return " ".join(_SYNONYMS.get(token, token) for token in tokens)


def classify_category(title: str, description: str, fallback: str = "Other") -> tuple[str, list[str]]:
    text = normalize_arabic(f"{title} {description}")
    scores = {category: sum(text.count(normalize_arabic(term)) for term in terms)
              for category, terms in CATEGORY_TERMS.items()}
    category, score = max(scores.items(), key=lambda pair: pair[1])
    if score <= 0:
        return (fallback if fallback in CATEGORY_TERMS else "Other"), []
    matched = [term for term in CATEGORY_TERMS[category] if normalize_arabic(term) in text]
    return category, matched[:4]


def _ngrams(text: str, n: int) -> Counter:
    compact = text.replace(" ", "_")
    return Counter(compact[i:i+n] for i in range(max(0, len(compact) - n + 1)))


def text_similarity(left: str, right: str) -> float:
    """Cosine similarity over lightweight word and character TF-like counts."""
    a, b = normalize_arabic(left), normalize_arabic(right)
    if not a or not b:
        return 0.0
    ca, cb = Counter(a.split()), Counter(b.split())
    ca.update({"@" + " ".join(a.split()[i:i+2]): 1.15 for i in range(max(0, len(a.split())-1))})
    cb.update({"@" + " ".join(b.split()[i:i+2]): 1.15 for i in range(max(0, len(b.split())-1))})
    ca.update({"#" + k: v * .55 for k, v in _ngrams(a, 3).items()})
    cb.update({"#" + k: v * .55 for k, v in _ngrams(b, 3).items()})
    dot = sum(v * cb.get(k, 0) for k, v in ca.items())
    norm_a = math.sqrt(sum(v * v for v in ca.values()))
    norm_b = math.sqrt(sum(v * v for v in cb.values()))
    return round(dot / (norm_a * norm_b), 4) if norm_a and norm_b else 0.0


def cluster_compatibility(*, camp_id: int, other_camp_id: int, category: str,
                          other_category: str, area: str, other_area: str,
                          text: str, other_text: str, occurred_at: datetime,
                          other_occurred_at: datetime, threshold: float = .01,
                          problem_location: str | None = None,
                          other_problem_location: str | None = None) -> dict:
    """Require camp, category, area and time agreement in addition to text."""
    same_camp = camp_id == other_camp_id
    same_category = category == other_category
    same_area = bool(normalize_arabic(area)) and normalize_arabic(area) == normalize_arabic(other_area)
    location_similarity = 0.0
    if problem_location and other_problem_location:
        left_location = normalize_arabic(problem_location)
        right_location = normalize_arabic(other_problem_location)
        location_similarity = text_similarity(left_location, right_location)
        same_location = left_location == right_location or location_similarity >= .50
    else:
        same_location = True  # older reports have no separate landmark field
    left = occurred_at.replace(tzinfo=None) if occurred_at.tzinfo else occurred_at
    right = other_occurred_at.replace(tzinfo=None) if other_occurred_at.tzinfo else other_occurred_at
    hours = abs((left - right).total_seconds()) / 3600
    similarity = text_similarity(text, other_text)
    accepted = same_camp and same_category and same_area and same_location and hours <= 72 and similarity >= threshold
    return {"eligible": accepted, "same_camp": same_camp, "same_category": same_category,
            "same_area": same_area, "same_problem_location": same_location, "hours_apart": round(hours, 1),
            "location_similarity": round(location_similarity, 4), "text_similarity": similarity,
            "reasons": [label for ok, label in ((same_camp, "المخيم نفسه"), (same_category, "نوع المشكلة نفسه"),
                      (same_area, "المنطقة نفسها"), (same_location, "معلم المشكلة متوافق"), (hours <= 72, "الفترة متقاربة"),
                      (similarity >= threshold, "تشابه وصفي كافٍ")) if ok]}


def distinct_reporter_key(identifier: str | None, *, secret: str, kind: str = "phone") -> str | None:
    """HMAC a normalized phone; demo IDs remain supported for legacy records."""
    if kind == "phone":
        raw = (identifier or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
        phone = re.sub(r"[^0-9+]", "", raw)
        if not phone:
            return None
        normalized = "phone:" + phone
    elif kind == "demo_id":
        demo_id = normalize_arabic(identifier)
        if not demo_id:
            return None
        normalized = "demo:" + demo_id
    else:
        raise ValueError("Unsupported reporter identifier kind.")
    if not secret:
        raise ValueError("A separate reporter HMAC key is required.")
    return hmac.new(secret.encode(), normalized.encode(), hashlib.sha256).hexdigest()


def assess_report(title: str, description: str, category: str | None = None) -> dict:
    text = normalize_arabic(f"{title} {description}")
    inferred_category, matched = classify_category(title, description, category or "Other")
    immediate = any(normalize_arabic(term) in text for term in IMMEDIATE_TERMS)
    # Conservative keyword rule: if a danger term is locally negated, don't trigger it.
    for term in IMMEDIATE_TERMS:
        normalized = normalize_arabic(term)
        if normalized in text:
            preceding = text[max(0, text.find(normalized) - 12):text.find(normalized)].split()
            if any(word in NEGATIONS for word in preceding[-2:]):
                immediate = False
    severity = next((level for level, terms in SEVERITY_TERMS.items()
                     if any(normalize_arabic(term) in text for term in terms)), 3)
    urgency = next((level for level, terms in URGENCY_TERMS.items()
                    if any(normalize_arabic(term) in text for term in terms)), 3)
    impact = 4 if any(term in text for term in ("المخيم", "المنطقه", "عدة خيام", "كل الحي")) else 3
    vulnerability = 3  # never inferred from reporter identity
    escalation = 4 if any(term in text for term in ("يزداد", "انتشر", "مستمر", "كل يوم")) else 2
    return {"category": inferred_category, "matched_terms": matched, "severity": severity,
            "urgency": urgency, "impact": impact, "vulnerability": vulnerability,
            "escalation_risk": escalation, "immediate_danger": immediate}


def dynamic_risk(*, severity: int, urgency: int, distinct_reporters: int,
                 impact: int, continuity: int, immediate_danger: bool = False) -> dict:
    """Weighted 0-100 proposal; counts saturate and one emergency report can override."""
    factors = [
        ("severity", severity, 30, (severity - 1) * 25),
        ("urgency", urgency, 20, (urgency - 1) * 25),
        ("distinct_reporters", distinct_reporters, 20, min(100, max(0, distinct_reporters - 1) * 12 + (25 if distinct_reporters else 0))),
        ("impact", impact, 15, (impact - 1) * 25),
        ("continuity", continuity, 15, min(100, max(0, continuity - 1) * 25)),
    ]
    raw_score = sum(weight * points / 100 for _, _, weight, points in factors)
    score = round(raw_score)
    level = "Critical" if score >= 75 else "High" if score >= 50 else "Medium" if score >= 25 else "Low"
    if immediate_danger:
        level = "Critical"
    return {"score": score, "level": level, "immediate_danger": immediate_danger,
            "factors": [{"key": key, "value": value, "weight": weight,
                         "points": round(points, 1), "contribution": round(weight * points / 100, 1)}
                        for key, value, weight, points in factors]}
