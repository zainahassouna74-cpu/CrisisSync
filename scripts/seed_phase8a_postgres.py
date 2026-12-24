"""Idempotent synthetic seed for an already migrated Neon PostgreSQL database.

Creates no schema objects and never copies data from local databases.
"""
from __future__ import annotations

import os
import random
import secrets
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

# backend.database constructs an engine during import. Force SQLAlchemy's
# installed psycopg 3 driver before importing backend modules.
_configured_url = os.environ.get("DATABASE_URL", "")
if _configured_url.startswith("postgres://"):
    os.environ["DATABASE_URL"] = _configured_url.replace("postgres://", "postgresql+psycopg://", 1)
elif _configured_url.startswith("postgresql://"):
    os.environ["DATABASE_URL"] = _configured_url.replace("postgresql://", "postgresql+psycopg://", 1)

from backend.main import priority
from backend.models import (
    Camp,
    CoordinationIncidentLink,
    HumanitarianOrganization,
    IdempotencyRequest,
    Incident,
    IncidentHistory,
    OrganizationCampAuthorization,
    OrganizationSpecialty,
    OrganizationUser,
    User,
)
from backend.security import hash_secret


SEED = 20261222
MARK = "CS8C5"
EXPECTED_REVISION = "0002_phase7_idempotency"
EXPECTED_REGION = "eu-central-1.aws.neon.tech"
STATUS_COUNTS = {
    "Submitted": 25,
    "Verified": 20,
    "Assigned": 25,
    "In Progress": 25,
    "Resolved": 20,
    "Closed": 20,
    "Rejected": 15,
}
CATEGORIES = ["Flooding", "Sewage", "Waste", "Shelter", "Other"]
CAMPS = [
    ("مخيم جباليا — JAB-01", "جباليا"),
    ("مخيم الشاطئ — BCH-02", "الشاطئ"),
    ("مخيم النصيرات — NUS-03", "النصيرات"),
    ("مخيم خان يونس — KNY-04", "خان يونس"),
    ("مخيم رفح — RAF-05", "رفح"),
]
ORG_NAMES = [
    "مؤسسة المياه التجريبية",
    "مؤسسة الصرف الصحي التجريبية",
    "مؤسسة المأوى التجريبية",
    "مؤسسة النظافة التجريبية",
    "مؤسسة الاستجابة التجريبية",
]
SCENARIOS = {
    "Flooding": [
        ("تجمع مياه قرب الممر المشترك", "تجمعت مياه الأمطار قرب الممر وتحتاج إلى تصريف."),
        ("تسرب مياه في القطاع الشمالي", "يوجد تسرب يهدد أرضية عدد من المآوي التجريبية."),
        ("انسداد مصرف مياه", "المصرف مسدود بالأتربة وقد يرفع منسوب المياه."),
    ],
    "Sewage": [
        ("طفح صرف قرب مرافق مشتركة", "طفح في خط صرف تجريبي يحتاج إلى صيانة."),
        ("كسر أنبوب صرف فرعي", "أنبوب فرعي مكسور قرب ممر الخدمات التجريبي."),
        ("انسداد غرفة تفتيش", "غرفة تفتيش تجريبية ممتلئة وتحتاج إلى متابعة."),
    ],
    "Waste": [
        ("تراكم نفايات عند نقطة تجميع", "تراكمت نفايات تجريبية عند نقطة التجميع."),
        ("امتلاء حاويات مشتركة", "الحاويات ممتلئة وتحتاج إلى نقل ضمن الجدول."),
        ("نفايات متناثرة قرب السياج", "تناثرت نفايات تجريبية قرب منطقة مشتركة."),
    ],
    "Shelter": [
        ("تلف غطاء مأوى تجريبي", "غطاء المأوى بحاجة إلى تثبيت قبل تغير الطقس."),
        ("ارتخاء أوتاد مأوى", "الأوتاد بحاجة إلى تثبيت لتقليل خطر الانهيار."),
        ("فتحة في جدار مأوى", "توجد فتحة تحتاج إلى إصلاح في مأوى تجريبي."),
    ],
    "Other": [
        ("عائق في ممر الوصول", "عائق تجريبي يقلل سهولة المرور في الممر."),
        ("انقطاع إنارة ممر", "إنارة الممر التجريبي لا تعمل وتحتاج إلى فحص."),
        ("مرفق مشترك يحتاج إلى فحص", "رُصد خلل تشغيلي تجريبي في مرفق مشترك."),
    ],
}


