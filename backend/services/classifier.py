"""Read a report's title and description, and return its risk level and category.

Two parts work together:
1. A small TF-IDF + Logistic Regression model, trained offline by ml/train.py. Its weights are
   stored in ml/model.json, so the server needs no machine-learning library.
2. Safety rules that look for life-threatening situations and respect negation ("no fire").

Only the title and description are used. Names, IDs and phone numbers never reach this file.
"""
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .text import NEGATORS, features, normalize

MODEL_PATH = Path(__file__).resolve().parents[2] / "ml" / "model.json"
MIN_CONFIDENCE = 0.50      # below this, a person should check the prediction
MIN_WORDS = 4              # very short reports are always checked by a person

# Patterns run on normalized text (ة→ه, أ→ا, ى→ي). \w* covers word endings.
DANGER_PATTERNS = {
    "حريق": r"(?:ال)?حريق\w*|(?:شبت|ولعت|اشتعلت|مسكت|علقت) (?:ال)?(?:نار|نيران)|اشتعال",
    "انهيار أو سقوط": r"انهار\w*|انهيار|(?:السقف|الحيط|المبني|الجدار|حيط الحمام) (?:وقع|سقط|نزل)|(?:وقع|سقط)\w* (?:السقف|الحيط|المبني|الجدار)|المبني المتضرر وقع",
    "أشخاص عالقون": r"محاصر\w*|عالق\w*|تحت (?:الركام|الانقاض|الردم)",
    "غرق شخص": r"بيغرق|يغرق|غريق|(?:غرق|غرقت|غرقان) (?:ال)?(?:طفل|طفله|ولد|بنت|شخص|واحد|رجل|مره)",
    "تسرب غاز أو اختناق": r"تسر[بي]ب? (?:ال)?غاز|ريحه (?:ال)?غاز|(?:ال)?اختناق|بيختنق\w*|تختنق|مختنق\w*|يخنق|خانق",
    "نزيف أو فقدان وعي": r"نزيف|ب?ينزف|فاقد\w* (?:ال)?وعي|فقد\w* (?:ال)?وعي|اغمي|مغمي|اغماء|غيبوبه",
    "صعقة كهربائية": r"انصعق|صعقه|صعق|سلك (?:كهربا\w* )?مكشوف\w*",
    "تسمم": r"تسمم|انسمم\w*|حالات تسمم",
    "جسم متفجر": r"(?:غير|مش) منفجر\w*|قذيفه|لغم|صاروخ|جسم مشبوه",
    "توقف جهاز منقذ للحياة": r"(?:توقف|وقف|انقطع|خلص|نفد)\w* (?:جهاز )?(?:ال)?اكسجين|(?:ال)?اكسجين (?:وقف|خلص|انقطع|نفد)",
}
# Project policy: these problems are always High, whatever the model says (see docs/needs-study.md).
# {t} = tents or shelters, {h} = tents or homes, {gap} = up to five words in between.
TENTS = r"(?:ال|لل|عال|بال|وال)?(?:خيم\w*|خيام\w*|شادر\w*|شوادر\w*|مخيم\w*|ماوي\w*)"
HOMES = rf"(?:{TENTS}|(?:ال|لل|عال|بال)?(?:بيوت\w*|بيت\w*|منازل\w*|غرف))"
GAP = r"(?: \w+){0,5} "
FLOOD = r"\w*(?:غرق|غارق|غمر|انغمر|فيضان|فاض)\w*|(?:دخل|فات|وصل|تدخل|داخل)\w*(?: \w+){0,2} (?:ال|و)?(?:مي|مياه|مطر|شتا|امطار)|(?:ال)?(?:مي|مياه)(?: \w+){0,2} (?:دخل|فات|وصل)\w*"
DAMAGE = r"(?:ال)?\w*(?:تلف|تالف|تمزق|ممزق|انشق|مشقوق|اقتلع|قلع|اهتر|مهتر|تضرر|متضرر|دلف|يسرب|يتسرب|طارت|مالت|مايل)\w*"
SEWAGE = r"(?:ال)?(?:مجاري|مياه عادمه|مياه الصرف|مي وسخه|المي الوسخه|المياه العادمه|صرف صحي|الصرف الصحي|جوره|الجوره|الحفره الامتصاصيه|حفره امتصاصيه)"
POLICY_PATTERNS = {
    "غرق الخيام": rf"(?:{FLOOD}){GAP}{TENTS}|{TENTS}{GAP}(?:{FLOOD})",
    "تلف الخيام والمأوى": rf"{DAMAGE}{GAP}{TENTS}|{TENTS}{GAP}{DAMAGE}|(?:بلا|بدون) (?:ماوي|خيمه|خيم|خيام)|(?:ال)?سقف(?: \w+){0,2} (?:بيدلف|يدلف)|جرف\w*(?: \w+){0,2} {TENTS}",
    "وصول المجاري إلى الخيام أو البيوت": rf"{SEWAGE}{GAP}{HOMES}|(?:طفح|طفحت|طافحه|فاض\w*){GAP}{HOMES}|{SEWAGE}{GAP}(?:ال|بال)?(?:شتا|مطر|امطار)",
    "الجوع": r"(?:ال)?جوع\w*|(?:ال)?جاي?ع\w*|(?:بلا|بدون|ما في|ما عندهم|لا يوجد)(?: \w+){0,2} (?:طعام|اكل|لقمه)|سوء (?:ال)?تغذيه|ولا لقمه",
    "أمراض جلدية معدية": r"(?:ال)?جرب|(?:امراض|مرض|عدوي|التهابات) (?:ال)?جلد\w*|طفح جلدي|حب(?:وب)? وحكه|حب وطفح|جلدهم \w+",
    "أطفال بلا أهل أو أيتام بلا رعاية": r"(?:فقدوا|راحوا) \w+|(?:طفل|طفله|ولد|بنت|اطفال|ولاد|رضيع)(?: \w+){0,5} (?:وحيد\w*|لحاله\w*|وحدها|وحده|متروك|بلا اهل)|(?:ال)?ايتام(?: \w+){0,4} (?:(?:بلا|بدون|ما الهم) (?:ماوي|معيل|اهل|خيمه|طعام|حدا|ملابس)|نايمين|ينامون|مشلعين|مشردين)|بلا معيل|غير مصحوبين",
}
MINOR = {"صغير", "صغيره", "بسيط", "بسيطه", "خفيف", "خفيفه", "قليلا", "شوي", "قرب", "تقترب", "قريبه", "بعيده", "بعيد", "ممكن", "قد", "اذا", "لو", "قبل", "للوقايه", "الوقايه", "توعيه", "التسجيل", "استفسار", "نسال"}
HEDGES = {"خايف", "خايفين", "نخاف", "خوف", "خوفا", "خشيه", "نخشي", "ممكن", "يمكن", "قد", "احتمال", "لو", "اذا", "قبل", "بخاف", "طفايه", "خطر", "صلاحيه"}
OVER = {"اخماد", "اخماده", "اخمد", "طفي", "طفيناه", "طفيناها", "انطفا", "انطفي", "السيطره"}


