from datetime import datetime, timedelta

from backend.nlp import (assess_report, cluster_compatibility, distinct_reporter_key,
                         dynamic_risk, normalize_arabic, text_similarity)


def test_arabic_normalization_handles_diacritics_tatweel_and_alef_and_keeps_negation():
    assert normalize_arabic("مـيّ ملوّثة") == normalize_arabic("مي ملوثة")
    assert "لا" in normalize_arabic("لا يوجد حريق")


def test_rule_analysis_detects_category_and_single_direct_danger():
    analysis = assess_report("حريق قرب الخيام", "الدخان يصل للخيام الآن")
    assert analysis["category"] == "Shelter"
    assert analysis["immediate_danger"] is True
    assert assess_report("لا يوجد حريق", "لا يوجد خطر مباشر") ["immediate_danger"] is False


def test_text_similarity_catches_arabic_variants_but_not_unrelated_text():
    assert text_similarity("طفح مياه الصرف قرب المدخل", "طفح المجاري عند المدخل") > .32
    assert text_similarity("نقص دواء للأطفال", "حاوية نفايات ممتلئة") < .2


def test_cluster_requires_same_camp_category_area_and_time():
    when = datetime(2026, 12, 1, 12)
    same = cluster_compatibility(camp_id=1, other_camp_id=1, category="Waste", other_category="Waste",
        area="المنطقة الشمالية", other_area="المنطقة الشماليه", text="تراكم نفايات عند المدخل",
        other_text="القمامة متراكمة بجانب المدخل", occurred_at=when,
        other_occurred_at=when + timedelta(hours=3))
    other_area = cluster_compatibility(camp_id=1, other_camp_id=1, category="Waste", other_category="Waste",
        area="المنطقة الشمالية", other_area="المنطقة الجنوبية", text="تراكم نفايات عند المدخل",
        other_text="القمامة متراكمة بجانب المدخل", occurred_at=when,
        other_occurred_at=when + timedelta(hours=3))
    assert same["eligible"] is True
    assert other_area["eligible"] is False


def test_garbage_variants_at_same_water_point_cluster_but_distinct_landmark_does_not():
    when = datetime(2026, 12, 1, 12)
    reports = [
        ("تراكمت النفايات بجانب نقطة توزيع المياه في المنطقة الشمالية من مخيم جباليا",
         "نقطة توزيع المياه"),
        ("يوجد زبالة كثيرة قرب نقطة المياه في المنطقة الشمالية", "نقطة المياه"),
        ("انتشار الروائح الكريهة والحشرات بسبب القمامة قرب نقطة المياه", "نقطة المياه"),
    ]
    matches = [cluster_compatibility(
        camp_id=1, other_camp_id=1, category="Waste", other_category="Waste",
        area="المنطقة الشمالية", other_area="المنطقة الشمالية", text=left[0], other_text=right[0],
        occurred_at=when, other_occurred_at=when + timedelta(hours=2),
        problem_location=left[1], other_problem_location=right[1],
    ) for left, right in ((reports[0], reports[1]), (reports[0], reports[2]), (reports[1], reports[2]))]
    assert all(row["eligible"] for row in matches)

    unrelated = cluster_compatibility(
        camp_id=1, other_camp_id=1, category="Waste", other_category="Waste",
        area="المنطقة الشمالية", other_area="المنطقة الشمالية",
        text="نفايات عند نقطة المياه", other_text="نفايات عند مركز توزيع الغذاء",
        occurred_at=when, other_occurred_at=when + timedelta(hours=2),
        problem_location="نقطة المياه", other_problem_location="مركز توزيع الغذاء",
    )
    assert unrelated["eligible"] is False


def test_distinct_reporter_key_is_keyed_and_does_not_return_contact():
    first = distinct_reporter_key("+970 599-000-000", secret="synthetic-unit-secret")
    repeated = distinct_reporter_key("+970599000000", secret="synthetic-unit-secret")
    localized = distinct_reporter_key("+٩٧٠ (٥٩٩) ٠٠٠-٠٠٠", secret="synthetic-unit-secret")
    other_secret = distinct_reporter_key("+970599000000", secret="different-key")
    assert first == repeated == localized and first != other_secret
    assert "599" not in first
    demo = distinct_reporter_key("DEMO-CITIZEN-001", secret="synthetic-unit-secret", kind="demo_id")
    demo_repeat = distinct_reporter_key("demo citizen 001", secret="synthetic-unit-secret", kind="demo_id")
    other_demo = distinct_reporter_key("DEMO-CAMP-001", secret="synthetic-unit-secret", kind="demo_id")
    assert demo == demo_repeat and demo != other_demo
    assert "001" not in demo


def test_dynamic_risk_has_documented_weights_and_immediate_danger_override():
    score = dynamic_risk(severity=2, urgency=2, distinct_reporters=1, impact=1,
                         continuity=1, immediate_danger=True)
    assert score["level"] == "Critical"
    assert score["score"] < 75  # override changes operational class, not arithmetic
    assert sum(row["weight"] for row in score["factors"]) == 100
    assert abs(sum(row["contribution"] for row in score["factors"]) - score["score"]) <= .5