def seed_title(index: int) -> str:
    title, _ = SCENARIOS[CATEGORIES[(index - 1) % len(CATEGORIES)]][(index - 1) % 3]
    return f"[{MARK}-{index:03d}] {title}"


def local_codes_path():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise RuntimeError("LOCALAPPDATA is unavailable; refusing to discard generated camp access codes.")
    directory = Path(local_app_data) / "CrisisSync"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "camp_access_codes.txt"


def save_camp_codes(path, camps, access_codes):
    content = "CrisisSync Enhanced — camp access codes\nKeep this local and private.\n\n"
    content += "\n".join(f"{camp_name}\n{camp_name.rsplit('—', 1)[-1].strip()} access code: {code}"
                        for (camp_name, _), code in zip(camps, access_codes))
    created = False
    try:
        with path.open("x", encoding="utf-8", newline="\n") as file:
            created = True
            file.write(content + "\n")
            file.flush()
            os.fsync(file.fileno())
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except Exception:
        if created:
            path.unlink(missing_ok=True)
        raise


def verify_target(raw: str) -> tuple[str, object]:
    url = make_url(raw)
    host = url.host or ""
    if (url.get_backend_name() != "postgresql" or not host.endswith(EXPECTED_REGION)
            or "pooler" in host or url.database != "neondb" or url.username != "neondb_owner"):
        raise RuntimeError("Seed target mismatch. Expected direct Frankfurt Neon neondb/neondb_owner.")
    if url.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
        raise RuntimeError("Seed target must require TLS.")
    sa_url = url.set(drivername="postgresql+psycopg")

    with psycopg.connect(raw, connect_timeout=12, application_name="crisissync-seed-preflight") as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT current_database(), current_user, current_schema(), current_setting('transaction_read_only')")
            database, role, schema, read_only = cur.fetchone()
            if (database, role, read_only) != ("neondb", "neondb_owner", "on"):
                raise RuntimeError("Connected database, role, or read-only preflight did not match.")
            if conn.pgconn.ssl_in_use is not True:
                raise RuntimeError("TLS verification failed.")
            cur.execute("SELECT version_num FROM public.alembic_version")
            revisions = [row[0] for row in cur.fetchall()]
            if revisions != [EXPECTED_REVISION]:
                raise RuntimeError("Database is not at the approved Alembic head.")
            cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
            table_count = cur.fetchone()[0]
            if table_count != 16:
                raise RuntimeError("Unexpected migrated schema table count. Refusing seed.")
            print(f"preflight target=Neon direct region=Frankfurt database={database} role={role} tls=True alembic={revisions} tables={table_count}", flush=True)
    # SQLAlchemy URL.__str__ masks the password as "***". Render explicitly
    # with the credential intact for the in-process engine only.
    return sa_url.render_as_string(hide_password=False), url


def existing_seed_state(db):
    camp_names = [name for name, _ in CAMPS]
    org_codes = [f"{MARK}-ORG-{i}" for i in range(1, 6)]
    incident_titles = [seed_title(i) for i in range(1, 151)]
    camp_count = db.query(Camp).filter(Camp.name.in_(camp_names)).count()
    org_count = db.query(HumanitarianOrganization).filter(HumanitarianOrganization.code.in_(org_codes)).count()
    incident_count = db.query(Incident).filter(Incident.title.in_(incident_titles)).count()
    user_count = db.query(User).filter(User.username.like("seed8c5_%")).count()
    return camp_count, org_count, incident_count, user_count


