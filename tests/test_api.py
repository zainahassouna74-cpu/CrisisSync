import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.database import Base, get_db
from backend.main import app
from backend.models import (Camp, User, HumanitarianOrganization, OrganizationUser,
                            OrganizationCampAuthorization, OrganizationSpecialty, Incident)
from backend.security import hash_secret

@pytest.fixture
def client(monkeypatch):
    from backend import guard
    monkeypatch.setattr(guard, "limiter", guard.RateLimiter())
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(Camp(id=1, name="Test", location="Synthetic", access_code_hash=hash_secret("code")))
        db.add(Camp(id=2, name="Other", location="Synthetic", access_code_hash=hash_secret("other")))
        db.flush()
        for name, role, camp in [("coord","coordinator",1),("team","team",1),("other","coordinator",2)]:
            db.add(User(username=name, role=role, camp_id=camp, password_hash=hash_secret("pass")))
        db.flush()
        org1 = HumanitarianOrganization(name="Synthetic Water Org", code="ORG-WATER")
        org2 = HumanitarianOrganization(name="Synthetic Shelter Org", code="ORG-SHELTER")
        db.add_all([org1, org2])
        db.flush()
        db.add_all([
            User(username="org1", role="humanitarian_org", camp_id=None, password_hash=hash_secret("pass")),
            User(username="org2", role="humanitarian_org", camp_id=None, password_hash=hash_secret("pass")),
        ])
        db.flush()
        org1_user = db.query(User).filter_by(username="org1").one()
        org2_user = db.query(User).filter_by(username="org2").one()
        db.add_all([
            OrganizationUser(user_id=org1_user.id, organization_id=org1.id, membership_role="org_admin"),
            OrganizationUser(user_id=org2_user.id, organization_id=org2.id, membership_role="org_admin"),
            OrganizationCampAuthorization(organization_id=org1.id, camp_id=1),
            OrganizationCampAuthorization(organization_id=org2.id, camp_id=1),
            OrganizationSpecialty(organization_id=org1.id, category="Flooding"),
            OrganizationSpecialty(organization_id=org2.id, category="Shelter"),
        ])
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()

def auth(client, name):
    r = client.post("/api/login", json={"username":name,"password":"pass"})
    assert r.status_code == 200
    return {"Authorization":"Bearer " + r.json()["access_token"]}

def report(client):
    return client.post("/api/incidents", json={"camp_id":1,"access_code":"code","title":"Water pooling",
        "description":"Water near walkway","category":"Flooding","severity":5,"urgency":4})

def test_lifecycle(client):
    r = report(client)
    assert r.status_code == 201
    item = r.json()
    assert item["status"] == "Submitted"
    assert item["suggested_priority"] in ["High","Critical"]
    id = item["id"]
    coord, team, other = [auth(client, name) for name in ["coord","team","other"]]
    assert client.get("/api/incidents").status_code == 401
    assert client.get(f"/api/incidents/{id}", headers=other).status_code == 404
    assert client.put(f"/api/incidents/{id}",headers=team,json={"status":"Closed"}).status_code == 403
    assert client.put(f"/api/incidents/{id}",headers=coord,json={"status":"Closed"}).status_code == 409
    assert client.put(f"/api/incidents/{id}",headers=coord,json={"status":"Verified","approved_priority":"High"}).status_code == 200
    assert client.get("/api/dashboard",headers=team).json() == []
    team_id = client.get("/api/teams",headers=coord).json()[0]["id"]
    assert client.put(f"/api/incidents/{id}",headers=coord,json={"status":"Assigned","assigned_to":team_id}).status_code == 200
    assert client.put(f"/api/incidents/{id}", headers=team, json={"approved_priority":"Critical","notes":"test"}).status_code == 403
    for status in ["In Progress","Resolved"]:
        assert client.put(f"/api/incidents/{id}",headers=team,json={"status":status}).status_code == 200
    assert client.put(f"/api/incidents/{id}",headers=coord,json={"status":"Closed"}).status_code == 200
    assert client.get("/api/track/"+item["tracking_id"]).json()["status"] == "Closed"
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/dashboard?camp_id=1", headers=other).json() == []
    for headers in [team, coord]:
        rows = client.get("/api/dashboard", headers=headers).json()
        assert len(rows) == 1 and rows[0]["id"] == id
        assert rows[0]["created_at"] <= rows[0]["started_at"] <= rows[0]["resolved_at"]
        assert "tracking_id" not in rows[0]
    events = client.get("/api/track/"+item["tracking_id"]).json()["timeline"]
    assert [e["status"] for e in events] == ["Submitted","Verified","Assigned","In Progress","Resolved","Closed"]
    assert all(set(e) == {"status","changed_at"} for e in events)
    assert client.delete(f"/api/incidents/{id}",headers=team).status_code == 403
    assert client.delete(f"/api/incidents/{id}",headers=coord).status_code == 204

