from scripts.verify_neon_readonly import inspect_database


class FakeCursor:
    def __init__(self, tables, readonly="on", tls=True):
        self.tables = tables
        self.readonly = readonly
        self.tls = tls
        self.row = None
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query):
        self.statements.append(query)
        if query.startswith("SET TRANSACTION READ ONLY"):
            self.row = None
        elif "current_database()" in query:
            self.row = ("neondb", "neondb_owner", "public", self.readonly, "PostgreSQL mock")
        elif "pg_stat_ssl" in query:
            self.row = (self.tls, "TLSv1.3", "mock-cipher") if self.tls is not None else None
        elif "information_schema.tables" in query:
            self.rows = [(table,) for table in self.tables]
        elif "alembic_version" in query:
            self.rows = [("0002_phase7_idempotency",)]
        elif "information_schema.columns" in query:
            self.rows = [("id",), ("reference_code",)]
        elif "count(*) FROM public.incidents" in query:
            self.row = (0,)
        elif "count(*) FROM public.camps" in query:
            self.row = (0,)
        else:
            raise AssertionError("Unexpected SQL in mock test")

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, cursor, pgconn_tls=True):
        self.fake_cursor = cursor
        self.pgconn = type("FakePGconn", (), {"ssl_in_use": pgconn_tls})()

    def cursor(self):
        return self.fake_cursor

    def rollback(self):
        pass


def test_empty_neon_schema_is_successful_pre_migration_state():
    cursor = FakeCursor([])
    result = inspect_database(FakeConnection(cursor), "ep-demo.eu-central-1.aws.neon.tech", "require")
    assert result["connectivity"] == "successful"
    assert result["tls_active"] is True
    assert result["tls_source"] == "psycopg_pgconn"
    assert result["schema_state"] == "empty"
    assert result["public_table_count"] == 0
    assert result["alembic_state"] == "not_initialized"
    assert not any("alembic_version" in sql or "public.incidents" in sql or "public.camps" in sql
                   for sql in cursor.statements)


def test_initialized_schema_checks_revision_and_existing_tables_only():
    cursor = FakeCursor(["alembic_version", "camps", "incidents"])
    result = inspect_database(FakeConnection(cursor), "ep-demo.eu-central-1.aws.neon.tech", "require")
    assert result["schema_state"] == "present"
    assert result["public_table_count"] == 3
    assert result["alembic_versions"] == ["0002_phase7_idempotency"]
    assert result["migration_head_matches"] is True
    assert result["incident_columns"] == ["id", "reference_code"]
    assert result["reference_code_present"] is True


def test_identity_and_tls_failures_have_safe_stage_diagnostics():
    from scripts.verify_neon_readonly import VerificationError

    try:
        inspect_database(FakeConnection(FakeCursor([], readonly="off")),
                         "ep-demo.eu-central-1.aws.neon.tech", "require")
    except VerificationError as exc:
        assert exc.stage == "session_identity_read_only"
        assert exc.diagnostics == {
            "database_matches_expected": True,
            "role_matches_expected": True,
            "transaction_read_only_on": False,
        }
    else:
        raise AssertionError("Expected read-only guard failure")

    try:
        inspect_database(FakeConnection(FakeCursor([], tls=False), pgconn_tls=False),
                         "ep-demo.eu-central-1.aws.neon.tech", "require")
    except VerificationError as exc:
        assert exc.stage == "tls_negotiation"
        assert exc.diagnostics["tls_state"] == "unencrypted"
        assert exc.diagnostics["pgconn_tls_active"] is False
    else:
        raise AssertionError("Expected TLS guard failure")


def test_pgconn_tls_authoritative_when_stats_is_false_negative():
    cursor = FakeCursor([], tls=False)
    result = inspect_database(FakeConnection(cursor, pgconn_tls=True),
                              "ep-demo.eu-central-1.aws.neon.tech", "require")
    assert result["tls_active"] is True
    assert result["tls_source"] == "psycopg_pgconn"
    assert result["pg_stat_ssl_agrees"] is False


def test_missing_tls_metadata_is_not_reported_as_unencrypted():
    from scripts.verify_neon_readonly import VerificationError

    try:
        inspect_database(FakeConnection(FakeCursor([], tls=None), pgconn_tls=None),
                         "ep-demo.eu-central-1.aws.neon.tech", "require")
    except VerificationError as exc:
        assert exc.stage == "tls_negotiation"
        assert exc.diagnostics["tls_state"] == "unavailable"
    else:
        raise AssertionError("Expected unavailable TLS metadata guard")


def test_migration_runner_loads_project_and_uses_ephemeral_url(monkeypatch):
    import sys
    from pathlib import Path
    from unittest.mock import patch
    from scripts.verify_neon_readonly import apply_migrations

    monkeypatch.delenv("ALEMBIC_DATABASE_URL", raising=False)
    with patch("alembic.command.upgrade") as upgrade:
        apply_migrations("postgresql://safe-test.invalid/neondb")
    assert str(Path(__file__).resolve().parents[1]) in sys.path
    assert upgrade.call_count == 1
    assert upgrade.call_args.args[1] == "head"
    assert "ALEMBIC_DATABASE_URL" not in __import__("os").environ
