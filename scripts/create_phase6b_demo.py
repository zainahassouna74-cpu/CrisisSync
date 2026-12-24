"""Create an independent Phase 6B demo database from a copy of the Phase 4/5 demo."""
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.security import hash_secret

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "crisissync_demo_v2.db"
TARGET = ROOT / "crisissync_demo_phase6b.db"
demo_password = os.getenv("DEMO_SEED_PASSWORD", "")
if len(demo_password) < 12:
    raise RuntimeError("Set a unique DEMO_SEED_PASSWORD of at least 12 characters for the local Phase 6B demo.")

if TARGET.exists():
    raise RuntimeError("Independent Phase 6B demo already exists; refusing to overwrite.")
shutil.copy2(SOURCE, TARGET)

url = "sqlite:///" + TARGET.as_posix()
environment = os.environ.copy()
environment["ALEMBIC_DATABASE_URL"] = url
subprocess.run(
    [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", "head"],
    cwd=ROOT,
    env=environment,
    check=True,
)

orgs = [
    ("مؤسسة المياه الاصطناعية", "SYN-WATER", [1], ["Flooding", "Sewage"]),
    ("مؤسسة المأوى الاصطناعية", "SYN-SHELTER", [2], ["Shelter"]),
    ("مؤسسة النفايات الاصطناعية", "SYN-WASTE", [3], ["Waste"]),
    ("مؤسسة الاستجابة المشتركة", "SYN-JOINT", [4], ["Flooding", "Shelter", "Other"]),
    ("مؤسسة الإغاثة الاصطناعية", "SYN-AID", [5], ["Flooding", "Sewage", "Waste", "Shelter", "Other"]),
]
password_hash = hash_secret(demo_password)

with sqlite3.connect(TARGET) as db:
    for index, (name, code, camps, categories) in enumerate(orgs, start=1):
        cursor = db.execute(
            "INSERT INTO humanitarian_orgs (name, code, active, created_at) "
            "VALUES (?, ?, 1, CURRENT_TIMESTAMP)",
            (name, code),
        )
        org_id = cursor.lastrowid
        cursor = db.execute(
            "INSERT INTO users (username, password_hash, role, camp_id) VALUES (?, ?, 'humanitarian_org', NULL)",
            (f"org_{index}", password_hash),
        )
        user_id = cursor.lastrowid
        db.execute(
            "INSERT INTO organization_users (user_id, organization_id, membership_role, active) "
            "VALUES (?, ?, 'org_admin', 1)",
            (user_id, org_id),
        )
        for camp_id in camps:
            db.execute(
                "INSERT INTO organization_camp_authorizations (organization_id, camp_id) VALUES (?, ?)",
                (org_id, camp_id),
            )
        for category in categories:
            db.execute(
                "INSERT INTO organization_specialties (organization_id, category) VALUES (?, ?)",
                (org_id, category),
            )
    db.commit()

print(TARGET)
