import re
import unicodedata
from difflib import SequenceMatcher
from datetime import datetime


WEIGHTS = {
    "title": 35,
    "description": 35,
    "category": 10,
    "location": 10,
    "time": 5,
    "status": 5,
}
POSSIBLE_THRESHOLD = 55
LIKELY_THRESHOLD = 75
ACTIVE_STATUSES = {"Submitted", "Verified", "Assigned", "In Progress"}

_ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_PUNCTUATION = re.compile(r"[^\w\u0600-\u06ff]+", re.UNICODE)
_STOPWORDS = {
    "في", "من", "الى", "إلى", "عن", "على", "عند", "مع", "ان", "إن",
    "هذا", "هذه", "هناك", "يوجد", "توجد", "قرب", "ل", "و",
}


def normalize_arabic(text):
    text = unicodedata.normalize("NFC", text or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = _ARABIC_DIACRITICS.sub("", text)
    text = text.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
    text = text.replace("ى", "ي").replace("ئ", "ي").replace("ؤ", "و")
    text = text.replace("ة", "ه").replace("گ", "ك")
    text = re.sub(r"(.)\1{2,}", r"\1", text)
    text = text.replace("\u0640", "")
    text = _PUNCTUATION.sub(" ", text)
    tokens = [token for token in text.split() if token not in _STOPWORDS]
    return " ".join(tokens)


def token_similarity(left, right):
    left_tokens = set(normalize_arabic(left).split())
    right_tokens = set(normalize_arabic(right).split())
    if not left_tokens or not right_tokens:
        return 0
    intersection = left_tokens & right_tokens
    union = left_tokens | right_tokens
    jaccard = len(intersection) / len(union)
    sequence = SequenceMatcher(None, normalize_arabic(left), normalize_arabic(right)).ratio()
    return min(1, (jaccard * 0.65) + (sequence * 0.35))


_LOCATION_MARKERS = (
    "مدخل", "ممر", "ساحه", "ساحة", "شمال", "جنوب", "شرق", "غرب",
    "خيمه", "خيمة", "نقطه", "نقطة", "شارع", "مخيم", "قطاع", "مياه",
)


def location_tokens(*texts):
    combined = normalize_arabic(" ".join(texts))
    tokens = set(combined.split())
    return {token for token in tokens if token in _LOCATION_MARKERS or len(token) >= 5}


def location_similarity(left, right):
    left_tokens = location_tokens(left)
    right_tokens = location_tokens(right)
    if not left_tokens or not right_tokens:
        return 0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def time_similarity(left, right):
    if not left or not right:
        return 0
    if isinstance(left, str):
        left = datetime.fromisoformat(left.replace("Z", "+00:00"))
    if isinstance(right, str):
        right = datetime.fromisoformat(right.replace("Z", "+00:00"))
    if getattr(left, "tzinfo", None) is not None:
        left = left.replace(tzinfo=None)
    if getattr(right, "tzinfo", None) is not None:
        right = right.replace(tzinfo=None)
    days = abs((left - right).total_seconds()) / 86400
    if days <= 1:
        return 1
    if days <= 7:
        return 0.75
    if days <= 30:
        return 0.5
    return 0


def status_similarity(left, right):
    if left == right and left in ACTIVE_STATUSES:
        return 1
    if left == right:
        return 0.6
    if left in ACTIVE_STATUSES and right in ACTIVE_STATUSES:
        return 0.7
    return 0.3


def similarity(left, right):
    title = token_similarity(left.title, right.title)
    description = token_similarity(left.description, right.description)
    category = normalize_arabic(left.category) == normalize_arabic(right.category)
    location = location_similarity(
        " ".join((left.title, left.description)),
        " ".join((right.title, right.description)),
    )
    time = time_similarity(left.created_at, right.created_at)
    status = status_similarity(left.status, right.status)
    score = (
        title * WEIGHTS["title"]
        + description * WEIGHTS["description"]
        + (10 if category else 0)
        + location * WEIGHTS["location"]
        + time * WEIGHTS["time"]
        + status * WEIGHTS["status"]
    )
    text_score = (title * WEIGHTS["title"] + description * WEIGHTS["description"]) / (
        WEIGHTS["title"] + WEIGHTS["description"]
    )
    return round(score), {
        "title": round(title * 100),
        "description": round(description * 100),
        "category": bool(category),
        "location": round(location * 100),
        "time": round(time * 100),
        "status": round(status * 100),
        "text_score": round(text_score * 100),
    }