def test_validation(client):
    assert client.post("/api/login",json={"username":"coord","password":"wrong"}).status_code == 401
    assert client.post("/api/incidents",json={"camp_id":1,"access_code":"bad","title":"Test","description":"Test","category":"Other"}).status_code == 403
    assert client.post("/api/incidents",json={"camp_id":1,"access_code":"code","title":"Test","description":"Test","category":"Other","severity":9}).status_code == 422
    assert client.get("/api/track/invalid").status_code == 404


def test_tracking_secret_is_returned_only_on_submission_not_staff_or_track_reads(client):
    submitted = report(client)
    assert submitted.status_code == 201
    tracking_id = submitted.json()["tracking_id"]
    headers = auth(client, "coord")
    listed = client.get("/api/incidents", headers=headers)
    detail = client.get(f"/api/incidents/{submitted.json()['id']}", headers=headers)
    tracked = client.get(f"/api/track/{tracking_id}")
    assert listed.status_code == detail.status_code == tracked.status_code == 200
    assert all("tracking_id" not in row for row in listed.json())
    assert "tracking_id" not in detail.json()
    assert "tracking_id" not in tracked.json()
    assert tracking_id not in tracked.text


def test_delete_test_report_cleans_local_foreign_keys_and_is_not_a_production_action(client, monkeypatch):
    created = report(client)
    headers = auth(client, "coord")
    assert client.get(f"/api/incidents/{created.json()['id']}", headers=headers).status_code == 200
    assert client.delete(f"/api/incidents/{created.json()['id']}", headers=headers).status_code == 204
    assert client.get(f"/api/incidents/{created.json()['id']}", headers=headers).status_code == 404
    monkeypatch.setenv("APP_ENV", "production")
    another = report(client)
    assert client.delete(f"/api/incidents/{another.json()['id']}", headers=headers).status_code == 403

def test_whitespace_closed_immutability_and_empty_update(client):
    assert client.post("/api/incidents", json={"camp_id":1,"access_code":"code","title":"   ","description":"Valid desc","category":"Other"}).status_code == 422
    assert client.post("/api/incidents", json={"camp_id":1,"access_code":"code","title":"Valid title","description":"   ","category":"Other"}).status_code == 422
    created = report(client).json()
    inc_id = created["id"]
    coord = auth(client, "coord")
    assert client.put(f"/api/incidents/{inc_id}", headers=coord, json={}).status_code == 422
    assert client.put(f"/api/incidents/{inc_id}", headers=coord, json={"notes":"only notes"}).status_code == 422
    assert client.put(f"/api/incidents/{inc_id}", headers=coord, json={"status":"Rejected"}).status_code == 200
    assert client.put(f"/api/incidents/{inc_id}", headers=coord, json={"title":"Edited after reject"}).status_code == 409