def verify_seed(db) -> dict[str, int]:
    camp_names = [name for name, _ in CAMPS]
    org_codes = [f"{MARK}-ORG-{i}" for i in range(1, 6)]
    incident_titles = [seed_title(i) for i in range(1, 151)]
    camps = db.query(Camp).filter(Camp.name.in_(camp_names)).all()
    orgs = db.query(HumanitarianOrganization).filter(HumanitarianOrganization.code.in_(org_codes)).all()
    incidents = db.query(Incident).filter(Incident.title.in_(incident_titles)).all()
    users = db.query(User).filter(User.username.like("seed8c5_%")).all()
    histories = db.query(IncidentHistory).join(Incident).filter(Incident.title.in_(incident_titles)).all()
    links = db.query(CoordinationIncidentLink).join(Incident, Incident.id == CoordinationIncidentLink.incident_id).filter(Incident.title.in_(incident_titles)).count()
    memberships = db.query(OrganizationUser).filter(OrganizationUser.organization_id.in_([o.id for o in orgs])).count()
    camp_auth = db.query(OrganizationCampAuthorization).filter(OrganizationCampAuthorization.organization_id.in_([o.id for o in orgs])).count()
    specialties = db.query(OrganizationSpecialty).filter(OrganizationSpecialty.organization_id.in_([o.id for o in orgs])).count()
    status_counts = {status: sum(i.status == status for i in incidents) for status in STATUS_COUNTS}
    if (len(camps) != 5 or len(orgs) != 5 or len(incidents) != 150 or len(users) != 20
            or db.query(Camp).count() != 5 or db.query(HumanitarianOrganization).count() != 5
            or db.query(Incident).count() != 150 or db.query(User).count() != 20):
        raise RuntimeError("Seed count verification failed.")
    if status_counts != STATUS_COUNTS or links != 150 or memberships != 5 or camp_auth != 10 or specialties != 25:
        raise RuntimeError("Seed relationship/status verification failed.")
    camp_by_id = {camp.id: camp for camp in camps}
    user_by_id = {user.id: user for user in users}
    if any(i.camp_id not in camp_by_id for i in incidents):
        raise RuntimeError("Incident camp relationship verification failed.")
    for item in incidents:
        camp_items = [incident for incident in incidents if incident.camp_id == item.camp_id]
        if len(camp_items) != 30 or sum(incident.category == item.category for incident in camp_items) != 6:
            raise RuntimeError("Synthetic category distribution verification failed.")
        calculated_score, calculated_priority = priority(item)
        if (round(item.priority_score, 2), item.suggested_priority) != (round(calculated_score, 2), calculated_priority):
            raise RuntimeError("Priority calculation verification failed.")
        item_history = sorted((event for event in histories if event.incident_id == item.id),
                              key=lambda event: event.changed_at)
        if not item_history or item_history[0].old_status is not None or item_history[0].new_status != "Submitted" or item_history[-1].new_status != item.status:
            raise RuntimeError("Incident history endpoint verification failed.")
        for previous, current in zip(item_history, item_history[1:]):
            if current.old_status != previous.new_status or current.changed_at < previous.changed_at:
                raise RuntimeError("Incident history transition verification failed.")
        if item.status in {"Assigned", "In Progress", "Resolved", "Closed"}:
            assigned = user_by_id.get(item.assigned_to)
            if not assigned or assigned.role != "team" or assigned.camp_id != item.camp_id:
                raise RuntimeError("Team assignment relationship verification failed.")
    immediate_total = sum(item.immediate_danger for item in incidents)
    immediate_camps = {camp.id for camp in camps if any(i.immediate_danger and i.camp_id == camp.id for i in incidents)}
    if immediate_total != 30 or len(immediate_camps) != 5 or any(sum(i.immediate_danger for i in incidents if i.camp_id == camp.id) != 6 for camp in camps):
        raise RuntimeError("Immediate-danger distribution verification failed.")
    return {
        "camps": len(camps), "organizations": len(orgs), "users": len(users),
        "coordinators": sum(u.role == "coordinator" for u in users),
        "response_teams": sum(u.role == "team" for u in users),
        "organization_users": sum(u.role == "humanitarian_org" for u in users),
        "incidents": len(incidents), "incident_history": len(histories),
        "coordination_links": links, "organization_memberships": memberships,
        "organization_camp_authorizations": camp_auth, "organization_specialties": specialties,
        "immediate_danger_incidents": immediate_total, "camps_with_immediate_danger": len(immediate_camps),
    }


