"""Read-only Neon target and Alembic state check with a masked local prompt.

The connection string is entered into a Tkinter password field, used only in
memory, and never printed or persisted. This script does not run migrations.
"""
from __future__ import annotations

import sys
import os
import argparse
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

import psycopg
from psycopg.conninfo import conninfo_to_dict


EXPECTED_DATABASE = "neondb"
EXPECTED_ROLE = "neondb_owner"
EXPECTED_REVISION = "0002_phase7_idempotency"
PHASE9_REVISION = "0003_phase9_intelligence"
EXPECTED_REGION_HOST = "eu-central-1.aws.neon.tech"


class VerificationError(RuntimeError):
    def __init__(self, stage: str, diagnostics: dict[str, object]):
        super().__init__(stage)
        self.stage = stage
        self.diagnostics = diagnostics


def prompt_connection_string() -> str | None:
    root = tk.Tk()
    root.title("CrisisSync · تحقق Neon للقراءة فقط")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    result: list[str | None] = [None]
    tk.Label(root, text="الصق اتصال Neon المباشر هنا\nلن يُحفظ أو يُعرض في الطرفية.",
             justify="right", padx=18, pady=12).pack(fill="x")
    entry = tk.Entry(root, show="•", width=76)
    entry.pack(padx=18, pady=6)
    status = tk.Label(root, text="غير فارغ: لا  |  بادئة PostgreSQL صالحة: لا",
                      justify="right", padx=18)
    status.pack(fill="x")
    entry.focus_set()

    def input_state(_event=None):
        value = entry.get().strip()
        nonempty = bool(value)
        valid_prefix = value.lower().startswith(("postgresql://", "postgres://"))
        status.config(text=(f"غير فارغ: {'نعم' if nonempty else 'لا'}  |  "
                            f"بادئة PostgreSQL صالحة: {'نعم' if valid_prefix else 'لا'}"))
        return nonempty and valid_prefix

    def paste_clipboard():
        try:
            value = root.clipboard_get().strip()
        except tk.TclError:
            value = ""
        entry.delete(0, tk.END)
        if value:
            entry.insert(0, value)
        input_state()
        entry.icursor(tk.END)

    def accept(_event=None):
        value = entry.get().strip()
        if input_state():
            result[0] = value
            root.destroy()

    def cancel(_event=None):
        root.destroy()

    buttons = tk.Frame(root, padx=18, pady=12)
    buttons.pack(fill="x")
    tk.Button(buttons, text="لصق من الحافظة", command=paste_clipboard).pack(side="right", padx=4)
    tk.Button(buttons, text="تحقق للقراءة فقط", command=accept).pack(side="right")
    tk.Button(buttons, text="إلغاء", command=cancel).pack(side="left")
    entry.bind("<KeyRelease>", input_state)
    entry.bind("<<Paste>>", lambda _event: root.after_idle(input_state))
    entry.bind("<Return>", accept)
    root.bind("<Escape>", cancel)
    root.protocol("WM_DELETE_WINDOW", cancel)
    root.mainloop()
    return result[0]