def find_danger(text: str) -> tuple[list[str], list[str]]:
    """Return (active dangers, uncertain dangers). Negated dangers are ignored."""
    active, uncertain = [], []
    over = bool(OVER & set(normalize(text).split()))         # "the fire was put out"
    for label, pattern in DANGER_PATTERNS.items():
        for sentence in re.split(r"[.!؟?؛;\n]", text):
            clean = normalize(sentence)
            for match in re.finditer(rf"\b[وفب]?(?:{pattern})\b", clean):
                before = clean[:match.start()].split()[-4:]
                if any(word in NEGATORS for word in before[-3:]):
                    continue
                doubtful = any(word in HEDGES or word[1:] in HEDGES for word in before) or (over and label == "حريق")
                (uncertain if doubtful else active).append(label)
    return sorted(set(active)), sorted(set(uncertain) - set(active))


@lru_cache(maxsize=1)
def load_model() -> dict:
    if not MODEL_PATH.exists():
        raise RuntimeError("ml/model.json is missing. Run: python -m ml.train")
    return json.loads(MODEL_PATH.read_text("utf-8"))


def find_policy(text: str) -> list[str]:
    """Problems that project policy puts at High. Small, negated or only possible problems do not count."""
    found = []
    for label, pattern in POLICY_PATTERNS.items():
        for sentence in re.split(r"[.!؟?؛;،,\n]", text):
            clean = normalize(sentence)
            for match in re.finditer(rf"\b[وفب]?(?:{pattern})\b", clean):
                before = clean[:match.start()].split()[-3:]
                around = set(before) | set(match.group().split()) | set(clean[match.end():].split()[:2])
                if not any(word in NEGATORS for word in before) and not around & MINOR:
                    found.append(label)
    return sorted(set(found))


