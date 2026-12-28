"""Migrations, startup checks, database failure, website files and the demo seed."""
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from sqlalchemy.engine import make_url

from conftest import TEST_URL, recreate_database

ROOT = Path(__file__).resolve().parent.parent
OTHER_URL = make_url(TEST_URL).set(database="crisissync_test_migration").render_as_string(hide_password=False)


def run(*args, **env):
    return subprocess.run([sys.executable, "-m", *args], cwd=ROOT, capture_output=True, text=True, timeout=55,
                          env={**os.environ, "DATABASE_URL": OTHER_URL, **env})


def test_fresh_install_matches_the_models():
    recreate_database(OTHER_URL)
    assert run("alembic", "upgrade", "head").returncode == 0
    checked = run("alembic", "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr


OLD_DATA = """
INSERT INTO camps VALUES (1, 'مخيم — JAB-01', 'جباليا', 'x'), (2, 'مخيم بلا رمز', 'غزة', 'x');
INSERT INTO users (id, username, password_hash, role, camp_id) VALUES (1,'coord','s:h','coordinator',1),(2,'team1','s:h','team',1),(3,'org1','s:h','humanitarian_org',NULL),(4,'org2','s:h','humanitarian_org',NULL),(5,'lost','s:h','humanitarian_org',NULL);
INSERT INTO humanitarian_orgs (id,name,code) VALUES (1,'مؤسسة 1','O1'),(2,'مؤسسة 2','O2');
INSERT INTO organization_users (user_id,organization_id,membership_role) VALUES (3,1,'a'),(4,2,'a');
INSERT INTO organization_camp_authorizations (organization_id,camp_id) VALUES (1,1),(2,1);
INSERT INTO organization_specialties (organization_id,category) VALUES (1,'Sewage'),(2,'Flood');
INSERT INTO incidents (id,tracking_id,title,description,category,camp_id,severity,urgency,impact,vulnerability,escalation_risk,immediate_danger,priority_score,suggested_priority,approved_priority,status,assigned_to,created_at,updated_at,reporter_key)
SELECT n,'track-'||n,'بلاغ '||n,'وصف قديم','Sewage',1,3,3,3,3,3,n=4,3,'Medium',CASE WHEN n=2 THEN 'Critical' END,s,CASE WHEN n=3 THEN 2 END,now(),now(),k
FROM (VALUES (1,'Resolved','a'),(2,'Submitted','b'),(3,'Assigned',NULL),(4,'Verified',NULL),(5,'Rejected',NULL),(6,'In Progress',NULL)) v(n,s,k);
INSERT INTO incident_clusters (id,camp_id,title,category,area,status,first_report_at,last_report_at,created_at,updated_at) VALUES (1,1,'x','Sewage','a','Resolved',now(),now(),now(),now());
INSERT INTO incident_cluster_members (cluster_id,incident_id,linked_at) VALUES (1,1,now()),(1,2,now());
INSERT INTO incident_claims (incident_id,coordination_id,organization_id,claimed_by,status,claimed_at) VALUES (1,'cluster-1',1,3,'Resolved',now()),(4,'incident-4',1,3,'Active',now());
INSERT INTO incident_history (incident_id,changed_by,old_status,new_status,changed_at) VALUES (1,1,'Submitted','Verified',now());
"""


def test_upgrade_keeps_old_data():
    recreate_database(OTHER_URL)
    assert run("alembic", "upgrade", "0004_account_security").returncode == 0
    with psycopg.connect(OTHER_URL, autocommit=True) as db:
        db.execute(OLD_DATA)
    upgraded = run("alembic", "upgrade", "head")
    assert upgraded.returncode == 0, upgraded.stderr[-2000:]
    assert run("alembic", "check").returncode == 0
    with psycopg.connect(OTHER_URL) as db:
        rows = db.execute("SELECT r.tracking_ref, i.status, i.priority_score, i.report_count, n.name FROM reports r JOIN incidents i ON i.id = r.incident_id"
                          " LEFT JOIN claims c ON c.incident_id = i.id AND c.status <> 'Released' LEFT JOIN institutions n ON n.id = c.institution_id ORDER BY 1").fetchall()
        assert rows == [
            ("track-1", "Resolved", 8.5, 2, "مؤسسة 1"), ("track-2", "Resolved", 8.5, 2, "مؤسسة 1"),      # one cluster, one status now
            ("track-3", "In Progress", 6.0, 1, "فريق الاستجابة - مخيم"),                                 # old team became an institution
            ("track-4", "In Progress", 10.0, 1, "مؤسسة 1"), ("track-5", "Rejected", 6.0, 0, None),
            ("track-6", "Open", 6.0, 1, None)]                                                           # in progress without an owner
        assert db.execute("SELECT code, governorate FROM camps ORDER BY id").fetchall() == [("JAB-01", "شمال غزة"), ("CAMP-02", "غزة")]
        assert db.execute("SELECT username, role FROM users ORDER BY id").fetchall() == [
            ("coord", "coordinator"), ("team1", "organization"), ("org1", "organization"), ("org2", "organization")]
        assert db.execute("INSERT INTO camps (code,name,governorate,active) VALUES ('N','n','g',true) RETURNING id").fetchone()[0] == 3
    assert run("backend.manage", "rescore").returncode == 0


def test_demo_seed(tmp_path):
    recreate_database(OTHER_URL)
    run("alembic", "upgrade", "head")
    assert run("backend.manage", "seed-demo", DEMO_PASSWORD="weak").returncode == 1
    seeded = run("backend.manage", "seed-demo", DEMO_PASSWORD="Demo-Password-2026!")
    assert seeded.returncode == 0, seeded.stderr[-2000:]
    assert run("backend.manage", "seed-demo", DEMO_PASSWORD="Demo-Password-2026!").returncode == 1          # never twice
    with psycopg.connect(OTHER_URL) as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] >= 150
        assert db.execute("SELECT count(DISTINCT status) FROM incidents").fetchone()[0] == 7
        wrong = db.execute("SELECT count(*) FROM incidents WHERE priority_score <> LEAST(10, base_score + repetition_bonus)").fetchone()[0]
        assert wrong == 0
        assert db.execute("SELECT count(*) FROM status_history WHERE changed_at > now() AT TIME ZONE 'utc'").fetchone()[0] == 0


