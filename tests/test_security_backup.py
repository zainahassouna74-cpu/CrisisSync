import sqlite3
from backend.guard import RateLimiter

def test_rate_limit():
    limiter = RateLimiter()
    assert limiter.allow("a", 2)
    assert limiter.allow("a", 2)
    assert not limiter.allow("a", 2)
    assert limiter.allow("b", 2)

def test_online_backup(tmp_path, monkeypatch):
    import backend.backup as backup
    source = tmp_path / "source.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE sample (value TEXT)")
        db.execute("INSERT INTO sample VALUES ('synthetic')")
    monkeypatch.setattr(backup, "DATABASE_URL", "sqlite:///" + source.as_posix())
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    result = backup.backup_sqlite()
    with sqlite3.connect(result) as db:
        assert db.execute("SELECT value FROM sample").fetchone()[0] == "synthetic"
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

def test_body_limit():
    from fastapi.testclient import TestClient
    from backend.main import app
    response = TestClient(app).post("/api/login", content=b"x" * 17000)
    assert response.status_code == 413
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"

def test_rate_limit_buckets_and_429_headers():
    from backend.guard import _rate_bucket, security_middleware, limiter
    assert _rate_bucket("/api/login", "POST") == ("login", 10)
    assert _rate_bucket("/api/login/", "GET") == ("read", 120)
    assert _rate_bucket("/api/incidents/1", "PUT") == ("write", 60)
    assert _rate_bucket("/api/incidents/1", "DELETE") == ("write", 60)
    assert _rate_bucket("/api/track/abc", "GET") == ("track", 30)

    from fastapi.testclient import TestClient
    from backend.main import app
    limiter.entries.clear()
    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/login", json={}).status_code == 422
    blocked = client.post("/api/login", json={})
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"
    assert blocked.headers["x-content-type-options"] == "nosniff"
    limiter.entries.clear()

def test_token_validation_and_dynamic_secret(monkeypatch):
    import base64, hashlib, hmac, json, time
    from backend import security
    monkeypatch.setenv("SESSION_SECRET", "a" * 32)
    token = security.issue_token(42)
    assert security.read_token(token) == 42
    # Reject boolean uid even if properly signed
    payload = base64.urlsafe_b64encode(json.dumps({"uid": True, "exp": int(time.time()) + 60}).encode()).decode().rstrip("=")
    sig = hmac.new(("a" * 32).encode(), payload.encode(), hashlib.sha256).hexdigest()
    assert security.read_token(f"{payload}.{sig}") is None
    assert security.read_token("malformed") is None

def test_sqlite_foreign_keys_enabled(tmp_path):
    from sqlalchemy import create_engine, event
    from backend.database import _enable_sqlite_foreign_keys
    eng = create_engine("sqlite:///" + (tmp_path / "fk_test.db").as_posix())
    event.listen(eng, "connect", _enable_sqlite_foreign_keys)
    with eng.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    eng.dispose()
