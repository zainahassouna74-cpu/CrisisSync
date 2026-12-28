"""Tests run on a real, separate PostgreSQL database, through a real HTTP server.

Set TEST_DATABASE_URL (default: the compose database server, database "crisissync_test").
The database is wiped, so its name must contain "test".
"""
import os
import threading
import time
from types import SimpleNamespace

import psycopg
import pytest
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url

TEST_URL = os.getenv("TEST_DATABASE_URL", "postgresql://crisissync:crisissync@localhost:5433/crisissync_test")
if "test" not in make_url(TEST_URL).database:
    raise SystemExit("Refusing to run: the test database name must contain 'test'.")
os.environ.update(APP_ENV="test", DATABASE_URL=TEST_URL, SESSION_SECRET="test-session-" + "s" * 32,
                  REPORTER_HASH_KEY="test-reporter-" + "r" * 32, PII_ENCRYPTION_KEY=Fernet.generate_key().decode())
os.environ.pop("TRUST_PROXY_HEADERS", None)

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402

from backend.auth import hash_password  # noqa: E402
from backend.database import SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.middleware import limiter  # noqa: E402
from backend.models import Camp, Category, Institution, User  # noqa: E402

PASSWORD = "Test-Password-2026!"
PASSWORD_HASH = hash_password(PASSWORD)


def recreate_database(url: str) -> None:
    target = make_url(url)
    server = target.set(database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(server, autocommit=True) as connection:
        connection.execute(f'DROP DATABASE IF EXISTS "{target.database}" WITH (FORCE)')
        connection.execute(f'CREATE DATABASE "{target.database}"')


@pytest.fixture(scope="session")
def server():
    recreate_database(TEST_URL)
    command.upgrade(Config("alembic.ini"), "head")
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8123, log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        time.sleep(0.05)
    yield "http://127.0.0.1:8123"
    running.should_exit = True
    thread.join(10)


@pytest.fixture
def world(server):
    """Two camps, two coordinators, two NGOs, one municipality, one admin. Fresh for every test."""
    limiter.hits.clear()
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE camps, institutions, users, incidents, reports, audit_log RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        a, b = Camp(code="CMP-A", name="مخيم أ", governorate="غزة"), Camp(code="CMP-B", name="مخيم ب", governorate="رفح")
        category = lambda *codes: [db.get(Category, code) for code in codes]
        ngo1 = Institution(name="مؤسسة أولى", code="NGO-1", kind="organization", camps=[a, b], categories=category("Sewage", "Power", "FireHazard", "WaterShortage"))
        ngo2 = Institution(name="مؤسسة ثانية", code="NGO-2", kind="organization", camps=[a], categories=category("Sewage", "WaterShortage"))
        city = Institution(name="بلدية", code="CITY", kind="municipality", camps=[a], categories=category("Sewage", "Waste"))
        db.add_all([a, b, ngo1, ngo2, city])
        db.flush()
        user = lambda name, role, **scope: User(username=name, full_name=name, role=role, password_hash=PASSWORD_HASH, **scope)
        db.add_all([user("coord_a", "coordinator", camp_id=a.id), user("coord_b", "coordinator", camp_id=b.id), user("root", "admin"),
                    user("ngo1", "organization", institution_id=ngo1.id), user("ngo2", "organization", institution_id=ngo2.id),
                    user("city", "municipality", institution_id=city.id)])
        db.commit()
        ids = SimpleNamespace(a=a.id, b=b.id, ngo1=ngo1.id, ngo2=ngo2.id, city=city.id)
    clients = {}

    def client(username=None):
        if username not in clients:
            clients[username] = httpx.Client(base_url=server, timeout=30)
            if username:
                answer = clients[username].post("/api/auth/login", json={"username": username, "password": PASSWORD})
                clients[username].headers["Authorization"] = "Bearer " + answer.json()["access_token"]
        return clients[username]

    yield SimpleNamespace(client=client, ids=ids, url=server)
    for item in clients.values():
        item.close()


def report(camp, citizen=1, **changes):
    """A valid medium-risk sewage report."""
    data = dict(full_name="مواطن تجريبي", citizen_id=f"DEMO-ID-{citizen:06d}", phone=f"0500{citizen:06d}", camp_id=camp,
                neighborhood="المربع الشمالي", location="قرب المدرسة", landmark="مدرسة النور", title="انسداد خط صرف فرعي", category="Sewage",
                description="انسد خط الصرف الفرعي وبدأت المياه العادمة تتجمع بجانب الحمامات المشتركة")
    return {**data, **changes}


def send(client, data, key=None):
    return client.post("/api/reports", json=data, headers={"Idempotency-Key": key} if key else {})


def open_incident(world, **changes):
    """Submit one report and approve it. Returns (incident id, tracking reference)."""
    created = send(world.client(), report(world.ids.a, **changes))
    assert created.status_code == 201, created.text
    coordinator = world.client("coord_a")
    incident = max(i["id"] for i in coordinator.get("/api/incidents?page_size=100").json()["items"])
    assert coordinator.post(f"/api/incidents/{incident}/status", json={"action": "approve"}).status_code == 200
    return incident, created.json()["tracking_ref"]
