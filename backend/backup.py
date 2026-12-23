"""Online SQLite backups for local development. Azure manages PostgreSQL backups."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy.engine import make_url
from .database import DATABASE_URL

def backup_sqlite():
    url = make_url(DATABASE_URL)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("Local backup requires a file-based SQLite database.")
    source = Path(url.database).resolve()
    if not source.exists():
        raise RuntimeError("Database does not exist yet.")
    folder = Path(os.getenv("BACKUP_DIR", "backups")).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = folder / f"crisissync-{stamp}.sqlite3"
    temp = target.with_suffix(".partial")
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(temp)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Backup integrity check failed.")
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    # Retain the most recent seven backups created by this application.
    for old in sorted(folder.glob("crisissync-*.sqlite3"), reverse=True)[7:]:
        old.unlink()
    return target

if __name__ == "__main__":
    print(backup_sqlite())


