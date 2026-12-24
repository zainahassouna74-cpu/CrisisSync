import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def test_account_security_migration_preserves_existing_user_rows():
    migration_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0004_account_security.py"
    spec = importlib.util.spec_from_file_location("account_security_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(100) NOT NULL, password_hash VARCHAR(255) NOT NULL, role VARCHAR(30) NOT NULL, camp_id INTEGER)"))
        connection.execute(text("INSERT INTO users VALUES (7, 'existing_user', 'hash-only', 'coordinator', 3)"))
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        user = connection.execute(text("SELECT id, username, role, camp_id, full_name, auth_version FROM users")).one()
        assert tuple(user) == (7, "existing_user", "coordinator", 3, None, 0)
        tables = inspect(connection).get_table_names()
        assert "account_security_audit" in tables
        connection.execute(text("INSERT INTO account_security_audit (user_id, event_type, details, created_at) VALUES (7, 'password_changed', 'sessions_revoked', CURRENT_TIMESTAMP)"))
        assert connection.execute(text("SELECT count(*) FROM account_security_audit")).scalar_one() == 1
    engine.dispose()