def inspect_database(conn, host: str, sslmode: str) -> dict[str, object]:
    """Inspect a connected database. Safe to exercise with mock cursors."""
    with conn.cursor() as cur:
        stage = "session_identity_read_only"
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SELECT current_database(), current_user, current_schema(), current_setting('transaction_read_only'), version()")
        db, user, schema, read_only, server_version = cur.fetchone()
        identity_checks = {
            "database_matches_expected": db == EXPECTED_DATABASE,
            "role_matches_expected": user == EXPECTED_ROLE,
            "transaction_read_only_on": read_only == "on",
        }
        if not all(identity_checks.values()):
            raise VerificationError(stage, identity_checks)
        stage = "tls_negotiation"
        try:
            pgconn_tls = conn.pgconn.ssl_in_use
            pgconn_tls_available = isinstance(pgconn_tls, bool)
        except Exception:
            pgconn_tls = None
            pgconn_tls_available = False
        cur.execute("SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
        ssl_row = cur.fetchone()
        stats_tls_available = bool(ssl_row is not None and isinstance(ssl_row[0], bool))
        stats_tls = ssl_row[0] if stats_tls_available else None
        if pgconn_tls_available and stats_tls_available and pgconn_tls != stats_tls:
            # libpq reports the negotiated transport for this exact connection.
            # Keep the disagreement visible as a metadata discrepancy.
            tls_source = "psycopg_pgconn"
        elif pgconn_tls_available:
            tls_source = "psycopg_pgconn"
        elif stats_tls_available:
            tls_source = "pg_stat_ssl"
            pgconn_tls = stats_tls
        else:
            raise VerificationError(stage, {
                "pgconn_tls_metadata_available": pgconn_tls_available,
                "pg_stat_ssl_metadata_available": stats_tls_available,
                "tls_state": "unavailable",
                "sslmode_requires_tls": sslmode in {"require", "verify-ca", "verify-full"},
            })
        if pgconn_tls is not True:
            raise VerificationError(stage, {
                "pgconn_tls_metadata_available": pgconn_tls_available,
                "pgconn_tls_active": pgconn_tls if pgconn_tls_available else None,
                "pg_stat_ssl_metadata_available": stats_tls_available,
                "pg_stat_ssl_tls_active": stats_tls,
                "tls_state": "unencrypted" if pgconn_tls is False or stats_tls is False else "unavailable",
            })
        stage = "public_schema_inspection"
        cur.execute("""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            ORDER BY table_name
        """)
        tables = [row[0] for row in cur.fetchall()]
        versions = []
        stage = "alembic_revision_inspection"
        if "alembic_version" in tables:
            cur.execute("SELECT version_num FROM public.alembic_version")
            versions = [row[0] for row in cur.fetchall()]
        incident_count = None
        incident_columns = []
        if "incidents" in tables:
            cur.execute("SELECT count(*) FROM public.incidents")
            incident_count = cur.fetchone()[0]
            cur.execute("""
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'incidents'
                ORDER BY ordinal_position
            """)
            incident_columns = [row[0] for row in cur.fetchall()]
        camp_count = None
        if "camps" in tables:
            cur.execute("SELECT count(*) FROM public.camps")
            camp_count = cur.fetchone()[0]
        conn.rollback()
    return {
        "connectivity": "successful",
        "host": host,
        "database": db,
        "role": user,
        "schema": schema,
        "read_only": read_only,
        "sslmode": sslmode,
        "tls_active": True,
        "tls_source": tls_source,
        "pgconn_tls_active": pgconn_tls if pgconn_tls_available else None,
        "pg_stat_ssl_metadata_available": stats_tls_available,
        "pg_stat_ssl_tls_active": stats_tls,
        "pg_stat_ssl_agrees": (pgconn_tls == stats_tls) if pgconn_tls_available and stats_tls_available else None,
        "tls_version": ssl_row[1] if stats_tls_available else None,
        "server_version": server_version.splitlines()[0],
        "alembic_versions": versions,
        "migration_head_matches": versions == [EXPECTED_REVISION],
        "alembic_state": ("not_initialized" if "alembic_version" not in tables else
                          "at_expected_head" if versions == [EXPECTED_REVISION] else "revision_mismatch"),
        "public_tables": tables,
        "public_table_count": len(tables),
        "schema_state": "empty" if not tables else "present",
        "incident_count": incident_count,
        "camp_count": camp_count,
        "incident_columns": incident_columns,
        "reference_code_present": "reference_code" in incident_columns,
        # Neon SQL does not identify the dashboard branch name. Confirm the
        # endpoint shown here belongs to production in the Neon console.
        "branch_confirmation_required_in_neon_console": True,
    }


def verify(raw: str) -> tuple[dict[str, object], psycopg.Connection]:
    params = conninfo_to_dict(raw)
    host = params.get("host", "")
    database = params.get("dbname", "")
    role = params.get("user", "")
    sslmode = params.get("sslmode", "")
    if not host.endswith(".neon.tech"):
        raise ValueError("المضيف ليس endpoint من Neon.")
    if "pooler" in host:
        raise ValueError("المضيف pooled. استخدم رابط Neon المباشر للترحيل والتحقق.")
    if not host.endswith(EXPECTED_REGION_HOST):
        raise ValueError("المضيف لا يشير إلى منطقة Frankfurt المتوقعة.")
    if database != EXPECTED_DATABASE or role != EXPECTED_ROLE:
        raise ValueError("اسم قاعدة البيانات أو الدور لا يطابق الهدف المتوقع.")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise ValueError("الاتصال لا يطلب TLS صراحةً.")

    conn = psycopg.connect(raw, connect_timeout=12, application_name="crisissync-readonly-audit")
    try:
        report = inspect_database(conn, host, sslmode)
        return report, conn
    except Exception:
        conn.close()
        raise


def apply_migrations(raw: str) -> None:
    """Run Alembic in this terminal process against the verified direct URL."""
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    root_text = str(root)
    if root_text not in sys.path:
        sys.path.insert(0, root_text)
    os.environ["PYTHONPATH"] = root_text + os.pathsep + os.environ.get("PYTHONPATH", "")
    config = Config(str(root / "alembic.ini"))
    prior = os.environ.get("ALEMBIC_DATABASE_URL")
    prior_cwd = Path.cwd()
    os.environ["ALEMBIC_DATABASE_URL"] = raw
    try:
        os.chdir(root)
        command.upgrade(config, "head")
    finally:
        os.chdir(prior_cwd)
        if prior is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = prior


def audit_migrated_schema(conn) -> dict[str, object]:
    from sqlalchemy import inspect
    from backend.models import Base

    inspector = inspect(conn)
    actual_tables = set(inspector.get_table_names(schema="public"))
    expected_tables = set(Base.metadata.tables)
    missing_tables = sorted(expected_tables - actual_tables)
    expected_fks = set()
    actual_fks = set()
    expected_indexes = set()
    actual_indexes = set()
    for name, table in Base.metadata.tables.items():
        for fk in table.foreign_key_constraints:
            expected_fks.add((name, tuple(element.parent.name for element in fk.elements),
                              fk.elements[0].column.table.name,
                              tuple(element.column.name for element in fk.elements)))
        for index in table.indexes:
            expected_indexes.add((name, index.name))
        if name not in actual_tables:
            continue
        for fk in inspector.get_foreign_keys(name, schema="public"):
            actual_fks.add((name, tuple(fk["constrained_columns"] or ()), fk["referred_table"],
                            tuple(fk["referred_columns"] or ())))
        for index in inspector.get_indexes(name, schema="public"):
            actual_indexes.add((name, index["name"]))
    missing_fks = sorted(expected_fks - actual_fks)
    missing_indexes = sorted(expected_indexes - actual_indexes)
    constraints = sum(len(inspector.get_check_constraints(name, schema="public"))
                      + len(inspector.get_unique_constraints(name, schema="public"))
                      + len(inspector.get_foreign_keys(name, schema="public"))
                      for name in actual_tables)
    return {
        "expected_table_count": len(expected_tables),
        "actual_table_count": len(actual_tables),
        "missing_tables": missing_tables,
        "expected_foreign_key_count": len(expected_fks),
        "actual_foreign_key_count": len(actual_fks),
        "missing_foreign_keys": len(missing_fks),
        "expected_index_count": len(expected_indexes),
        "actual_index_count": len(actual_indexes),
        "missing_indexes": len(missing_indexes),
        "constraint_count": constraints,
        "schema_matches_models": not missing_tables and not missing_fks and not missing_indexes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Neon preflight; migration requires --migrate.")
    parser.add_argument("--migrate", action="store_true",
                        help="run migration 0003 after verified preflight (use only after owner approval)")
    parser.add_argument("--backup-ref", help="documented Neon restore branch/point ID; required with --migrate")
    args = parser.parse_args(argv)
    if args.migrate and not args.backup_ref:
        parser.error("--migrate requires --backup-ref for the verified pre-migration restore point")
    raw = prompt_connection_string()
    if raw is None:
        print("أُلغي التحقق.")
        return 1
    held_connection = None
    try:
        print("[preflight] checking direct Neon target, read-only schema/data state, and negotiated TLS", flush=True)
        report, held_connection = verify(raw)
        print("[preflight] connectivity successful; target checks passed", flush=True)
        print(f"[preflight] database={report['database']} role={report['role']} "
              f"tls={report['tls_active']} source={report['tls_source']} "
              f"pg_stat_ssl={report['pg_stat_ssl_tls_active']} tables={report['public_table_count']} "
              f"alembic={report['alembic_versions']} camps={report['camp_count']} "
              f"incidents={report['incident_count']} reference_code={report['reference_code_present']}", flush=True)
        if not (report["connectivity"] == "successful" and report["tls_active"] is True
                and report["database"] == EXPECTED_DATABASE and report["role"] == EXPECTED_ROLE
                and report["schema_state"] == "present"
                and report["alembic_versions"] in ([EXPECTED_REVISION], [PHASE9_REVISION])):
            print("[preflight] STOP: target identity, TLS, schema, or revision is unexpected", flush=True)
            messagebox.showerror("توقف الفحص", "الهدف أو TLS أو revision لا يطابق القيم المتوقعة. راجع نتيجة الطرفية.")
            return 3

        if not args.migrate:
            print("[preflight] read-only check completed; no migration was run", flush=True)
            messagebox.showinfo(
                "فحص Neon للقراءة فقط",
                f"الاتصال وTLS: ناجحان\nRevision: {report['alembic_versions']}\n"
                f"المخيمات: {report['camp_count']}\nالبلاغات: {report['incident_count']}\n"
                f"reference_code: {'موجود' if report['reference_code_present'] else 'غير موجود'}\n"
                "لم تُكتب أي بيانات.",
            )
            return 0

        if report["alembic_versions"] == [PHASE9_REVISION]:
            print("[migration] revision 0003 is already present; no migration was run", flush=True)
            return 0
        if report["alembic_versions"] != [EXPECTED_REVISION]:
            print("[migration] STOP: expected exactly revision 0002 before migration", flush=True)
            return 4

        print("[migration] executing Alembic upgrade head on the verified direct endpoint", flush=True)
        apply_migrations(raw)
        raw = ""
        print("[migration] command completed; verifying schema and revision", flush=True)
        post = inspect_database(held_connection, report["host"], report["sslmode"])
        schema = audit_migrated_schema(held_connection)
        success = post["migration_head_matches"] and schema["schema_matches_models"]
        print(f"[verification] alembic={post['alembic_versions']} "
              f"tables={schema['actual_table_count']}/{schema['expected_table_count']} "
              f"foreign_keys={schema['actual_foreign_key_count']}/{schema['expected_foreign_key_count']} "
              f"indexes={schema['actual_index_count']}/{schema['expected_index_count']} "
              f"missing_tables={schema['missing_tables']} "
              f"missing_foreign_keys={schema['missing_foreign_keys']} "
              f"missing_indexes={schema['missing_indexes']}", flush=True)
        print("[seed] not run; existing data preserved", flush=True)
        messagebox.showinfo(
            "نتيجة Neon",
            f"الاتصال وTLS: ناجحان\nإصدار Alembic: {post['alembic_versions']}\n"
            f"الجداول: {schema['actual_table_count']}/{schema['expected_table_count']}\n"
            f"العلاقات الناقصة: {schema['missing_foreign_keys']}\n"
            f"الفهارس الناقصة: {schema['missing_indexes']}\n"
            f"تطابق المخطط: {'نعم' if success else 'لا'}\nلم تُزرع بيانات تجريبية.",
        )
        return 0 if success else 5
    except Exception as exc:
        if isinstance(exc, VerificationError):
            detail = ", ".join(f"{key}={value}" for key, value in exc.diagnostics.items())
            safe = f"stage={exc.stage}; {detail}"
        else:
            safe = f"stage=verification_or_alembic; error_type={type(exc).__name__}; detail={str(exc)[:500]}"
            for secret in (raw, conninfo_to_dict(raw).get("password", "") if raw else ""):
                if secret:
                    safe = safe.replace(secret, "[REDACTED]")
        print(f"[failed] {safe}", flush=True)
        messagebox.showerror("تعذر التحقق أو الترحيل", f"{safe}\nتم تنقيح بيانات الاتصال.")
        return 2
    finally:
        raw = ""
        if held_connection is not None:
            held_connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
