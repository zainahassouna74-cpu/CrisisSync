"""Scoring formula, model behaviour and danger detection."""
import pytest

from backend.services.classifier import assess, find_danger, find_policy, predict
from backend.services.risk import calculate, priority_level
from conftest import report, send


@pytest.mark.parametrize("level,danger,reporters,expected", [
    ("Low", False, 1, 3.0), ("Medium", False, 1, 6.0), ("Medium", False, 4, 6.0), ("Medium", False, 5, 6.2), ("Medium", False, 10, 6.4),
    ("Medium", False, 15, 6.6), ("High", False, 1, 8.5), ("High", False, 40, 10.0), ("High", False, 500, 10.0),
    ("Low", True, 1, 10.0), ("High", True, 100, 10.0), ("Low", False, 0, 3.0)])
def test_formula(level, danger, reporters, expected):
    assert calculate(level, danger, reporters)["priority_score"] == expected


@pytest.mark.parametrize("score,level", [(0, "Low"), (3.9, "Low"), (4.0, "Medium"), (6.9, "Medium"), (7.0, "High"), (10, "High")])
def test_level_boundaries(score, level):
    assert priority_level(score) == level


@pytest.mark.parametrize("text", ["حريق في الخيام", "ولعت النار بالخيمة", "في ناس محاصرين", "طفل عالق تحت الركام", "ريحة غاز قوية", "المريض فاقد الوعي",
                                  "انهار السقف", "الأكسجين خلص"])
def test_danger_is_found(text):
    assert find_danger(text)[0]


@pytest.mark.parametrize("text", ["لا يوجد حريق", "ما في حريق ولا إصابات", "مش محاصرين والوضع تمام", "بدون نزيف", "لم ينهار السقف", "ما حدا فاقد الوعي",
                                  "الوضع عادي ولا حريق عندنا"])
def test_negated_danger_is_ignored(text):
    assert find_danger(text) == ([], [])


@pytest.mark.parametrize("text", ["خايفين يصير حريق", "في ريحة شياط وخايفين يصير حريق", "تم إخماد الحريق بسرعة", "نخشى انهيار السقف"])
def test_uncertain_danger_goes_to_a_person(text):
    active, uncertain = find_danger(text)
    assert not active and uncertain
    assert assess(text, text + " ونطلب فحص المكان")["needs_review"]


@pytest.mark.parametrize("text", ["غرق خيام المخيم بمياه الأمطار", "تلف خيام المخيم من الرياح", "الخيمة تمزقت من الهوا", "طفح مجاري على البيوت", "المجاري طفحت مع الشتا", "الناس جوعانة",
                                  "انتشار الجرب بين أطفال المخيم", "أيتام بلا مأوى", "ولد لحاله وما حدا بيعرف أهله"])
def test_project_policy_is_always_high(text):
    result = assess(text, text + " ونطلب المساعدة")
    assert result["level"] == "High" and result["policies"]


@pytest.mark.parametrize("text", ["في ثقب صغير في الخيمة", "ما في جرب عنا", "بركة مياه بعيدة عن الخيام", "الأيتام معهم دفاتر"])
def test_policy_ignores_small_or_negated_problems(text):
    assert find_policy(text) == []


def test_long_text_is_fast():
    import time
    start = time.perf_counter()
    assess("طفح", ("مياه الصرف غرق خيام " * 100)[:2000])
    assert time.perf_counter() - start < 1


def test_same_category_different_risk():
    small = assess("طعم كلور خفيف", "المياه فيها طعم كلور خفيف ولونها صافي وما حدا اشتكى")
    large = assess("مياه ملوثة", "المياه ملوثة في كل المخيم وعشرات الأطفال أصيبوا بإسهال وقيء")
    assert small["level"] == "Low" and large["level"] == "High"


def test_model_gives_probabilities_and_reasons():
    probabilities, words = predict("risk", "طفح مجاري داخل الخيام والأطفال مرضى")
    assert set(probabilities) == {"Low", "Medium", "High"} and abs(sum(probabilities.values()) - 1) < 1e-9 and words


def test_one_danger_report_is_enough(world):
    created = send(world.client(), report(world.ids.a, category="FireHazard", title="حريق في الخيام",
                                          description="حريق مشتعل الآن في الخيام وينتشر بسبب الرياح")).json()
    assert created["immediate_danger"] and created["priority_score"] == 10
    send(world.client(), report(world.ids.a, 2))
    assert world.client("coord_a").get("/api/incidents").json()["items"][0]["immediate_danger"]        # sorted first


def test_human_correction_is_visible_and_keeps_the_prediction(world):
    send(world.client(), report(world.ids.a))
    coordinator = world.client("coord_a")
    bad = coordinator.post("/api/reports/1/correction", json={"level": "High", "immediate_danger": False})
    assert bad.status_code == 422                                                                       # reason required
    done = coordinator.post("/api/reports/1/correction", json={"level": "High", "immediate_danger": False, "reason": "زيارة ميدانية"})
    assert done.json()["priority_score"] == 8.5
    detail = coordinator.get("/api/incidents/1").json()
    assert detail["reports"][0]["predicted_level"] == "Medium" and detail["reports"][0]["corrected_level"] == "High"
    assert "تصحيح" in detail["risk_explanation"]
    assert [s["score"] for s in detail["score_history"]] == [6.0, 8.5]
    assert any(r["action"] == "risk_corrected" for r in world.client("root").get("/api/admin/audit").json()["items"])


def test_highest_valid_report_decides(world):
    send(world.client(), report(world.ids.a))
    send(world.client(), report(world.ids.a, 2, title="طفح صرف صحي", description="انسد خط الصرف الفرعي وطفح الصرف الصحي داخل خيام ينام فيها عشرات الأطفال وانتشرت الأمراض والمياه العادمة تتجمع"))
    coordinator = world.client("coord_a")
    detail = coordinator.get("/api/incidents/1").json()
    assert detail["report_count"] == 2 and detail["priority_score"] == 8.5
    high = next(r["id"] for r in detail["reports"] if r["predicted_level"] == "High")
    assert coordinator.post(f"/api/reports/{high}/reject", json={"reason": "مبالغة"}).status_code == 200
    assert coordinator.get("/api/incidents/1").json()["priority_score"] == 6.0