def main() -> None:
    configured_url = os.getenv("DATABASE_URL")
    if not configured_url:
        raise SystemExit("Set DATABASE_URL from the private Direct Neon clipboard in the current terminal.")
    if os.getenv("ALLOW_PHASE8A_SEED") != "1":
        raise SystemExit("Set ALLOW_PHASE8A_SEED=1 for the explicitly approved Neon seed.")
    configured = make_url(configured_url)
    raw = configured.set(drivername="postgresql").render_as_string(hide_password=False)
    sa_url, _parsed = verify_target(raw)
    engine = create_engine(sa_url, pool_pre_ping=True)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    codes_path = None
    created_codes_file = False
    try:
        with Session() as db:
            state = existing_seed_state(db)
            if state == (5, 5, 150, 20):
                report = verify_seed(db)
                print(f"seed already present; no rows added; verified={report}", flush=True)
                return
            existing_rows = sum(db.query(model).count() for model in (
                Camp, HumanitarianOrganization, Incident, User, IncidentHistory,
                CoordinationIncidentLink, OrganizationUser, OrganizationCampAuthorization,
                OrganizationSpecialty, IdempotencyRequest,
            ))
            if any(state) or existing_rows:
                raise RuntimeError(f"Non-empty or partial seed state {state}; refusing to add duplicate or mix datasets.")

            codes_path = local_codes_path()
            if codes_path.exists():
                raise RuntimeError("Local camp access-code file already exists; refusing to overwrite it.")

            rng = random.Random(SEED)
            base_time = datetime(2026, 12, 10, 8, 0, 0)
            access_codes = [secrets.token_urlsafe(24) for _ in CAMPS]
            while len(set(access_codes)) != len(access_codes):
                access_codes = [secrets.token_urlsafe(24) for _ in CAMPS]
            camp_rows = [Camp(name=name, location=location,
                              access_code_hash=hash_secret(code))
                         for (name, location), code in zip(CAMPS, access_codes)]
            db.add_all(camp_rows)
            db.flush()
            coordinators = {}
            teams_by_camp = {}
            users = []
            for index, camp in enumerate(camp_rows, 1):
                coordinator = User(username=f"seed8c5_coord_{index}", password_hash=hash_secret(secrets.token_urlsafe(32)), role="coordinator", camp_id=camp.id)
                db.add(coordinator)
                db.flush()
                coordinators[camp.id] = coordinator
                teams = []
                for team_index in (1, 2):
                    team = User(username=f"seed8c5_team_{index}_{team_index}", password_hash=hash_secret(secrets.token_urlsafe(32)), role="team", camp_id=camp.id)
                    db.add(team)
                    db.flush()
                    teams.append(team)
                teams_by_camp[camp.id] = teams
                users.extend([coordinator, *teams])

            organizations = []
            org_camp_map = {1: (1, 2), 2: (2, 3), 3: (3, 4), 4: (4, 5), 5: (1, 5)}
            for index, name in enumerate(ORG_NAMES, 1):
                org = HumanitarianOrganization(name=f"{name} | {MARK}", code=f"{MARK}-ORG-{index}", active=True)
                db.add(org)
                db.flush()
                organizations.append(org)
                org_user = User(username=f"seed8c5_org_{index}", password_hash=hash_secret(secrets.token_urlsafe(32)), role="humanitarian_org", camp_id=None)
                db.add(org_user)
                db.flush()
                users.append(org_user)
                db.add(OrganizationUser(user_id=org_user.id, organization_id=org.id, membership_role="org_admin", active=True))
                for camp_number in org_camp_map[index]:
                    db.add(OrganizationCampAuthorization(organization_id=org.id, camp_id=camp_rows[camp_number - 1].id))
                for category in CATEGORIES:
                    db.add(OrganizationSpecialty(organization_id=org.id, category=category))

            statuses = [status for status, count in STATUS_COUNTS.items() for _ in range(count)]
            rng.shuffle(statuses)
            for index, status in enumerate(statuses, 1):
                camp = camp_rows[(index - 1) % 5]
                round_index, camp_index = divmod(index - 1, 5)
                category = CATEGORIES[(round_index + camp_index) % 5]
                title, description = rng.choice(SCENARIOS[category])
                factors = [rng.randint(1, 5) for _ in range(5)]
                danger = round_index % 5 == camp_index
                if danger and round_index // 5 % 3 == 0:
                    factors = [1, 1, 2, 1, 1]
                item = Incident(
                    tracking_id=secrets.token_urlsafe(24), title=seed_title(index),
                    description=f"{description} هذا بلاغ اصطناعي رقم {index}.", category=category,
                    camp_id=camp.id, severity=factors[0], urgency=factors[1], impact=factors[2],
                    vulnerability=factors[3], escalation_risk=factors[4], immediate_danger=danger,
                    priority_score=0, suggested_priority="Low", approved_priority=None,
                    status="Submitted", assigned_to=None,
                    created_at=base_time + timedelta(hours=index * 2, minutes=rng.randint(0, 50)),
                )
                item.priority_score, item.suggested_priority = priority(item)
                db.add(item)
                db.flush()
                coordinator = coordinators[camp.id]
                team = rng.choice(teams_by_camp[camp.id])
                t = item.created_at
                transitions = [(None, "Submitted", None, "تم تسجيل البلاغ الاصطناعي", t)]
                if status == "Rejected":
                    if index % 2:
                        t += timedelta(minutes=rng.randint(15, 60))
                        transitions.append(("Submitted", "Rejected", coordinator.id, "تم الرفض بعد مراجعة تجريبية", t))
                    else:
                        t += timedelta(minutes=rng.randint(15, 60))
                        transitions.append(("Submitted", "Verified", coordinator.id, "تم التحقق التجريبي", t))
                        t += timedelta(minutes=rng.randint(15, 60))
                        transitions.append(("Verified", "Rejected", coordinator.id, "تم الرفض بعد مراجعة تجريبية", t))
                elif status != "Submitted":
                    t += timedelta(minutes=rng.randint(15, 90))
                    if danger and round_index < 5:
                        item.approved_priority = "Low"
                        reason = "تم اعتماد أولوية تشغيلية أقل بعد مراجعة المنسق مع بقاء الخطر الفوري ظاهرًا"
                    else:
                        item.approved_priority = item.suggested_priority
                        reason = "تم اعتماد الأولوية المقترحة بعد المراجعة"
                    transitions.append(("Submitted", "Verified", coordinator.id, reason, t))
                    if status in {"Assigned", "In Progress", "Resolved", "Closed"}:
                        t += timedelta(minutes=rng.randint(15, 120))
                        item.assigned_to = team.id
                        transitions.append(("Verified", "Assigned", coordinator.id, "تم التكليف التجريبي للفريق", t))
                    if status in {"In Progress", "Resolved", "Closed"}:
                        t += timedelta(minutes=rng.randint(30, 180))
                        transitions.append(("Assigned", "In Progress", team.id, "بدأ الفريق المعالجة التجريبية", t))
                    if status in {"Resolved", "Closed"}:
                        t += timedelta(minutes=rng.randint(45, 240))
                        transitions.append(("In Progress", "Resolved", team.id, "اكتملت المعالجة التجريبية", t))
                    if status == "Closed":
                        t += timedelta(minutes=rng.randint(20, 120))
                        transitions.append(("Resolved", "Closed", coordinator.id, "أكد المنسق الإغلاق التجريبي", t))
                item.status = status
                item.updated_at = t
                for old_status, new_status, actor, note, changed_at in transitions:
                    db.add(IncidentHistory(incident_id=item.id, changed_by=actor, old_status=old_status,
                                           new_status=new_status, notes=note, changed_at=changed_at))
                db.add(CoordinationIncidentLink(incident_id=item.id, coordination_id=f"{MARK}-INC-{index:03d}"))

            db.flush()
            report = verify_seed(db)
            save_camp_codes(codes_path, CAMPS, access_codes)
            created_codes_file = True
            db.commit()
        print(f"synthetic seed committed; verified={report}; camp codes saved locally to {codes_path}; values were not printed", flush=True)
    except Exception:
        if created_codes_file and codes_path and codes_path.exists():
            codes_path.unlink(missing_ok=True)
        raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
