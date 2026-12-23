from itertools import product
from types import SimpleNamespace

from backend.main import explanation, priority


def test_all_score_combinations_and_ties():
    weights = [30, 25, 20, 15, 10]
    keys = ["severity", "urgency", "impact", "vulnerability", "escalation_risk"]
    seen = set()
    for values in product(range(1, 6), repeat=5):
        item = SimpleNamespace(**dict(zip(keys, values)), immediate_danger=False,
                               status="Assigned", approved_priority=None)
        score, label = priority(item)
        expected = [w * v for w, v in zip(weights, values)]
        assert score == sum(expected) / 100
        seen.add(score)
        assert label == ["Low", "Medium", "High", "Critical"][sum(score >= x for x in (2.5, 3.5, 4.5))]
        item.priority_score, item.suggested_priority = score, label
        detail = explanation(item)
        assert detail["operational"] == detail["band"] == label
        assert detail["leaders"] == [k for k, n in zip(keys, expected) if n == max(expected)]
        assert detail["factors"] == [dict(key=k, weight=w, value=v, points=n/100)
                                     for k,w,v,n in zip(keys, weights, values, expected)]
        assert "الدرجة الكلية" in detail["summary_ar"]
        assert "العامل الأكثر تأثيرًا" in detail["summary_ar"]
        item.immediate_danger = True
        assert priority(item) == (score, "Critical")
        assert "الخطر الفوري نشط" in explanation(item)["summary_ar"]
    assert {1, 2.45, 2.5, 3.45, 3.5, 4.45, 4.5, 5} <= seen


def test_no_operational_alert_after_work_ends():
    item = SimpleNamespace(severity=1, urgency=1, impact=1, vulnerability=1, escalation_risk=1,
                           immediate_danger=True, approved_priority="Low", suggested_priority="Critical",
                           priority_score=1)
    for status in ("Closed", "Rejected", "Resolved"):
        item.status = status
        assert explanation(item)["operational"] is None
        assert not explanation(item)["urgent"]
