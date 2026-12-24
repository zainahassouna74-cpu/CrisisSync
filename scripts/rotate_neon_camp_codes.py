"""Rotate all five public demo camp codes on the verified Neon database.

Raw replacements are written only to the current user's AppData code file.
The script never prints code values, and refuses any target/schema mismatch.
"""
from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from backend.security import hash_secret, verify_secret


REGION = "eu-central-1.aws.neon.tech"
REVISION = "0002_phase7_idempotency"
CAMPS = {
    "مخيم الشاطئ — BCH-02": "BCH-02",
    "مخيم النصيرات — NUS-03": "NUS-03",
    "مخيم خان يونس — KNY-04": "KNY-04",
    "مخيم جباليا — JAB-01": "JAB-01",
    "مخيم رفح — RAF-05": "RAF-05",
}
TABLES = (
    "camps", "incidents", "incident_history", "users", "humanitarian_orgs",
    "coordination_incident_links", "organization_users",
    "organization_camp_authorizations", "organization_specialties",
)


def _target(raw: str) -> str:
    url = make_url(raw)
    host = url.host or ""
    if (url.get_backend_name() != "postgresql" or not host.endswith(REGION)
            or "pooler" in host or url.database != "neondb" or url.username != "neondb_owner"):
        raise RuntimeError("Target mismatch; expected direct Frankfurt Neon neondb/neondb_owner.")
    if url.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
        raise RuntimeError("Neon TLS is required.")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def _codes_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise RuntimeError("LOCALAPPDATA is unavailable; refusing to write access codes.")
    path = Path(local) / "CrisisSync" / "camp_access_codes.txt"
    if not path.is_file():
        raise RuntimeError("Expected local access-code file is missing.")
    return path


def _parse_codes(text: str) -> dict[str, tuple[str, str]]:
    rows: dict[str, tuple[str, str]] = {}
    current: str | None = None
    pending: tuple[str, str] | None = None
    for line in text.splitlines():
        if line.startswith("مخيم "):
            current = line
        elif " access code:" in line:
            identifier, code = line.split(" access code:", 1)
            if code.strip():
                rows[identifier] = (current or "", code.strip())
            else:
                pending = (identifier, current or "")
        elif pending and line.strip():
            rows[pending[0]] = (pending[1], line.strip())
            pending = None
    if (set(rows) != set(CAMPS.values()) or len(rows) != 5
            or len({code for _, code in rows.values()}) != 5):
        raise RuntimeError("Local access-code file structure is not the expected five unique entries.")
    return rows


def _counts(cur) -> dict[str, int]:
    return {table: cur.execute(f"SELECT count(*) FROM public.{table}").fetchone()[0]
            for table in TABLES}


def _write_replacement(path: Path, rows: list[tuple[str, str, str]]) -> None:
    content = "CrisisSync Enhanced — camp access codes\nKeep this local and private.\n\n"
    content += "\n".join(f"{name}\n{identifier} access code:\n{code}"
                       for name, identifier, code in rows)
    content += "\n"
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=path.parent, prefix=".camp-codes-",
                                         delete=False) as file:
            temp_name = file.name
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, path)
    except Exception:
        if temp_name:
            Path(temp_name).unlink(missing_ok=True)
        raise


def rotate(raw_url: str) -> dict[str, object]:
    target = _target(raw_url)
    path = _codes_path()
    old_file = path.read_bytes()
    old_codes = _parse_codes(old_file.decode("utf-8"))
    generated = {identifier: secrets.token_urlsafe(24) for identifier in CAMPS.values()}
    if len(set(generated.values())) != 5:
        raise RuntimeError("Generated camp access codes were not unique.")
    new_rows = [(name, identifier, generated[identifier])
                for name, identifier in CAMPS.items()]
    file_replaced = False
    try:
        with psycopg.connect(target, connect_timeout=15,
                             application_name="crisissync-camp-code-rotation") as conn:
            with conn.cursor() as cur:
                target_row = cur.execute(
                    "SELECT current_database(), current_user, current_setting('transaction_read_only')"
                ).fetchone()
                if target_row != ("neondb", "neondb_owner", "off"):
                    raise RuntimeError("Connected database, role, or write mode did not match the expected target.")
                if conn.pgconn.ssl_in_use is not True:
                    raise RuntimeError("TLS verification failed.")
                revision = cur.execute("SELECT version_num FROM public.alembic_version").fetchone()[0]
                if revision != REVISION:
                    raise RuntimeError("Alembic revision mismatch; refusing rotation.")

                camps = cur.execute(
                    "SELECT id, name, access_code_hash FROM public.camps ORDER BY id FOR UPDATE"
                ).fetchall()
                if len(camps) != 5 or {name for _, name, _ in camps} != set(CAMPS):
                    raise RuntimeError("Camp set differs from the approved five camps.")
                by_name = {name: (camp_id, digest) for camp_id, name, digest in camps}
                for name, identifier in CAMPS.items():
                    old_name, old_code = old_codes[identifier]
                    if old_name != name or not verify_secret(old_code, by_name[name][1]):
                        raise RuntimeError("Local code file does not match the current Neon camp hashes.")

                before = _counts(cur)
                ids_before = [camp_id for camp_id, _, _ in camps]
                for name, identifier in CAMPS.items():
                    camp_id = by_name[name][0]
                    updated = cur.execute(
                        "UPDATE public.camps SET access_code_hash=%s WHERE id=%s AND name=%s",
                        (hash_secret(generated[identifier]), camp_id, name),
                    ).rowcount
                    if updated != 1:
                        raise RuntimeError("Camp row changed concurrently; refusing rotation.")

                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
                after_camps = cur.execute(
                    "SELECT id, name, access_code_hash FROM public.camps ORDER BY id"
                ).fetchall()
                after = _counts(cur)
                if ([camp_id for camp_id, _, _ in after_camps] != ids_before
                        or {name for _, name, _ in after_camps} != set(CAMPS)
                        or after != before):
                    raise RuntimeError("Post-rotation identity or count verification failed.")
                for _, name, digest in after_camps:
                    identifier = CAMPS[name]
                    if not verify_secret(generated[identifier], digest):
                        raise RuntimeError("A generated code hash did not verify.")

                _write_replacement(path, new_rows)
                file_replaced = True
            # psycopg commits on successful context exit.
    except Exception:
        if file_replaced:
            # Best effort restoration if commit itself fails; the DB transaction
            # rolls back automatically on context failure.
            with tempfile.NamedTemporaryFile("wb", dir=path.parent,
                                             prefix=".camp-codes-restore-",
                                             delete=False) as file:
                restore_name = file.name
                file.write(old_file)
                file.flush()
                os.fsync(file.fileno())
            os.replace(restore_name, path)
        raise

    print("camp access codes rotated on Neon Frankfurt; tls=True; alembic=0002_phase7_idempotency")
    print(f"verified camps=5; table_counts_preserved={before == after}; access-code values suppressed")
    print(f"new access codes saved locally to {path}")
    return {"before": before, "after": after, "codes_file": str(path)}


def main() -> None:
    raw = os.environ.get("DATABASE_URL")
    if not raw:
        raise SystemExit("Set DATABASE_URL for the verified direct Neon connection in this process.")
    rotate(raw)


if __name__ == "__main__":
    main()
