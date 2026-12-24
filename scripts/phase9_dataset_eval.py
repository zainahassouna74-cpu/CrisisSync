"""Create a deterministic synthetic Arabic dataset and evaluate clustering locally."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.nlp import text_similarity
CAMPS = [(1, "JAB-01"), (2, "BCH-02"), (3, "NUS-03"), (4, "KNY-04"), (5, "RAF-05")]
CASES = [
    ("Waste", "نفايات متراكمة قرب المدخل", "القمامة صارت عالية عند مدخل الحي", "في كومة زبالة جنب المدخل"),
    ("Sewage", "طفح صرف صحي قرب الممر", "مياه المجاري طالعة بجانب الممر", "في طفح من البالوعة عند الممر"),
    ("WaterShortage", "انقطاع مياه الشرب في المنطقة", "ما في مي للشرب بالحي", "مياه الشرب مقطوعة من الصبح"),
    ("WaterContamination", "تغير لون مياه الشرب ورائحتها", "ريحة المي غريبة ولونها متغير", "الماء شكله ملوث عند نقطة التوزيع"),
    ("Flooding", "تجمع مياه الأمطار في الساحة", "المطر غرق الساحة والممر", "المي متجمعة بعد الشتوية"),
    ("Shelter", "تمزق أغطية الخيام بعد الرياح", "الخيم تضررت والنايلون طار", "سقف الخيمة ممزق من الهوا"),
    ("FoodShortage", "نقص المواد الغذائية في الحي", "ما وصل طحين وخبز للمنطقة", "الوجبات قليلة من يومين"),
    ("MedicalSupplies", "نقص أدوية ومستلزمات طبية", "ما في ضمادات كافية بالنقطة", "الأدوية الأساسية خلصت"),
]
AREAS = ["المنطقة الشمالية", "المنطقة الجنوبية", "الساحة الشرقية", "قرب المركز الصحي",
         "الشارع الساحلي", "الحي الغربي", "المدخل الرئيسي", "ممر الخيام"]


def build_dataset():
    rows, group_id = [], 0
    base = datetime(2026, 12, 1, 8)
    for camp_id, camp_code in CAMPS:
        for index, (category, *texts) in enumerate(CASES):
            area = AREAS[(index + camp_id) % len(AREAS)]
            for n in range(8):
                group_id += 1 if n == 0 else 0
                variant = texts[n % len(texts)]
                extra = (" والمشكلة مستمرة من امبارح" if n % 3 == 0 else
                         " نرجو إرسال فريق" if n % 3 == 1 else " والحالة تزداد")
                rows.append({"id": len(rows) + 1, "camp_id": camp_id, "camp_code": camp_code,
                    "area": area, "category": category, "title": variant[:70],
                    "problem_location": "مدخل الحي",
                    "description": variant + extra, "created_at": (base + timedelta(days=index*2, hours=n*3)).isoformat(),
                    "ground_truth_cluster": f"c{camp_id}-{index}",
                    "synthetic_reporter_id": f"syn-{camp_id}-{index}-{0 if n in (0,1) else n}",
                    "hard_case": "repeat_same_reporter" if n == 1 else "paraphrase"})
        for index, (category, *_texts) in enumerate(CASES):
            separate = ["تلفت حاوية صغيرة وتحتاج استبدال", "غطاء بالوعة مفقود في ممر جانبي",
                "صنبور نقطة المياه يتسرب", "مقبض حنفية مكسور في نقطة التوزيع",
                "مصرف المطر مسدود بجوار الخزان", "باب مركز الإيواء يحتاج تثبيت",
                "صندوق توزيع المواد يحتاج إصلاح", "إنارة غرفة الفحص لا تعمل"] [index]
            rows.append({"id": len(rows) + 1, "camp_id": camp_id, "camp_code": camp_code,
                "area": AREAS[(index + camp_id) % len(AREAS)], "category": category,
                "problem_location": "عيادة الحي",
                "title": separate, "description": separate + " في موقع مستقل عن البلاغات الأخرى",
                "created_at": (base + timedelta(days=index*2, hours=1)).isoformat(),
                "ground_truth_cluster": f"independent-{camp_id}-{index}",
                "synthetic_reporter_id": f"syn-independent-{camp_id}-{index}",
                "hard_case": "same_category_area_independent"})
    # A single direct danger report per camp: it must be critical without a crowd.
    for camp_id, camp_code in CAMPS:
        group_id += 1
        rows.append({"id": len(rows) + 1, "camp_id": camp_id, "camp_code": camp_code,
            "area": "قرب المركز الصحي", "category": "Shelter", "title": "حريق في خيمة",
            "description": "حريق ودخان يصلان للخيام الآن", "created_at": base.isoformat(),
            "ground_truth_cluster": f"emergency-{camp_id}",
            "synthetic_reporter_id": f"syn-emergency-{camp_id}", "hard_case": "single_report_emergency"})
    return rows


def f1(tp, fp, fn):
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    return {"precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2*precision*recall/(precision+recall), 4) if precision + recall else 0}


def evaluate(rows):
    started_eval = time.perf_counter()
    # Hold out two complete issue categories; no threshold is tuned on these rows.
    holdout_categories = {"FoodShortage", "MedicalSupplies"}
    holdout = [r for r in rows if r["category"] in holdout_categories]
    train = [r for r in rows if r["category"] not in holdout_categories]
    def make_pairs(subset):
        pairs = []
        for i, left in enumerate(subset):
            left_time = datetime.fromisoformat(left["created_at"])
            for right in subset[i+1:]:
                right_time = datetime.fromisoformat(right["created_at"])
                context = (left["camp_id"] == right["camp_id"] and left["category"] == right["category"]
                    and left["area"] == right["area"] and abs((left_time-right_time).total_seconds()) <= 72*3600)
                same_location = left.get("problem_location") == right.get("problem_location")
                similarity = text_similarity(left["title"]+" "+left["description"],
                                             right["title"]+" "+right["description"]) if context else 0
                pairs.append((left["ground_truth_cluster"] == right["ground_truth_cluster"], context, same_location, similarity))
        return pairs

    def counts_for(pairs, threshold=None):
        counts = {"tp": 0, "fp": 0, "fn": 0}
        for same, context, same_location, similarity in pairs:
                prediction = context and (threshold is None or (same_location and similarity >= threshold))
                if prediction and same: counts["tp"] += 1
                elif prediction: counts["fp"] += 1
                elif same: counts["fn"] += 1
        return counts
    baseline, improved = ({"tp": 0, "fp": 0, "fn": 0}, {"tp": 0, "fp": 0, "fn": 0})
    training_pairs = make_pairs(train)
    holdout_pairs = make_pairs(holdout)
    tuning = []
    for threshold in (.01, .03, .05, .08, .10, .15, .20, .25, .30, .35, .40):
        counts = counts_for(training_pairs, threshold)
        metrics = f1(**counts)
        tuning.append((metrics["f1"], metrics["precision"], threshold))
    tuned_threshold = max(tuning, key=lambda row: (row[0], row[1], row[2]))[2]
    baseline, improved = counts_for(holdout_pairs), counts_for(holdout_pairs, tuned_threshold)
    comparisons = len(holdout_pairs)
    # One repeated synthetic identifier counts once, regardless of repeated text.
    example_group = [r for r in rows if r["ground_truth_cluster"] == "c1-0"]
    distinct = len({r["synthetic_reporter_id"] for r in example_group})
    return {"dataset_count": len(rows), "holdout_count": len(holdout), "pair_comparisons": comparisons,
        "baseline": {**f1(**baseline), **baseline}, "improved": {**f1(**improved), **improved},
        "tuned_text_similarity_threshold": tuned_threshold,
        "mean_pair_latency_ms": round((time.perf_counter() - started_eval)*1000/comparisons, 4) if comparisons else 0,
        "repeated_reporter_case": {"reports": len(example_group), "distinct_synthetic_reporters": distinct},
        "method": "Synthetic-only pairwise evaluation; holdout categories were not used for tuning."}


def main():
    directory = ROOT / "docs" / "phase9"
    directory.mkdir(parents=True, exist_ok=True)
    rows = build_dataset()
    results = evaluate(rows)
    (directory / "synthetic_dataset.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    (directory / "evaluation_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
