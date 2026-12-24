import sqlite3
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from backend.models import Camp, Incident, IncidentHistory, User
from backend.seed_enhanced import seed_enhanced

VALID_TRANSITIONS = {
    (None, "Submitted"),
    ("Submitted", "Verified"),
    ("Submitted", "Rejected"),
    ("Verified", "Assigned"),
    ("Verified", "Rejected"),
    ("Assigned", "In Progress"),
    ("In Progress", "Resolved"),
    ("Resolved", "Closed"),
}


def test_seed_enhanced_creates_consistent_dataset(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "SyntheticSeedOnly!2026")
    db_file = tmp_path / "demo_enhanced.db"
    url = "sqlite:///" + db_file.as_posix()
    summary = seed_enhanced(target_url=url, seed_value=20261222)
    assert summary["skipped"] is False
    assert summary["camps"] == 5
    assert summary["users"] == 15
    assert summary["incidents"] == 150

    with sqlite3.connect(db_file) as raw:
        assert raw.execute("SELECT id, name FROM camps ORDER BY id").fetchall() == [
            (1, "الشاطئ — BCH-02"), (2, "النصيرات — NUS-03"),
            (3, "خان يونس — KNY-04"), (4, "جباليا — JAB-01"), (5, "رفح — RAF-05")]

    with sqlite3.connect(db_file) as raw:
        assert raw.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert raw.execute("PRAGMA foreign_key_check").fetchall() == []

    engine = create_engine(url)
    SessionFactory = sessionmaker(bind=engine)
    with SessionFactory() as db:
        assert db.query(User).filter_by(role="coordinator").count() == 5
        assert db.query(User).filter_by(role="team").count() == 10
        incidents = db.query(Incident).all()
        assert len(incidents) == 150
        assert len({i.reference_code for i in incidents}) == 150
        assert all(i.reference_code.startswith("CS-DEMO-") for i in incidents)

        statuses = {i.status for i in incidents}
        assert statuses == {"Submitted", "Verified", "Assigned", "In Progress", "Resolved", "Closed", "Rejected"}
        categories = {i.category for i in incidents}
        assert categories == {"Flooding", "Sewage", "Waste", "Shelter", "Other"}
        assert len({i.camp_id for i in incidents}) == 5
        for camp in db.query(Camp):
            local = [i for i in incidents if i.camp_id == camp.id]
            assert sum(i.immediate_danger for i in local) == 6
            assert all(sum(i.category == c for i in local) == 6 for c in categories)
            assert len({i.created_at.date() for i in local}) >= 10

        users_by_id = {u.id: u for u in db.query(User).all()}
        for inc in incidents:
            if inc.status in {"Assigned", "In Progress", "Resolved", "Closed"}:
                assert inc.assigned_to is not None
                assert users_by_id[inc.assigned_to].camp_id == inc.camp_id
                assert users_by_id[inc.assigned_to].role == "team"
            else:
                assert inc.assigned_to is None

            hist = db.scalars(
                select(IncidentHistory).where(IncidentHistory.incident_id == inc.id).order_by(IncidentHistory.id.asc())
            ).all()
            assert len(hist) >= 1
            assert hist[0].old_status is None and hist[0].new_status == "Submitted"
            assert hist[-1].new_status == inc.status
            for prev, curr in zip(hist, hist[1:]):
                assert curr.old_status == prev.new_status
                assert (curr.old_status, curr.new_status) in VALID_TRANSITIONS
    engine.dispose()

    # Running a second time skips safely
    second = seed_enhanced(target_url=url, seed_value=20261222)
    assert second["skipped"] is True


def test_seed_enhanced_requires_unique_password_before_creating_accounts(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_SEED_PASSWORD", raising=False)
    db_file = tmp_path / "missing_password_demo.db"
    with pytest.raises(RuntimeError, match="DEMO_SEED_PASSWORD"):
        seed_enhanced(target_url="sqlite:///" + db_file.as_posix())
    if db_file.exists():
        with sqlite3.connect(db_file) as raw:
            assert raw.execute("SELECT count(*) FROM users").fetchone()[0] == 0

