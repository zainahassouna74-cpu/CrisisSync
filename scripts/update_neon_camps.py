"""Transactionally rename the five existing synthetic Neon camps and rotate codes.

The identifier is kept in Camp.name because the current schema has no separate
identifier column. Raw access codes are written only to the current user's local
AppData directory and are never printed.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from backend.security import hash_secret, verify_secret


EXPECTED_REGION = "eu-central-1.aws.neon.tech"
EXPECTED_REVISION = "0002_phase7_idempotency"
OLD_TO_NEW = {
    "مخيم الساحل التجريبي | CS8C5": "مخيم جباليا — JAB-01",
    "مخيم الشاطئ التجريبي | CS8C5": "مخيم الشاطئ — BCH-02",
    "مخيم الوسطى التجريبي | CS8C5": "مخيم النصيرات — NUS-03",
    "مخيم الجنوب التجريبي | CS8C5": "مخيم خان يونس — KNY-04",
    "مخيم الروابي التجريبي | CS8C5": "مخيم رفح — RAF-05",
}
EXPECTED_COUNTS = {
    "camps": 5,
    "incidents": 150,
    "incident_history": 497,
    "users": 20,
    "humanitarian_orgs": 5,
    "coordination_incident_links": 150,
    "organization_users": 5,
    "organization_camp_authorizations": 10,
    "organization_specialties": 25,
}


def _target_url(raw: str) -> str:
    url = make_url(raw)
    host = url.host or ""
    if (url.get_backend_name() != "postgresql" or not host.endswith(EXPECTED_REGION)
            or "pooler" in host or url.database != "neondb" or url.username != "neondb_owner"):
        raise RuntimeError("Target mismatch; expected direct Frankfurt Neon neondb/neondb_owner.")
    if url.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
        raise RuntimeError("Neon TLS is required.")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def _counts(cur) -> dict[str, int]:
    return {table: cur.execute(f"SELECT count(*) FROM public.{table}").fetchone()[0]
            for table in EXPECTED_COUNTS}


def _camp_relationships(cur, camp_ids: list[int]) -> dict[int, tuple[int, int, int]]:
    result = {}
    for camp_id in camp_ids:
        incident_count = cur.execute(
            "SELECT count(*) FROM public.incidents WHERE camp_id=%s", (camp_id,)
        ).fetchone()[0]
        staff_count = cur.execute(
            "SELECT count(*) FROM public.users WHERE camp_id=%s", (camp_id,)
        ).fetchone()[0]
        authorization_count = cur.execute(
            "SELECT count(*) FROM public.organization_camp_authorizations WHERE camp_id=%s", (camp_id,)
        ).fetchone()[0]
        result[camp_id] = (incident_count, staff_count, authorization_count)
    return result


def _codes_by_name(names: list[str], codes: list[str]) -> dict[str, str]:
    if len(names) != 5 or len(codes) != 5 or len(set(names)) != 5 or len(set(codes)) != 5:
        raise RuntimeError("Expected five unique camp names and five unique access codes.")
    return dict(zip(names, codes))


def _codes_file() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise RuntimeError("LOCALAPPDATA is unavailable; refusing to write access codes.")
    directory = Path(local_app_data) / "CrisisSync"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "camp_access_codes.txt"


def _write_codes(path: Path, rows: list[tuple[str, str]]) -> None:
    content = "CrisisSync Enhanced — camp access codes\nKeep this local and private.\n\n"
    content += "\n".join(f"{name}\n{name.rsplit('—', 1)[-1].strip()} access code: {code}"
                       for name, code in rows)
    created = False
    try:
        with path.open("x", encoding="utf-8", newline="\n") as file:
            created = True
            file.write(content + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.chmod(path, 0o600)
    except Exception:
        if created:
            path.unlink(missing_ok=True)
        raise


def update(raw_url: str) -> dict[str, object]:
    target = _target_url(raw_url)
    output_path = _codes_file()
    if output_path.exists():
        raise RuntimeError("Local access-code file already exists; refusing to overwrite it.")

    codes = [secrets.token_urlsafe(24) for _ in OLD_TO_NEW]
    while len(set(codes)) != len(codes):
        codes = [secrets.token_urlsafe(24) for _ in OLD_TO_NEW]
    codes_by_name = _codes_by_name(list(OLD_TO_NEW.values()), codes)
    new_rows = [(name, codes_by_name[name]) for name in OLD_TO_NEW.values()]
    created_file = False

    try:
        with psycopg.connect(target, connect_timeout=15, application_name="crisissync-camp-update") as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database(), current_user, current_setting('transaction_read_only')")
                database, role, read_only = cur.fetchone()
                if (database, role, read_only) != ("neondb", "neondb_owner", "off"):
                    raise RuntimeError("Connected database, role, or write mode did not match the verified target.")
                if conn.pgconn.ssl_in_use is not True:
                    raise RuntimeError("TLS verification failed.")
                revision = cur.execute("SELECT version_num FROM public.alembic_version").fetchone()[0]
                if revision != EXPECTED_REVISION:
                    raise RuntimeError("Alembic version mismatch; refusing update.")

                rows = cur.execute(
                    "SELECT id, name, location, access_code_hash FROM public.camps ORDER BY id FOR UPDATE"
                ).fetchall()
                if len(rows) != 5 or {row[1] for row in rows} != set(OLD_TO_NEW):
                    raise RuntimeError("Camp set differs from the approved five-row mapping; refusing update.")
                before_counts = _counts(cur)
                if before_counts != EXPECTED_COUNTS:
                    raise RuntimeError("Pre-update table counts differ from the verified synthetic dataset.")

                ids_before = [row[0] for row in rows]
                locations_before = {row[0]: row[2] for row in rows}
                relationships_before = _camp_relationships(cur, ids_before)
                for row in rows:
                    new_name = OLD_TO_NEW[row[1]]
                    code = codes_by_name[new_name]
                    digest = hash_secret(code)
                    changed = cur.execute(
                        "UPDATE public.camps SET name=%s, access_code_hash=%s WHERE id=%s AND name=%s",
                        (new_name, digest, row[0], row[1]),
                    ).rowcount
                    if changed != 1:
                        raise RuntimeError("Camp row changed concurrently; refusing partial update.")
                    if not verify_secret(code, digest):
                        raise RuntimeError("Generated access-code hash did not verify.")

                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
                after_rows = cur.execute(
                    "SELECT id, name, location, access_code_hash FROM public.camps ORDER BY id"
                ).fetchall()
                after_counts = _counts(cur)
                relationships_after = _camp_relationships(cur, ids_before)
                locations_after = {row[0]: row[2] for row in after_rows}
                if ([row[0] for row in after_rows] != ids_before
                        or locations_after != locations_before
                        or after_counts != before_counts
                        or relationships_after != relationships_before
                        or {row[1] for row in after_rows} != set(OLD_TO_NEW.values())):
                    raise RuntimeError("Post-update identity, counts, or relationship verification failed.")

                _write_codes(output_path, new_rows)
                created_file = True
            # psycopg commits on successful context exit.
    except Exception:
        if created_file:
            output_path.unlink(missing_ok=True)
        raise

    print("camp update committed; target=Neon Frankfurt neondb; tls=True; alembic=0002_phase7_idempotency")
    print(f"verified IDs preserved={len(ids_before)}; counts_before={before_counts}; counts_after={after_counts}")
    print(f"new access codes saved locally to {output_path}; values were not printed")
    return {"before": before_counts, "after": after_counts, "camp_ids": ids_before, "codes_file": str(output_path)}


def main() -> None:
    raw = os.environ.get("DATABASE_URL")
    if not raw:
        raise SystemExit("Set DATABASE_URL for the verified direct Neon connection in this process.")
    update(raw)


if __name__ == "__main__":
    main()