def test_priority_ordering_immediate_danger(client):
    r_high = client.post("/api/incidents", json={"camp_id":1,"access_code":"code","title":"High non-urgent","description":"Score 4.0","category":"Other","severity":4,"urgency":4,"impact":4,"vulnerability":4,"escalation_risk":4,"immediate_danger":False})
    r_crit = client.post("/api/incidents", json={"camp_id":1,"access_code":"code","title":"Immediate danger low score","description":"Score 1.0 but immediate","category":"Flooding","severity":1,"urgency":1,"impact":1,"vulnerability":1,"escalation_risk":1,"immediate_danger":True})
    assert r_high.status_code == 201 and r_crit.status_code == 201
    coord = auth(client, "coord")
    path = f"/api/incidents/{r_crit.json()['id']}"
    for reason in [None, "  "]:
        assert client.put(path,headers=coord,json={"status":"Verified","approved_priority":"Low","notes":reason}).status_code == 422
    # Even if coordinator lowers approved_priority to Low, immediate_danger stays at the top
    assert client.put(f"/api/incidents/{r_crit.json()['id']}", headers=coord, json={"status":"Verified","approved_priority":"Low","notes":"field assessment"}).status_code == 200
    items = client.get("/api/incidents", headers=coord).json()
    assert items[0]["id"] == r_crit.json()["id"]
    assert items[0]["suggested_priority"] == "Critical"
    assert items[0]["approved_priority"] == "Low"
    row = client.get("/api/dashboard", headers=coord).json()[0]
    assert row["explanation"]["operational"] == "Critical"
    assert row["explanation"]["band"] == "Low"
    assert "field assessment" not in str(row)
    assert "field assessment" not in client.get("/api/track/"+r_crit.json()["tracking_id"]).text
    from backend.models import IncidentHistory
    from contextlib import contextmanager
    with contextmanager(app.dependency_overrides[get_db])() as db:
        entry = db.query(IncidentHistory).filter_by(incident_id=row["id"],new_status="Verified").one()
        assert entry.notes == "Priority: Critical -> Low | field assessment"
    assert client.put(path, headers=coord, json={"approved_priority":"High"}).status_code == 422
    assert client.put(path, headers=coord, json={"approved_priority":"High","notes":"field reassessment"}).status_code == 200
    with contextmanager(app.dependency_overrides[get_db])() as db:
        entries = db.query(IncidentHistory).filter_by(incident_id=row["id"],new_status="Verified").order_by(IncidentHistory.id).all()
        assert entries[-1].notes == "Priority: Low -> High | field reassessment"

def test_coordinator_can_edit_priority_in_allowed_active_states(client):
    created = report(client)
    assert created.status_code == 201
    inc_id = created.json()["id"]
    coord = auth(client, "coord")
    path = f"/api/incidents/{inc_id}"
    assert client.put(path, headers=coord, json={"status":"Verified","approved_priority":"Medium","notes":"initial verification assessment"}).status_code == 200
    assert client.put(path, headers=coord, json={"approved_priority":"Low"}).status_code == 422
    assert client.put(path, headers=coord, json={"approved_priority":"Low","notes":"verified field reassessment"}).status_code == 200

    team_id = client.get("/api/teams", headers=coord).json()[0]["id"]
    assert client.put(path, headers=coord, json={"status":"Assigned","assigned_to":team_id}).status_code == 200
    assert client.put(path, headers=coord, json={"approved_priority":"High","notes":"assigned workload reassessment"}).status_code == 200

    team = auth(client, "team")
    assert client.put(path, headers=team, json={"approved_priority":"Critical","notes":"team attempt"}).status_code == 403
    row = client.get("/api/dashboard", headers=coord).json()[0]
    assert "verified field reassessment" not in str(row)
    assert "assigned workload reassessment" not in str(row)
    tracking = created.json()["tracking_id"]
    assert "assigned workload reassessment" not in client.get("/api/track/"+tracking).text
    from backend.models import IncidentHistory
    from contextlib import contextmanager
    with contextmanager(app.dependency_overrides[get_db])() as db:
        notes = [entry.notes for entry in db.query(IncidentHistory).filter_by(incident_id=inc_id).order_by(IncidentHistory.id).all() if entry.notes]
    assert "Priority: Medium -> Low | verified field reassessment" in notes
    assert "Priority: Low -> High | assigned workload reassessment" in notes

