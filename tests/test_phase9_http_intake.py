"""HTTP-level regression coverage for encrypted Phase 9 report intake."""
import asyncio
import os

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import main
from backend.database import Base
from backend.guard import limiter
from backend.models import (Camp, HumanitarianOrganization, Incident, IncidentCluster,
                            IncidentClusterMember, IncidentHistory, Notification,
                            OrganizationCampAuthorization, OrganizationSpecialty,
                            OrganizationUser, RiskScoreHistory, User)
from backend.security import hash_secret


def test_http_intake_encrypts_and_commits_report_cluster_and_audit(monkeypatch):
    encryption_key = Fernet.generate_key().decode("ascii")
    monkeypatch.delenv("PII_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("REPORTER_HASH_KEY", "phase9-http-synthetic-hmac-secret")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as setup:
        camp = Camp(name="مخيم HTTP اصطناعي", location="اختبار", access_code_hash=hash_secret("unused"))
        org = HumanitarianOrganization(name="مؤسسة HTTP اصطناعية", code="HTTP-PHASE9-TEST")
        staff = User(username="http-phase9-org", password_hash=hash_secret("synthetic"),
                     role="humanitarian_org")
        setup.add_all([camp, org, staff])
        setup.flush()
        coordinator = User(username="http-phase9-coord", password_hash=hash_secret("synthetic"),
                           role="coordinator", camp_id=camp.id)
        setup.add(coordinator)
        setup.flush()
        setup.add_all([
            OrganizationUser(user_id=staff.id, organization_id=org.id, membership_role="org_admin"),
            OrganizationCampAuthorization(organization_id=org.id, camp_id=camp.id),
            OrganizationSpecialty(organization_id=org.id, category="Waste"),
        ])
        setup.commit()
        camp_id = camp.id

    def override_db():
        with factory() as session:
            yield session

    previous_override = main.app.dependency_overrides.get(main.get_db)
    main.app.dependency_overrides[main.get_db] = override_db
    with limiter.lock:
        limiter.entries.clear()

    async def send_request():
        transport = httpx.ASGITransport(app=main.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            payload = {
                "camp_id": camp_id,
                "category": "Waste",
                "title": "تراكم النفايات قرب نقطة المياه",
                "description": "بلاغ اصطناعي لاختبار مسار HTTP والتجميع.",
                "area": "منطقة اختبار",
                "problem_location": "نقطة مياه اصطناعية",
                "reporter_name": "اسم اختبار اصطناعي",
                "reporter_phone": "+970599000001",
                "reporter_demo_id": "DEMO-CITIZEN-HTTP-001",
                "reporter_residence_area": "شمال المنطقة التجريبية",
            }
            return await client.post("/api/incidents", headers={
                "Idempotency-Key": "phase9-http-regression-0001",
            }, json=payload)

    async def check_staff_http(incident_id, tracking_id):
        transport = httpx.ASGITransport(app=main.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            anonymous = await client.get("/api/org/me")
            login = await client.post("/api/login", json={
                "username": "http-phase9-org", "password": "synthetic"})
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            identity = await client.get("/api/org/me", headers=headers)
            forbidden_role = await client.get("/api/teams", headers=headers)
            feed = await client.get("/api/org/clusters", headers=headers)
            contact_before_claim = await client.get(
                f"/api/org/incidents/{incident_id}/contact", headers=headers)
            public_tracking = await client.get(f"/api/track/{tracking_id}")
            coordinator_login = await client.post("/api/login", json={
                "username": "http-phase9-coord", "password": "synthetic"})
            coordinator_headers = {"Authorization": f"Bearer {coordinator_login.json()['access_token']}"}
            coordinator_contact = await client.get(
                f"/api/coordinator/incidents/{incident_id}/contact", headers=coordinator_headers)
            replay = await client.post("/api/incidents", headers={
                "Idempotency-Key": "phase9-http-regression-0001",
            }, json={
                "camp_id": camp_id,
                "category": "Waste",
                "title": "تراكم النفايات قرب نقطة المياه",
                "description": "بلاغ اصطناعي لاختبار مسار HTTP والتجميع.",
                "area": "منطقة اختبار",
                "problem_location": "نقطة مياه اصطناعية",
                "reporter_name": "اسم اختبار اصطناعي",
                "reporter_phone": "+970599000001",
                "reporter_demo_id": "DEMO-CITIZEN-HTTP-001",
                "reporter_residence_area": "شمال المنطقة التجريبية",
            })
            return (anonymous, login, identity, forbidden_role, feed, contact_before_claim,
                    public_tracking, coordinator_contact, replay)

    old_policy = asyncio.get_event_loop_policy()
    if os.name == "nt" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        # Avoid Python 3.14's Proactor _fallback_socketpair startup hang on this host.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        # Missing process configuration fails closed without persisting a partial report.
        failed = asyncio.run(send_request())
        assert failed.status_code == 503
        with factory() as verify:
            assert verify.query(Incident).count() == 0
            assert verify.query(IncidentCluster).count() == 0
            assert verify.query(IncidentHistory).count() == 0
            assert verify.query(Notification).count() == 0

        # Once a valid temporary key is loaded, the exact idempotency key can be retried safely.
        monkeypatch.setenv("PII_ENCRYPTION_KEY", encryption_key)
        response = asyncio.run(send_request())
        assert response.status_code == 201, response.text
        payload = response.json()
        (anonymous, login, identity, forbidden_role, feed,
         contact_before_claim, public_tracking, coordinator_contact, replay) = asyncio.run(
            check_staff_http(payload["id"], payload["tracking_id"]))
        assert anonymous.status_code == 401
        assert login.status_code == 200
        assert identity.status_code == 200
        assert forbidden_role.status_code == 403
        assert feed.status_code == 200
        assert all("reporter_phone" not in item and "reporter_name" not in item
                   for item in feed.json())
        assert not any(key in payload for key in
                       ("reporter_name", "reporter_phone", "reporter_demo_id", "reporter_residence_area"))
        assert contact_before_claim.status_code == 404
        assert public_tracking.status_code == 200
        assert "tracking_id" not in public_tracking.json()
        assert "tracking_id" not in public_tracking.text
        assert not any(value in public_tracking.text for value in
                       ("اسم اختبار اصطناعي", "+970599000001", "DEMO-CITIZEN-HTTP-001", "شمال المنطقة التجريبية"))
        assert coordinator_contact.status_code == 200
        assert coordinator_contact.json() == {
            "name": "اسم اختبار اصطناعي", "phone": "+970599000001",
            "demo_id": "DEMO-CITIZEN-HTTP-001", "residence_area": "شمال المنطقة التجريبية"}
        assert replay.status_code == 201
        assert replay.json()["id"] == payload["id"]
        with factory() as verify:
            incident = verify.query(Incident).one()
            cluster = verify.query(IncidentCluster).one()
            assert payload["id"] == incident.id
            assert payload["tracking_id"] == incident.tracking_id
            assert incident.reporter_name_enc != "اسم اختبار اصطناعي"
            assert incident.reporter_phone_enc != "+970599000001"
            assert incident.reporter_demo_id_enc != "DEMO-CITIZEN-HTTP-001"
            assert incident.reporter_residence_area_enc != "شمال المنطقة التجريبية"
            assert main.decrypt_reporter_contact(incident) == {
                "name": "اسم اختبار اصطناعي", "phone": "+970599000001",
                "demo_id": "DEMO-CITIZEN-HTTP-001", "residence_area": "شمال المنطقة التجريبية"}
            assert cluster.report_count == 1
            assert verify.query(IncidentClusterMember).filter_by(incident_id=incident.id).count() == 1
            assert verify.query(RiskScoreHistory).filter_by(cluster_id=cluster.id).count() == 1
            history_rows = verify.query(IncidentHistory).filter_by(incident_id=incident.id).all()
            assert len(history_rows) == 2
            audit = next(row for row in history_rows if "contact viewed" in (row.notes or ""))
            assert audit.changed_by is not None
            assert "اسم اختبار اصطناعي" not in audit.notes
            assert "+970599000001" not in audit.notes
            assert verify.query(Notification).count() == 1
    finally:
        asyncio.set_event_loop_policy(old_policy)
        if previous_override is None:
            main.app.dependency_overrides.pop(main.get_db, None)
        else:
            main.app.dependency_overrides[main.get_db] = previous_override
        engine.dispose()
