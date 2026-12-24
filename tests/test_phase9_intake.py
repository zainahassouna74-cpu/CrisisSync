from datetime import datetime

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi import HTTPException

from backend import main
from backend.database import Base
from backend.models import (Camp, HumanitarianOrganization, OrganizationCampAuthorization,
                            OrganizationSpecialty, OrganizationUser, User, Incident,
                            IncidentCluster, IncidentClusterMember, Notification)
from backend.security import hash_secret


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("PII_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("REPORTER_HASH_KEY", "phase9-synthetic-test-key")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    session.add(Camp(id=1, name="مخيم اختبار اصطناعي", location="Synthetic", access_code_hash=hash_secret("legacy")))
    session.flush()
    org = HumanitarianOrganization(name="مؤسسة اختبار اصطناعية", code="PHASE9-TEST")
    staff = User(username="phase9-org", password_hash=hash_secret("test"), role="humanitarian_org")
    session.add_all([org, staff]); session.flush()
    session.add_all([OrganizationUser(user_id=staff.id, organization_id=org.id, membership_role="org_admin"),
        OrganizationCampAuthorization(organization_id=org.id, camp_id=1),
        OrganizationSpecialty(organization_id=org.id, category="Waste")])
    session.commit()
    yield session
    session.close(); engine.dispose()


def intake(**overrides):
    values = {"camp_id": 1, "category": "Waste", "title": "نفايات متراكمة قرب المدخل",
        "description": "القمامة متراكمة بجانب مدخل الحي منذ الصباح", "area": "المنطقة الشمالية",
        "problem_location": "مدخل الحي", "occurred_at": datetime(2026, 12, 1, 8)}
    values.update(overrides)
    return main.Report(**values)


def test_public_intake_without_camp_code_generates_scored_cluster_and_notification(db):
    incident = main.create(intake(), db, "phase9-key-000000000001")
    cluster = db.query(IncidentCluster).one()
    assert incident.tracking_id and incident.status == "Submitted"
    assert incident.reference_code.startswith("CS-") and incident.reference_code != incident.tracking_id
    assert incident.severity is not None and incident.risk_score is not None
    assert cluster.report_count == 1 and cluster.category == "Waste"
    assert db.query(IncidentClusterMember).filter_by(incident_id=incident.id).count() == 1
    notice = db.query(Notification).one()
    assert notice.user_id == db.query(User).filter_by(username="phase9-org").one().id


def test_requested_garbage_near_waterpoint_examples_form_one_cluster(db):
    reports = [
        intake(title="تراكمت النفايات بجانب نقطة توزيع المياه في المنطقة الشمالية من مخيم جباليا",
               description="تراكمت النفايات بجانب نقطة توزيع المياه في المنطقة الشمالية.",
               problem_location="نقطة توزيع المياه"),
        intake(title="يوجد زبالة كثيرة قرب نقطة المياه في المنطقة الشمالية",
               description="يوجد زبالة كثيرة قرب نقطة المياه في المنطقة الشمالية.",
               problem_location="نقطة المياه"),
        intake(title="انتشار الروائح الكريهة والحشرات بسبب القمامة قرب نقطة المياه",
               description="انتشار الروائح الكريهة والحشرات بسبب القمامة قرب نقطة المياه.",
               problem_location="نقطة المياه"),
    ]
    for index, report in enumerate(reports, start=20):
        main.create(report, db, f"phase9-waterpoint-example-{index:04d}")
    cluster = db.query(IncidentCluster).one()
    assert cluster.report_count == 3
    assert db.query(Incident).count() == 3
    assert db.query(IncidentClusterMember).filter_by(cluster_id=cluster.id).count() == 3


def test_contact_is_encrypted_and_repeated_phone_does_not_inflate_distinct_count(db):
    first = main.create(intake(reporter_name="اسم اصطناعي", reporter_phone="+970599000000"),
                        db, "phase9-key-000000000002")
    second = main.create(intake(title="القمامة صارت عالية قرب المدخل", reporter_name="اسم اصطناعي",
        reporter_phone="+970 599-000-000"), db, "phase9-key-000000000003")
    assert first.reporter_name_enc != "اسم اصطناعي"
    assert first.reporter_phone_enc != "+970599000000"
    assert main.decrypt_reporter_contact(first) == {
        "name": "اسم اصطناعي", "phone": "+970599000000", "demo_id": None, "residence_area": None}
    cluster = db.query(IncidentCluster).one()
    assert cluster.report_count == 2
    assert cluster.distinct_reporters == 1


def test_cluster_counts_new_distinct_reporter_with_real_session_autoflush_disabled(db):
    # Production SessionLocal is configured with autoflush=False.
    db.autoflush = False
    for index in range(1, 4):
        main.create(intake(
            title=f"نفايات قرب نقطة المياه بلاغ {index}",
            description=f"بلاغ اصطناعي {index}: تراكم القمامة قرب نقطة المياه المشتركة.",
            reporter_phone=f"+٩٩٩ ٠٠٠٠٠{index:02d}"),
            db, f"phase9-distinct-reporter-{index:04d}")
    cluster = db.query(IncidentCluster).one()
    assert cluster.report_count == 3
    assert cluster.distinct_reporters == 3
    assert cluster.risk_score > 0


def test_demo_identifier_and_home_area_are_encrypted_and_keyed_without_raw_storage(db):
    first = main.create(intake(reporter_demo_id="DEMO-CITIZEN-001",
                               reporter_residence_area="شمال المنطقة"),
                        db, "phase9-demo-id-0000000001")
    second = main.create(intake(title="تراكم نفايات عند المدخل",
                                reporter_demo_id="demo citizen 001",
                                reporter_residence_area="شمال المنطقة"),
                         db, "phase9-demo-id-0000000002")
    assert first.reporter_demo_id_enc != "DEMO-CITIZEN-001"
    assert first.reporter_residence_area_enc != "شمال المنطقة"
    assert main.decrypt_reporter_contact(first) == {
        "name": None, "phone": None, "demo_id": "DEMO-CITIZEN-001",
        "residence_area": "شمال المنطقة"}
    cluster = db.query(IncidentCluster).one()
    assert cluster.distinct_reporters == 1
    assert first.reporter_key == second.reporter_key


def test_reporter_identifier_requires_separate_hmac_key(db, monkeypatch):
    monkeypatch.delenv("REPORTER_HASH_KEY", raising=False)
    with pytest.raises(HTTPException) as exc:
        main.create(intake(reporter_demo_id="DEMO-CITIZEN-002"),
                    db, "phase9-no-hmac-key-00001")
    assert exc.value.status_code == 503
    assert db.query(Incident).count() == 0


def test_honeypot_rejects_without_saving_a_report(db):
    with pytest.raises(HTTPException) as rejected:
        main.create(intake(website="spam"), db, "phase9-key-000000000004")
    assert rejected.value.status_code == 400
    assert db.query(Incident).count() == 0


def test_reporter_data_fails_closed_without_encryption_key(db, monkeypatch):
    monkeypatch.delenv("PII_ENCRYPTION_KEY", raising=False)
    with pytest.raises(HTTPException) as rejected:
        main.create(intake(reporter_phone="+970599000000"), db, "phase9-key-000000000005")
    assert rejected.value.status_code == 503
    assert db.query(Incident).count() == 0


def test_same_text_in_other_location_stays_a_separate_cluster(db):
    first = main.create(intake(), db, "phase9-key-000000000006")
    second = main.create(intake(problem_location="خلف المركز الصحي"), db, "phase9-key-000000000007")
    assert first.id != second.id
    assert db.query(IncidentCluster).count() == 2


def test_single_report_with_direct_danger_is_critical(db):
    report = main.create(intake(category="Shelter", title="حريق في خيمة", description="حريق مباشر الآن"),
                         db, "phase9-key-000000000008")
    cluster = db.query(IncidentCluster).filter_by(category="Shelter").one()
    assert report.immediate_danger is True
    assert cluster.report_count == 1 and cluster.risk_level == "Critical"


def test_organization_cluster_feed_is_scoped_and_timeline_omits_internal_notes(db):
    incident = main.create(intake(), db, "phase9-key-000000000009")
    cluster = db.query(IncidentCluster).one()
    user = db.query(User).filter_by(username="phase9-org").one()
    feed = main.org_clusters(db, user)
    assert [row["id"] for row in feed] == [cluster.id]
    assert "reporter_phone" not in feed[0]
    from backend.models import IncidentHistory
    db.add(IncidentHistory(incident_id=incident.id, changed_by=None, old_status="Submitted",
                           new_status="Verified", notes="PRIVATE STAFF NOTE"))
    db.flush()
    timeline = main.org_cluster_timeline(cluster.id, db, user)
    assert any("Verified" in row["label"] for row in timeline)
    assert all("PRIVATE STAFF NOTE" not in str(row) for row in timeline)


def test_coordinator_can_split_a_member_with_a_reason_and_preserve_reports(db):
    incident = main.create(intake(), db, "phase9-key-000000000010")
    main.create(intake(title="القمامة متراكمة عند المدخل", description="نفايات تتجمع عند مدخل الحي"),
                db, "phase9-key-000000000011")
    cluster = db.query(IncidentCluster).one()
    coordinator = User(username="phase9-coord", password_hash="unused", role="coordinator", camp_id=1)
    db.add(coordinator);db.commit()
    result = main.split_cluster_member(cluster.id, incident.id,
        main.ClusterSplit(reason="الموقع الفعلي مختلف"), db, coordinator)
    assert result["incident_id"] == incident.id
    assert db.query(Incident).count() == 2
    assert db.query(IncidentClusterMember).filter_by(incident_id=incident.id).count() == 1
    assert db.query(main.IncidentHistory).filter(main.IncidentHistory.incident_id == incident.id,
        main.IncidentHistory.notes.contains("الموقع الفعلي مختلف")).count() == 1