SKIP_IN_REASONS = {"اي", "بس", "قرب", "جنب", "عند", "بعد", "من", "الي", "شوي", "لسا", "واحد", "صار", "يوجد", "ذلك", "منذ", "حالي"}


def predict(task: str, text: str) -> tuple[dict[str, float], list[str]]:
    """Return the probability of each class, and the words that supported the winner."""
    model = load_model()[task]
    weights, counts = model["weights"], Counter(features(text))
    # TF-IDF: (1 + log count) x rarity of the term, scaled to length 1.
    vector = {term: (1 + math.log(count)) * weights[term][0] for term, count in counts.items() if term in weights}
    length = math.sqrt(sum(v * v for v in vector.values())) or 1.0
    scores = [bias + sum(value / length * weights[term][1 + i] for term, value in vector.items())
              for i, bias in enumerate(model["bias"])]
    highest = max(scores)
    exponents = [math.exp(score - highest) for score in scores]
    probabilities = {name: e / sum(exponents) for name, e in zip(model["classes"], exponents)}
    winner = 1 + max(range(len(scores)), key=scores.__getitem__)
    words = sorted((t for t in vector if t[0] not in "#@" and " " not in t and t not in NEGATORS
                    and len(t) > 2 and t.removeprefix("NOT_") not in SKIP_IN_REASONS),
                   key=lambda term: -vector[term] * weights[term][winner])
    reasons = [w.replace("NOT_", "نفي: ") for w in words if weights[w][winner] > 0][:4]
    return probabilities, reasons


def rarity(term: str) -> float:
    """How unusual a term is in the training reports (the IDF part of TF-IDF)."""
    known = load_model()["risk"]["weights"].get(term)
    return known[0] if known else 6.0


def suggest_category(title: str, description: str) -> tuple[str, float]:
    probabilities, _ = predict("category", f"{title}. {description}")
    best = max(probabilities, key=probabilities.get)
    return best, round(probabilities[best], 2)


def assess(title: str, description: str) -> dict:
    """The full automatic risk assessment of one report."""
    text = f"{title}. {description}"
    probabilities, words = predict("risk", text)
    model_level = level = max(probabilities, key=probabilities.get)
    confidence = round(probabilities[level], 2)
    dangers, uncertain = find_danger(text)
    policies = find_policy(text)
    if dangers or policies:
        level = "High"
    checks = []
    if confidence < MIN_CONFIDENCE:
        checks.append("ثقة النموذج منخفضة")
    if len(normalize(description).split()) < MIN_WORDS:
        checks.append("الوصف قصير جدًا")
    if uncertain:
        checks.append("ذكر خطر غير مؤكد أو انتهى: " + "، ".join(uncertain))
    if dangers and model_level == "Low":
        checks.append("قواعد السلامة والنموذج مختلفان")
    return {"level": level, "immediate_danger": bool(dangers), "confidence": confidence,
            "needs_review": bool(checks), "words": words, "dangers": dangers, "policies": policies, "checks": checks}
