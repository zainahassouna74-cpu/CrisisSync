"""Arabic text helpers shared by the risk model (training and live use) and clustering."""
import math
import re
from collections import Counter

LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه", "ـ": ""})
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
STOPWORDS = {"في", "من", "الي", "علي", "عن", "مع", "هذا", "هذه", "هناك", "الذي", "التي", "و", "يا", "كل"}
SYNONYMS = {"مي": "مياه", "المي": "مياه", "ميه": "مياه", "الميه": "مياه", "الماء": "مياه", "قمامه": "نفايات",
            "القمامه": "نفايات", "زباله": "نفايات", "الزباله": "نفايات", "مجاري": "صرف", "المجاري": "صرف",
            "ولاد": "اطفال", "الولاد": "اطفال", "خيم": "خيام", "الخيم": "خيام", "كهربا": "كهرباء", "الكهربا": "كهرباء"}
NEGATORS = {"لا", "ولا", "ما", "وما", "مش", "ومش", "ليس", "ليست", "لم", "ولم", "لن", "بدون", "دون", "بلا", "مافي", "مافيش", "غير"}
NEGATION_WINDOW = 3

# General ideas that many different sentences share. Each becomes one extra feature ("@many"),
# which helps a small model understand wording it has never seen. Written as word beginnings.
CONCEPTS = {
    "many": "مءات ميات ميه الاف عشرات جميع كامل واسع هاءل كلنا العالم الناس تفشي منتشر انتشر معبي",
    "minor": "قليل بسيط صغير خفيف شوي محدود بشويش هادي",
    "request": "نقترح نطلب طلب ياريت اضافي زياده زيدو احتياط بدل استفسار نرغب دوري",
    "still_ok": "متوفر موجود كافي بتكفي تكفي يكفي يمكن شغال عادي سليم صافي ثابت تمام ماشي",
    "ran_out": "نفد نفاد خلص انقطع انقطاع مقطوع توقف وقف تعطل خربان خرب معدوم",
    "sick": "مرض مرضي اسهال قيء حمي عدوي جفاف جرب تسمم سوء جروح مصاب اصيب اصابه جرح",
    "worse": "تتدهور بتتدهور تسوء بتسوء حرج حرجه يرتفع بيعلي بتعلي تزداد بتكبر ينتشر بيمتد خطير شديد حاد",
    "homeless": "العراء عرا الشارع برا ماوي نازحين",
    "soon": "خلال قبل قرب قربت بدات بلشت يبدا",
    "water": "مياه خزان حنفيه صنبور عطش شرب ماتور مضخه", "dirty": "ملوث تلوث اصفر عكر ريحه راءحه طعم دود ديدان",
    "sewage": "صرف عادمه منهل طفح طافح جوره امتصاصيه بالوعه", "rain": "مطر امطار شتا شتويه سيل فيضان غرق غمر منخفض",
    "waste": "نفايات حاويه مكب كيس اكياس حاويات", "shelter": "خيمه خيام شادر سقف ماوي وتد اعمده عمدان",
    "fire": "حريق نار نيران غاز وقود سولار حطب طفايه شرار دخان ولعت", "power": "كهرباء بطاري شمسي طاقه اناره عتمه شحن لمبه سلك تيار",
    "food": "طعام غذاء خبز وجبه وجبات طرد طرود كوبونه تكيه حليب جوع اكل طحين", "medicine": "دواء دوا ادويه انسولين علاج ضماد شاش مضاد عياده مسكن كلي",
    "pests": "حشرات برغوث براغيث بعوض ناموس فيران قوارض كلاب ذباب", "hygiene": "صابون حمام مراحيض نظافه حفاض فوط مغسله",
    "orphans": "يتيم ايتام كفاله معيل يعتني متروك وحيد لحاله اهلهم", "skin": "جلد جرب حكه طفح حب قمل مرهم مراهم تقرح حساسيه",
    "path": "ممر طريق مسدود مسكر مغلق ردم ركام مرور", "structure": "جدار حيط سور جسر مبني ماسوره انبوب شقوق تشقق درج",
}
CONCEPTS = {name: tuple(word.replace("ء", "ي") for word in words.split()) for name, words in CONCEPTS.items()}


def normalize(text: str | None) -> str:
    """Unify letter forms, digits and spacing without removing any meaning."""
    text = DIACRITICS.sub("", (text or "").lower()).translate(LETTERS).translate(DIGITS)
    text = re.sub(r"(.)\1{2,}", r"\1", text)
    return " ".join(re.findall(r"[\w]+", text))


def stem(word: str) -> str:
    """Remove the most common Arabic prefixes: and/with/for + the."""
    for prefix in ("وال", "بال", "عال", "لل", "ال"):
        if word.startswith(prefix) and len(word) - len(prefix) >= 3:
            return word[len(prefix):]
    return word


def tokens(text: str | None) -> list[str]:
    """Stemmed words. Words right after a negation get a 'NOT_' mark, so
    'no fire' and 'fire' are different features for the model."""
    result, negated = [], 0
    for word in normalize(text).split():
        if word in NEGATORS:
            negated = NEGATION_WINDOW
            result.append(word)
        elif word not in STOPWORDS:
            word = stem(SYNONYMS.get(word, word))
            result.append("NOT_" + word if negated else word)
            negated = max(0, negated - 1)
    return result


def features(text: str | None) -> list[str]:
    """Single words, word pairs, 3-4 letter pieces (they tolerate dialect spelling) and concepts."""
    words = tokens(text)
    pairs = [f"{a} {b}" for a, b in zip(words, words[1:])]
    pieces = [f"#{padded[i:i + n]}" for word in words for padded in [f"_{word}_"]
              for n in (3, 4) for i in range(len(padded) - n + 1)]
    concepts = [f"@{name}" if not word.startswith("NOT_") else f"@NOT_{name}"
                for word in words for name, starts in CONCEPTS.items()
                if word.removeprefix("NOT_").replace("ء", "ي").startswith(starts)]
    return words + pairs + pieces + concepts * 6      # repeated, because concepts are more reliable than single words


def similarity(left: str | None, right: str | None, rarity=lambda term: 1.0) -> float:
    """Cosine similarity (0 to 1). Rare words count more than common ones when 'rarity' is given.
    Concepts are skipped: they show the same topic, not the same event."""
    a, b = ({term: rarity(term) * math.sqrt(count) for term, count in Counter(features(text)).items() if term[0] != "@"}
            for text in (left, right))
    dot = sum(value * b.get(term, 0) for term, value in a.items())
    size = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return dot / size if size else 0.0
