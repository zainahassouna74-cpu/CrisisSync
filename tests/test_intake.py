"""Citizen reports: validation, retries, privacy and the safety limits around the form."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import text

from backend.database import engine
from backend.middleware import limiter
from conftest import open_incident, report, send


@pytest.mark.parametrize("field", ["full_name", "citizen_id", "phone", "camp_id", "neighborhood", "location", "landmark", "title", "description"])
def test_required_fields(world, field):
    data = report(world.ids.a)
    del data[field]
    assert send(world.client(), data).status_code == 422


@pytest.mark.parametrize("changes", [
    {"citizen_id": "912345678"}, {"phone": "0599123456"}, {"title": "  "}, {"description": "قصير"}, {"camp_id": 999},
    {"category": "Unknown"}, {"occurred_at": "2030-01-01T00:00:00Z"}, {"occurred_at": "2020-01-01T00:00:00Z"}])
def test_invalid_values(world, changes):
    assert send(world.client(), report(world.ids.a, **changes)).status_code == 422


@pytest.mark.parametrize("field", ["severity", "urgency", "priority", "priority_score", "risk_level", "immediate_danger", "status"])
def test_citizen_cannot_send_priority(world, field):
    assert send(world.client(), report(world.ids.a, **{field: 10})).status_code == 422


def test_old_endpoint_is_gone(world):
    assert world.client().post("/api/incidents", json=report(world.ids.a)).status_code in (404, 405)


def test_optional_fields_and_suggestion(world):
    data = report(world.ids.a, citizen_id=" demo-id-٠٠٠٠٠١ ")
    del data["category"]
    created = send(world.client(), data).json()
    assert created["category"] == "Sewage" and created["category_was_suggested"]
    assert world.client().post("/api/public/suggest-category", json={"title": "حريق في الخيام", "description": "النار تنتشر"}).json()["category"] == "FireHazard"
    earlier = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    assert send(world.client(), report(world.ids.a, 2, occurred_at=earlier)).status_code == 201


def test_retry_returns_the_same_report(world):
    key = "retry-key-0000000001"
    first, second = (send(world.client(), report(world.ids.a), key).json() for _ in range(2))
    assert first["tracking_ref"] == second["tracking_ref"]
    # Same key, same text, another citizen: must not be treated as the same submission.
    assert send(world.client(), report(world.ids.a, 2), key).status_code == 409
    assert world.client("coord_a").get("/api/incidents/1").json()["report_count"] == 1
    assert send(world.client(), report(world.ids.a), "short").status_code == 422


def test_identity_is_encrypted_and_never_public(world):
    created = send(world.client(), report(world.ids.a, 77, full_name="اسم سري للاختبار", title="انسداد صرف 0500000077 قرب المدرسة")).json()
    with engine.connect() as connection:
        row = dict(connection.execute(text("SELECT * FROM reports")).one()._mapping)
    stored = json.dumps(row, default=str, ensure_ascii=False)
    pages = [stored, world.client().get(f"/api/track/{created['tracking_ref']}").text, world.client("root").get("/api/admin/dashboard").text,
             world.client().get("/api/public/options").text, json.dumps(created), world.client("ngo1").get("/api/incidents").text,
             world.client("ngo1").get("/api/incidents/1").text, world.client("coord_a").get("/api/incidents/1").text]
    for page in pages:
        for secret in ("اسم سري للاختبار", "DEMO-ID-000077", "0500000077"):
            assert secret not in page
    public = world.client("root").get("/api/admin/dashboard").text
    assert created["tracking_ref"] not in public and "انسداد صرف" not in public
    assert created["tracking_ref"] not in world.client("coord_a").get("/api/incidents/1").text
    assert len(created["tracking_ref"]) >= 32
    assert world.client().get("/api/track/unknown-reference").status_code == 404


def test_html_is_stored_as_plain_text(world):
    send(world.client(), report(world.ids.a, title="<script>alert(1)</script>"))
    answer = world.client("coord_a").get("/api/incidents")
    assert answer.headers["content-type"] == "application/json"
    assert "script-src 'self'" in answer.headers["content-security-policy"]


def test_sql_injection_is_only_text(world):
    send(world.client(), report(world.ids.a, landmark="x'; DROP TABLE reports; --"))
    assert world.client("coord_a").get("/api/incidents", params={"category": "' OR 1=1 --"}).json()["total"] == 0
    assert world.client("coord_a").get("/api/incidents").json()["total"] == 1


def test_limits(world):
    assert world.client().post("/api/reports", content=b"x" * 20_000).status_code == 413
    big = (b"x" * 1000 for _ in range(30))                                              # size not announced
    assert httpx.post(world.url + "/api/reports", content=big).status_code == 413
    good = iter([json.dumps(report(world.ids.a)).encode()])
    assert httpx.post(world.url + "/api/reports", content=good, headers={"Content-Type": "application/json"}).status_code == 201
    limiter.hits.clear()
    answers = [world.client().post("/api/auth/login", json={"username": f"user{i}", "password": "x"}).status_code for i in range(11)]
    assert answers[-1] == 429 and answers[0] == 401


def test_deletion_is_audited_and_recalculates(world):
    incident, _ = open_incident(world)
    for citizen in range(2, 6):
        send(world.client(), report(world.ids.a, citizen))
    coordinator = world.client("coord_a")
    assert coordinator.get(f"/api/incidents/{incident}").json()["priority_score"] == 6.2
    assert coordinator.delete("/api/reports/5").status_code == 422                     # reason required
    assert coordinator.delete("/api/reports/5", params={"reason": "طلب صاحب البلاغ"}).status_code == 204
    after = coordinator.get(f"/api/incidents/{incident}").json()
    assert (after["report_count"], after["priority_score"]) == (4, 6.0)
    assert any(r["action"] == "report_deleted" for r in world.client("root").get("/api/admin/audit").json()["items"])