GOOD = dict(APP_ENV="production", DATABASE_URL="postgresql://u:p@h/d?sslmode=require")


@pytest.mark.parametrize("env,message", [
    ({"SESSION_SECRET": ""}, "SESSION_SECRET"), ({"REPORTER_HASH_KEY": "short"}, "REPORTER_HASH_KEY"), ({"PII_ENCRYPTION_KEY": "bad"}, "PII_ENCRYPTION_KEY"),
    ({"DATABASE_URL": "postgresql://u:p@h/d"}, "sslmode"), ({"SESSION_SECRET": "dev-only-" + "x" * 40}, "development secrets"), ({}, None)])
def test_unsafe_settings_stop_the_server(env, message):
    code = ["-c", "from backend.config import check_settings; check_settings()"]
    result = subprocess.run([sys.executable, *code], cwd=ROOT, capture_output=True, text=True, env={**os.environ, **GOOD, **env})
    assert (result.returncode == 0) if message is None else (message in result.stderr and result.returncode == 1)


def test_database_failure_gives_503_without_details():
    code = """
import os
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app) as client:
    assert client.get('/api/health').status_code == 200
    for path in ('/api/ready', '/api/public/options'):
        answer = client.get(path)
        assert answer.status_code == 503 and 'secretpw' not in answer.text and '127.0.0.1' not in answer.text
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=55,
                            env={**os.environ, "DATABASE_URL": "postgresql://u:secretpw@127.0.0.1:1/none"})
    assert result.returncode == 0, result.stderr[-1500:]
    assert "secretpw" not in result.stderr


def test_health_ready_headers(world):
    client = world.client()
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/ready").json()["database_version"] == "0007_registration"
    page = client.get("/")
    assert page.status_code == 200 and page.headers["x-frame-options"] == "DENY" and "content-security-policy" in page.headers
    assert client.get("/api/nothing").status_code == 404


def test_website_files_are_consistent():
    """The live site once failed because the script used a button that no longer existed."""
    html = (ROOT / "web/index.html").read_text("utf-8")
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    for script in (ROOT / "web").glob("*.js"):
        used = set(re.findall(r'\$\("#([A-Za-z][\w-]*)"\)', script.read_text("utf-8")))
        assert used <= set(ids), (script.name, used - set(ids))
    shell = re.search(r"SHELL = \[(.*?)\]", (ROOT / "web/sw.js").read_text("utf-8"), re.S).group(1)
    for path in re.findall(r'"([^"]+)"', shell):
        assert path == "/" or (ROOT / "web" / path.lstrip("/")).exists()
    assert "innerHTML" not in "".join(p.read_text("utf-8") for p in (ROOT / "web").glob("*.js"))
