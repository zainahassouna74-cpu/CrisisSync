"""When reports join an incident, and when they must stay apart."""
from datetime import datetime, timedelta, timezone

import pytest

from conftest import report, send


def count(world):
    return world.client("coord_a").get("/api/incidents").json()["total"]


@pytest.mark.parametrize("changes", [
    {"landmark": "مخبز السنابل"}, {"neighborhood": "المربع الجنوبي"},
    {"category": "Waste", "title": "تراكم نفايات", "description": "لم تجمع النفايات منذ أسبوع وانتشر الذباب"},
    {"title": "سرقة غطاء", "description": "سُرق غطاء معدني ونريد شراء بديل جديد له"},      # same place and category, other problem
    {"occurred_at": (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()}])
def test_separate_incidents(world, changes):
    send(world.client(), report(world.ids.a))
    assert send(world.client(), report(world.ids.a, 2, **changes)).json()["joined_existing_incident"] is False
    assert count(world) == 2


def test_other_camp_is_never_merged(world):
    send(world.client(), report(world.ids.a))
    assert send(world.client(), report(world.ids.b, 2)).json()["joined_existing_incident"] is False


@pytest.mark.parametrize("landmark", ["مدرسة النور", "جنب مدرسة النور", "بوابة مدرسه النور"])
def test_same_problem_other_words(world, landmark):
    send(world.client(), report(world.ids.a))
    answer = send(world.client(), report(world.ids.a, 2, landmark=landmark, title="المجاري مسكرة",
                                         description="خط الصرف الفرعي مسكر والمياه العادمة بلشت تتجمع عند الحمامات المشتركة"))
    assert answer.json()["joined_existing_incident"] is True


def test_coordinator_splits_and_merges(world):
    for citizen in (1, 2, 3):
        send(world.client(), report(world.ids.a, citizen))
    coordinator = world.client("coord_a")
    new = coordinator.post("/api/reports/3/move", json={"incident_id": None, "reason": "مكان مختلف"}).json()["incident_id"]
    assert coordinator.get("/api/incidents/1").json()["report_count"] == 2
    assert coordinator.get(f"/api/incidents/{new}").json()["report_count"] == 1
    assert coordinator.post(f"/api/reports/3/move", json={"incident_id": 1, "reason": "المكان نفسه"}).status_code == 200
    assert count(world) == 1 and coordinator.get("/api/incidents/1").json()["report_count"] == 3
    send(world.client(), report(world.ids.b, 9))
    other = world.client("coord_b").get("/api/incidents").json()["items"][0]["id"]
    assert coordinator.post("/api/reports/1/move", json={"incident_id": other, "reason": "خطأ"}).status_code == 404


def test_edit_category_and_place(world):
    send(world.client(), report(world.ids.a))
    coordinator = world.client("coord_a")
    edited = coordinator.put("/api/incidents/1", json={"category": "Hygiene", "landmark": "الحمامات", "reason": "تصحيح"}).json()
    assert (edited["category"], edited["landmark"]) == ("Hygiene", "الحمامات")
    assert coordinator.put("/api/incidents/1", json={"priority_score": 1, "reason": "تصحيح"}).status_code == 422
