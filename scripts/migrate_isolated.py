"""Apply migrations only to an explicitly named isolated database."""
import os
import subprocess
import sys
from pathlib import Path
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parents[1]


def main():
    url = os.getenv("MIGRATION_DATABASE_URL")
    if not url:
        raise SystemExit("Set MIGRATION_DATABASE_URL explicitly.")
    parsed = make_url(url)
    if parsed.database and "crisissync.db" in str(parsed.database):
        raise SystemExit("Protected original database name is not allowed.")
    if parsed.database and "backups" in str(parsed.database):
        raise SystemExit("Protected backups path is not allowed.")
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URL"] = url
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
    )


if __name__ == "__main__":
    main()