def test_humanitarian_org_claim_permissions_and_conflict(client):
    created = report(client)
    inc_id = created.json()["id"]
    coord = auth(client, "coord")
    assert client.put(f"/api/incidents/{inc_id}", headers=coord,
                      json={"status":"Verified","approved_priority":"High"}).status_code == 200
    org1 = auth(client, "org1")
    org2 = auth(client, "org2")
    first = client.post(f"/api/org/incidents/{inc_id}/claim", headers=org1)
    assert first.status_code == 200, first.text
    second = client.post(f"/api/org/incidents/{inc_id}/claim", headers=org1)
    assert second.status_code == 409
    assert client.post(f"/api/org/incidents/{inc_id}/claim", headers=org2).status_code == 409
    dashboard = client.get("/api/org/dashboard", headers=org1)
    assert dashboard.status_code == 200
    assert dashboard.json()["metrics"]["claimed"] >= 1
    claim_id = first.json()["claim_id"]
    assert client.post(f"/api/org/claims/{claim_id}/start", headers=org1).status_code == 200
    assert client.post(f"/api/org/claims/{claim_id}/resolve", headers=org1).status_code == 200

def test_humanitarian_org_full_lifecycle_and_availability(client):
    created = report(client)
    inc_id = created.json()["id"]
    tracking = created.json()["tracking_id"]
    coord = auth(client, "coord")
    assert client.put(f"/api/incidents/{inc_id}", headers=coord,
                      json={"status":"Verified","approved_priority":"High","notes":"Synthetic verification"}).status_code == 200

    from backend.database import get_db
    from backend.models import HumanitarianOrganization, OrganizationSpecialty
    override = app.dependency_overrides[get_db]
    with next(override()) as db:
        org2 = db.query(HumanitarianOrganization).filter_by(code="ORG-SHELTER").one()
        db.add(OrganizationSpecialty(organization_id=org2.id, category="Flooding"))
        db.commit()

    org1 = auth(client, "org1")
    org2 = auth(client, "org2")
    assert client.get(f"/api/org/incidents/{inc_id}", headers=org1).status_code == 200
    assert client.get(f"/api/org/incidents/{inc_id}", headers=org2).status_code == 200
    claimed = client.post(f"/api/org/incidents/{inc_id}/claim", headers=org1)
    assert claimed.status_code == 200
    claim_id = claimed.json()["claim_id"]

    org1_available = client.get("/api/org/dashboard", headers=org1).json()["available"]
    org2_available = client.get("/api/org/dashboard", headers=org2).json()["available"]
    assert inc_id not in [row["incident_id"] for row in org1_available]
    assert inc_id not in [row["incident_id"] for row in org2_available]
    assert client.post(f"/api/org/incidents/{inc_id}/claim", headers=org2).status_code == 409

    assert client.post(f"/api/org/claims/{claim_id}/start", headers=org1).status_code == 200
    assert client.post(f"/api/org/claims/{claim_id}/resolve", headers=org1).status_code == 200
    assert client.put(f"/api/incidents/{inc_id}", headers=coord,
                      json={"status":"Closed","notes":"Coordinator closure"}).status_code == 200
    public = client.get("/api/track/"+tracking)
    assert public.status_code == 200
    statuses = [event["status"] for event in public.json()["timeline"]]
    assert "In Progress" in statuses and "Resolved" in statuses and "Closed" in statuses
    assert "Organization task" not in public.text

