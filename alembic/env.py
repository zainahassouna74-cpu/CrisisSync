import os
import sys
from pathlib import Path
from urllib.parse import urlparse
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

PROJECT_ROOT = Path(__file__).resolve().parents[1]
project_root_text = str(PROJECT_ROOT)
if project_root_text not in sys.path:
    sys.path.insert(0, project_root_text)

from backend.database import DATABASE_URL
from backend.models import Base

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
database_url = os.getenv("ALEMBIC_DATABASE_URL") or DATABASE_URL
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))


def _sqlite_path(url):
    if not url.startswith("sqlite"):
        return None
    parsed = urlparse(url)
    path = parsed.path
    if parsed.netloc and parsed.netloc != "localhost":
        path = f"//{parsed.netloc}{path}"
    if path.startswith("/./"):
        return (Path.cwd() / path[3:]).resolve()
    if path.startswith("/") and os.name == "nt" and len(path) > 2 and path[2] == ":":
        path = path[1:]
    if path == "/:memory:":
        return None
    return Path(path).resolve()


def _protected_migration_target(url):
    path = _sqlite_path(url)
    if path is None:
        return False
    root = Path(__file__).resolve().parents[1]
    protected = {
        (root / "crisissync.db").resolve(),
        (root / "crisissync_demo.db").resolve(),
        (root / "crisissync_demo_v2.db").resolve(),
    }
    if path in protected:
        return True
    try:
        path.relative_to((root / "backups").resolve())
        return True
    except ValueError:
        return False


if _protected_migration_target(database_url) and os.getenv("CRISIS_SYNC_ALLOW_PROTECTED_MIGRATION") != "1":
    raise RuntimeError(
        "Protected database migration blocked. Use an isolated copy or set "
        "CRISIS_SYNC_ALLOW_PROTECTED_MIGRATION=1 only with explicit approval."
    )


def run_migrations_offline():
    context.configure(url=database_url, target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"}, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    configuration = config.get_section(config.config_ini_section)
    configuration["sqlalchemy.url"] = database_url
    connectable = engine_from_config(configuration, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          compare_type=True, render_as_batch=connection.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
