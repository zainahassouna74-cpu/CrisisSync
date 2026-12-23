from types import SimpleNamespace
from datetime import datetime, timedelta

from backend.duplicates import normalize_arabic, similarity, POSSIBLE_THRESHOLD


def test_arabic_normalization():
    assert normalize_arabic("ممرٌّ  الشمالى!!!") == normalize_arabic("ممر الشمالي")


def test_exact_arabic_duplicates_and_different_incidents():
    now = datetime(2026, 12, 1, 12, 0)
    original = SimpleNamespace(
        title="تسرب مياه عند المدخل الشرقي",
        description="تجمع مياه الأمطار في الممر قرب الخيام الشمالية",
        category="Flooding",
        status="Submitted",
        created_at=now,
    )
    duplicate = SimpleNamespace(
        title="تسرّب مياه عند المدخل الشرقي",
        description="تجمّع مياه الأمطار في الممر قرب الخيام الشمالية",
        category="Flooding",
        status="Submitted",
        created_at=now + timedelta(hours=2),
    )
    different = SimpleNamespace(
        title="انقطاع إنارة الممر الليلي",
        description="لا تعمل الأضواء الشمسية في الساحة الوسطى",
        category="Shelter",
        status="Closed",
        created_at=now - timedelta(days=90),
    )
    duplicate_score, _ = similarity(original, duplicate)
    different_score, _ = similarity(original, different)
    assert duplicate_score >= POSSIBLE_THRESHOLD
    assert different_score < POSSIBLE_THRESHOLD


def test_category_alone_is_not_enough():
    now = datetime(2026, 12, 1)
    left = SimpleNamespace(
        title="انقطاع إنارة",
        description="كشاف الممر لا يعمل",
        category="Flooding",
        status="Submitted",
        created_at=now,
    )
    right = SimpleNamespace(
        title="حاوية نفايات ممتلئة",
        description="تحتاج الحاوية للنقل",
        category="Flooding",
        status="Closed",
        created_at=now - timedelta(days=60),
    )
    score, parts = similarity(left, right)
    assert parts["category"]
    assert score < POSSIBLE_THRESHOLD