def test_humanitarian_org_concurrent_claim_conflict(client, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from backend.database import get_db
    from backend.models import (Incident, HumanitarianOrganization, OrganizationUser,
                                OrganizationCampAuthorization, OrganizationSpecialty)
    original_override = app.dependency_overrides[get_db]
    file_db = tmp_path / "concurrent_claim.db"
    engine = create_engine("sqlite:///"+file_db.as_posix(), connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        camp = Camp(id=1, name="Concurrent Camp", location="Synthetic", access_code_hash=hash_secret("code"))
        db.add(camp)
        db.flush()
        org1 = HumanitarianOrganization(name="Org One", code="CONCURRENT-ONE")
        org2 = HumanitarianOrganization(name="Org Two", code="CONCURRENT-TWO")
        db.add_all([org1, org2])
        db.flush()
        users = [
            User(username="concurrent_org1", role="humanitarian_org", camp_id=None, password_hash=hash_secret("pass")),
            User(username="concurrent_org2", role="humanitarian_org", camp_id=None, password_hash=hash_secret("pass")),
        ]
        db.add_all(users)
        db.flush()
        db.add_all([
            OrganizationUser(user_id=users[0].id, organization_id=org1.id, membership_role="org_admin"),
            OrganizationUser(user_id=users[1].id, organization_id=org2.id, membership_role="org_admin"),
            OrganizationCampAuthorization(organization_id=org1.id, camp_id=1),
            OrganizationCampAuthorization(organization_id=org2.id, camp_id=1),
            OrganizationSpecialty(organization_id=org1.id, category="Flooding"),
            OrganizationSpecialty(organization_id=org2.id, category="Flooding"),
        ])
        db.flush()
        incident = Incident(title="Concurrent flooding", description="Same synthetic incident",
                            category="Flooding", camp_id=1, severity=4, urgency=4, impact=4,
                            vulnerability=4, escalation_risk=4, immediate_danger=False,
                            priority_score=4, suggested_priority="High", approved_priority="High",
                            status="Verified")
        db.add(incident)
        db.commit()
        inc_id = incident.id

    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as c1, TestClient(app) as c2:
            h1 = c1.post("/api/login", json={"username":"concurrent_org1","password":"pass"}).json()
            h2 = c2.post("/api/login", json={"username":"concurrent_org2","password":"pass"}).json()
            headers1 = {"Authorization":"Bearer "+h1["access_token"]}
            headers2 = {"Authorization":"Bearer "+h2["access_token"]}
            with ThreadPoolExecutor(max_workers=2) as executor:
                responses = list(executor.map(
                    lambda headers: (c1 if headers == headers1 else c2).post(
                        f"/api/org/incidents/{inc_id}/claim", headers=headers),
                    [headers1, headers2],
                ))
        assert sorted(response.status_code for response in responses) == [200, 409]
    finally:
        app.dependency_overrides[get_db] = original_override
        engine.dispose()

def test_incident_idempotency_replay_and_payload_mismatch(client):
    payload = {
        "camp_id":1,"access_code":"code","title":"Idempotent report",
        "description":"One isolated report","category":"Flooding",
    }
    headers={"Idempotency-Key":"offline-report-0001"}
    first=client.post("/api/incidents",json=payload,headers=headers)
    replay=client.post("/api/incidents",json=payload,headers=headers)
    assert first.status_code==201
    assert replay.status_code==201
    assert first.json()["id"]==replay.json()["id"]
    assert first.json()["tracking_id"]==replay.json()["tracking_id"]
    mismatch=dict(payload,title="Different report")
    assert client.post("/api/incidents",json=mismatch,headers=headers).status_code==409
    wrong_code=dict(payload,access_code="wrong")
    assert client.post("/api/incidents",json=wrong_code,headers=headers).status_code==403

def test_new_idempotency_tracking_is_independent_and_legacy_replay_compatible(client):
    payload={"camp_id":1,"access_code":"code","title":"Independent tracking",
             "description":"New idempotency tracking","category":"Flooding"}
    headers={"Idempotency-Key":"independent-track-0001"}
    created=client.post("/api/incidents",json=payload,headers=headers)
    assert created.status_code==201
    assert not created.json()["tracking_id"].startswith("idem-")

    key="legacy-compatible-0001"
    legacy_tracking="idem-"+__import__("hashlib").sha256(key.encode()).hexdigest()[:59]
    from backend.database import get_db
    override=app.dependency_overrides[get_db]
    with next(override()) as db:
        db.add(Incident(tracking_id=legacy_tracking,title="Legacy report",
                        description="Legacy payload",category="Flooding",camp_id=1,
                        severity=3,urgency=3,impact=3,vulnerability=3,escalation_risk=3,
                        immediate_danger=False,priority_score=3,suggested_priority="Medium",
                        status="Submitted"))
        db.commit()
    legacy_payload={"camp_id":1,"access_code":"code","title":"Legacy report",
                    "description":"Legacy payload","category":"Flooding"}
    legacy=client.post("/api/incidents",json=legacy_payload,
                       headers={"Idempotency-Key":key})
    assert legacy.status_code==201
    assert legacy.json()["tracking_id"]==legacy_tracking

def test_incident_idempotency_survives_app_restart(tmp_path):
    import importlib
    from backend.database import Base
    from backend.models import Camp
    from backend.security import hash_secret
    db_file=tmp_path/"idempotency_restart.db"
    url="sqlite:///"+db_file.as_posix()
    engine=create_engine(url,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    with factory() as db:
        db.add(Camp(id=1,name="Restart",location="Synthetic",access_code_hash=hash_secret("code")))
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db]=override
    try:
        payload={"camp_id":1,"access_code":"code","title":"Restart report",
                 "description":"Persisted by database","category":"Flooding"}
        headers={"Idempotency-Key":"restart-report-0001"}
        first=TestClient(app).post("/api/incidents",json=payload,headers=headers)
        assert first.status_code==201
        replay=TestClient(app).post("/api/incidents",json=payload,headers=headers)
        assert replay.status_code==201
        assert replay.json()["id"]==first.json()["id"]
        assert replay.json()["tracking_id"]==first.json()["tracking_id"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

def test_incident_idempotency_concurrent_same_key(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    db_file=tmp_path/"idempotency_concurrent.db"
    url="sqlite:///"+db_file.as_posix()
    engine=create_engine(url,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    with factory() as db:
        db.add(Camp(id=1,name="Concurrent",location="Synthetic",access_code_hash=hash_secret("code")))
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db]=override
    payload={"camp_id":1,"access_code":"code","title":"Concurrent report",
             "description":"Same key payload","category":"Flooding"}
    headers={"Idempotency-Key":"concurrent-report-001"}
    try:
        with TestClient(app) as c1, TestClient(app) as c2:
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses=list(pool.map(
                    lambda client: client.post("/api/incidents",json=payload,headers=headers),
                    [c1,c2],
                ))
        assert sorted(r.status_code for r in responses)==[201,201]
        assert len({r.json()["id"] for r in responses})==1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

def test_duplicate_detection_privacy_and_review(client):
    original = client.post("/api/incidents", json={
        "camp_id":1,"access_code":"code","title":"تسرب مياه عند المدخل الشرقي",
        "description":"تجمع مياه الأمطار في الممر قرب الخيام الشمالية",
        "category":"Flooding","severity":4,"urgency":4,"impact":4,"vulnerability":4,"escalation_risk":4,
    })
    duplicate = client.post("/api/incidents", json={
        "camp_id":1,"access_code":"code","title":"تسرّب مياه عند المدخل الشرقي",
        "description":"تجمع مياه الأمطار في الممر قرب الخيام الشمالية",
        "category":"Flooding","severity":4,"urgency":4,"impact":4,"vulnerability":4,"escalation_risk":4,
    })
    assert original.status_code == 201 and duplicate.status_code == 201
    coord = auth(client, "coord")
    team = auth(client, "team")
    other = auth(client, "other")
    original_id = original.json()["id"]
    duplicate_id = duplicate.json()["id"]

    assert client.get(f"/api/incidents/{original_id}/duplicates", headers=team).status_code == 403
    assert client.get(f"/api/incidents/{original_id}/duplicates", headers=other).status_code == 404
    candidates = client.get(f"/api/incidents/{original_id}/duplicates", headers=coord)
    assert candidates.status_code == 200
    assert any(row["id"] == duplicate_id and 0 <= row["similarity"] <= 100 for row in candidates.json()["candidates"])

    review_path = f"/api/incidents/{original_id}/duplicate-review"
    assert client.post(review_path, headers=coord, json={
        "candidate_id":duplicate_id,"decision":"confirmed","reason":"نفس الموقع والوصف",
    }).status_code == 204
    assert client.post(review_path, headers=coord, json={
        "candidate_id":duplicate_id,"decision":"rejected","reason":"x",
    }).status_code == 422
    assert "نفس الموقع والوصف" not in client.get("/api/track/"+original.json()["tracking_id"]).text

def test_password_and_access_code_preserve_whitespace(client):
    from backend.database import get_db
    from backend.main import app
    override = app.dependency_overrides[get_db]
    with next(override()) as db:
        db.add(Camp(id=3, name="Spaced", location="Synthetic", access_code_hash=hash_secret(" code ")))
        db.flush()
        db.add(User(username="spaced_coord", role="coordinator", camp_id=3, password_hash=hash_secret(" pass ")))
        db.commit()
    # Trimmed secrets must fail; exact whitespace secrets must succeed
    assert client.post("/api/login", json={"username":"spaced_coord","password":"pass"}).status_code == 401
    assert client.post("/api/login", json={"username":" spaced_coord ","password":" pass "}).status_code == 200
    assert client.post("/api/incidents", json={"camp_id":3,"access_code":"code","title":"Test","description":"Test desc","category":"Other"}).status_code == 403
    assert client.post("/api/incidents", json={"camp_id":3,"access_code":" code ","title":"Test","description":"Test desc","category":"Other"}).status_code == 201


def test_generated_camp_code_model_trims_only_outer_copy_whitespace():
    from backend.main import Report
    code = "A" * 32
    assert Report(camp_id=1, access_code="  " + code + "\r\n", title="Test title",
                  description="Synthetic test description", category="Other").access_code == code
    assert Report(camp_id=1, access_code=" code ", title="Test title",
                  description="Synthetic test description", category="Other").access_code == " code "

def test_health_bearer_case_and_unknown_api_route(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/nonexistent").status_code == 404
    assert client.get("/api/nonexistent").headers["content-type"].startswith("application/json")
    r = client.post("/api/login", json={"username":"coord","password":"pass"})
    assert r.json()["token_type"] == "bearer"
    lower_bearer = {"Authorization": "bearer " + r.json()["access_token"]}
    assert client.get("/api/me", headers=lower_bearer).status_code == 200



def test_rejected_timeline_is_public_and_minimal(client):
    item = report(client).json()
    headers = auth(client, "coord")
    path = f"/api/incidents/{item['id']}"
    for update in [{"title":"Corrected title"}, {"status":"Rejected","notes":"private note"}]:
        assert client.put(path, headers=headers, json=update).status_code == 200
    data = client.get("/api/track/"+item["tracking_id"]).json()
    assert set(data) == {"updated_at","status","timeline"}
    assert [r["status"] for r in data["timeline"]] == ["Submitted","Rejected"]
    assert all(set(r) == {"status","changed_at"} for r in data["timeline"])
    assert client.get("/api/track/unknown-reference").status_code == 404


