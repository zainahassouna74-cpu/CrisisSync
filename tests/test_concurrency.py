"""Simultaneous requests on real PostgreSQL. These rules cannot be proven with SQLite."""
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.database import SessionLocal, engine
from backend.models import Claim
from conftest import open_incident, report, send


def together(actions):
    with ThreadPoolExecutor(len(actions)) as pool:
        return [f.result() for f in [pool.submit(action) for action in actions]]


@pytest.mark.parametrize("attempt", range(5))
def test_simultaneous_claims_have_one_winner(world, attempt):
    incident, _ = open_incident(world)
    clients = [world.client(name) for name in ("ngo1", "ngo2", "city")]
    answers = together([lambda c=c: c.post(f"/api/incidents/{incident}/claim").status_code for c in clients * 3])
    assert sorted(answers) == [200] + [409] * 8
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM claims WHERE status = 'Active'")).scalar() == 1


def test_database_itself_refuses_a_second_owner(world):
    incident, _ = open_incident(world)
    with SessionLocal() as db:
        db.add_all([Claim(incident_id=incident, institution_id=world.ids.ngo1), Claim(incident_id=incident, institution_id=world.ids.city)])
        with pytest.raises(IntegrityError, match="uq_one_owner_per_incident"):
            db.commit()


@pytest.mark.parametrize("attempt", range(3))
def test_simultaneous_reports_make_one_incident(world, attempt):
    answers = together([lambda n=n: httpx.post(world.url + "/api/reports", json=report(world.ids.a, n), timeout=30).status_code for n in range(1, 16)])
    assert answers == [201] * 15
    board = world.client("coord_a").get("/api/incidents").json()
    assert board["total"] == 1
    assert (board["items"][0]["report_count"], board["items"][0]["distinct_reporters"], board["items"][0]["priority_score"]) == (15, 15, 6.6)


def test_simultaneous_retries_make_one_report(world):
    answers = together([lambda: httpx.post(world.url + "/api/reports", json=report(world.ids.a), timeout=30,
                                           headers={"Idempotency-Key": "same-key-0000000001"}).json()["tracking_ref"] for _ in range(8)])
    assert len(set(answers)) == 1
    assert world.client("coord_a").get("/api/incidents/1").json()["report_count"] == 1


def test_reports_while_claiming_and_resolving(world):
    incident, _ = open_incident(world)
    owner = world.client("ngo1")
    reports = [lambda n=n: send(httpx.Client(base_url=world.url, timeout=30), report(world.ids.a, n)).status_code for n in range(2, 12)]
    work = lambda: (owner.post(f"/api/incidents/{incident}/claim").status_code, owner.post(f"/api/incidents/{incident}/resolve", json={}).status_code)
    answers = together(reports + [work])
    assert answers == [201] * 10 + [(200, 200)]
    with engine.connect() as connection:     # counters always equal the real rows
        wrong = connection.execute(text("SELECT count(*) FROM incidents i WHERE report_count <> (SELECT count(*) FROM reports r WHERE r.incident_id = i.id)")).scalar()
    assert wrong == 0
