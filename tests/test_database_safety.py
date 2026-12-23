import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"


def _clean_environment():
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env.pop("ALEMBIC_DATABASE_URL", None)
    env.pop("CRISIS_SYNC_ALLOW_PROTECTED_MIGRATION", None)
    env.pop("APP_ENV", None)
    env.pop("LOCAL_BACKUPS", None)
    return env


def test_test_environment_requires_explicit_database_url():
    env = _clean_environment()
    env["APP_ENV"] = "test"
    result = subprocess.run(
        [str(PYTHON), "-c", "import backend.database"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "explicit DATABASE_URL" in result.stderr


def test_app_lifespan_has_no_create_all():
    source = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert "Base.metadata.create_all" not in source


def test_alembic_blocks_original_database_by_default():
    env = _clean_environment()
    env["ALEMBIC_DATABASE_URL"] = "sqlite:///./crisissync.db"
    result = subprocess.run(
        [str(PYTHON), "-m", "alembic", "-c", "alembic.ini", "current"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Protected database migration blocked" in result.stderr


def test_alembic_allows_isolated_phase6b_database():
    env = _clean_environment()
    env["ALEMBIC_DATABASE_URL"] = "sqlite:///./crisissync_demo_phase6b.db"
    result = subprocess.run(
        [str(PYTHON), "-m", "alembic", "-c", "alembic.ini", "current"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
