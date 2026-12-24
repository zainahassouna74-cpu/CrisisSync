"""Reproducible synthetic Arabic/English demo dataset generator (separate from crisissync.db)."""
import base64
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import random
import secrets
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from .database import Base
from .guard import is_production
from .main import priority
from .models import Camp, Incident, IncidentHistory, User
from .security import hash_secret

DEFAULT_DEMO_DB_URL = "sqlite:///./crisissync_demo_v2.db"

_CAMPS = [
    ("الشاطئ — BCH-02", "الشاطئ"),
    ("النصيرات — NUS-03", "النصيرات"),
    ("خان يونس — KNY-04", "خان يونس"),
    ("جباليا — JAB-01", "جباليا"),
    ("رفح — RAF-05", "رفح"),
]

_SCENARIOS = {
    "Flooding": [
        ("تجمع مياه الأمطار قرب الممر الرئيسي", "تجمعت مياه الأمطار بارتفاع يعيق حركة المشاة قرب الممر المشترك وتحتاج تصريفًا عاجلًا."),
        ("تسرب مياه في محيط الخيام الشمالية", "يوجد تسرب مياه مستمر يهدد أرضيات عدة خيام في المربع الشمالي."),
        ("انسداد مصرف المياه الشتوية", "المصرف الفرعي مسدود بالأتربة مما يسبب ارتفاع منسوب المياه عند هطول المطر."),
    ],
    "Sewage": [
        ("طفح صرف صحي قرب نقطة الغسيل", "طفح في خط الصرف الصحي المجاور لمنطقة الغسيل المشتركة ويسبب روائح ومخاطر صحية."),
        ("كسر في أنبوب الصرف الفرعي", "انكسر الأنبوب الواصل بين المرافق الصحية ويحتاج صيانة فورية."),
        ("انسداد غرفة التفتيش الرئيسية", "غرفة التفتيش ممتلئة وتفيض على الممر الجانبي في القطاع الغربي."),
    ],
    "Waste": [
        ("تراكم نفايات قرب نقطة التجميع", "تراكمت أكياس النفايات منذ يومين عند نقطة التجميع الرئيسية دون تفريغ."),
        ("امتلاء حاويات النفايات العضوية", "الحاويات ممتلئة بالكامل وتحتاج إلى نقل عاجل لتفادي تجمع الحشرات."),
        ("نفايات مبعثرة بمحاذاة السياج", "رياح قوية تسببت في تناثر النفايات قرب المنطقة المشتركة."),
    ],
    "Shelter": [
        ("تلف غطاء مأوى بسبب الرياح", "تمزق الغطاء العلوي لأحد المآوي ويحتاج تثبيتًا أو استبدالًا قبل المساء."),
        ("ارتخاء أوتاد خيمة عائلية", "الأوتاد الجانبية غير ثابتة في التربة الرملية وتشكل خطر انهيار جزئي."),
        ("تسرب هواء وبرد من جدار مأوى", "يوجد فتق في الجانب القماشي للمأوى يحتاج ترقيعًا عاجلًا."),
    ],
    "Other": [
        ("عائق يعرقل ممر الوصول المشترك", "وجود ركام خفيف يعيق مرور العربات اليدوية في الممر الشرقي."),
        ("انقطاع إنارة الممر الليلي", "كشاف الإنارة الشمسية في الساحة الوسطى لا يعمل منذ أمس."),
        ("حاجة لفحص نقطة توزيع المياه", "لوحظ ضعف في ضغط المياه عند الصنبور المشترك رقم 3 ويحتاج فحصًا."),
    ],
}

_STATUS_PLAN = (
    ["Submitted"] * 25
    + ["Verified"] * 20
    + ["Assigned"] * 25
    + ["In Progress"] * 25
    + ["Resolved"] * 20
    + ["Closed"] * 20
    + ["Rejected"] * 15
)  # 150 incidents total across all 7 statuses

_CATEGORIES = ["Flooding", "Sewage", "Waste", "Shelter", "Other"]
_PRIORITIES = ["Low", "Medium", "High", "Critical"]


def _assert_not_original_db(db_url: str):
    url = make_url(db_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        if Path(url.database).resolve() == Path("crisissync.db").resolve():
            raise RuntimeError("Refusing to write enhanced demo data into the original crisissync.db.")


def _make_tracking_id(rng: random.Random) -> str:
    return base64.urlsafe_b64encode(rng.randbytes(18)).decode("ascii").rstrip("=")


def seed_enhanced(target_url: str | None = None, seed_value: int = 20261222) -> dict:
    if is_production():
        raise RuntimeError("Demo seeding is disabled in production.")
    db_url = target_url or os.getenv("DEMO_DATABASE_URL") or DEFAULT_DEMO_DB_URL
    _assert_not_original_db(db_url)

    engine = create_engine(
        db_url,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False} if db_url.startswith("sqlite") else {},
    )
    if db_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _rec):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    Base.metadata.create_all(bind=engine)
    SessionFactory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    rng = random.Random(seed_value)
    base_time = datetime(2026, 12, 10, 8, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)
    with SessionFactory() as db:
        if db.query(Camp).first():
            return {"skipped": True, "camps": db.query(Camp).count(), "incidents": db.query(Incident).count()}

        camps = []
        coordinators = {}
        teams_by_camp = {}
        demo_password = os.getenv("DEMO_SEED_PASSWORD")
        if not demo_password or len(demo_password) < 12:
            raise RuntimeError("Set a unique DEMO_SEED_PASSWORD of at least 12 characters for local demo seeding.")
        staff_password_hash = hash_secret(demo_password)

        for idx, (name, location) in enumerate(_CAMPS, start=1):
            camp = Camp(name=name, location=location,
                        access_code_hash=hash_secret(secrets.token_urlsafe(24)))
            db.add(camp)
            db.flush()
            camps.append(camp)

            coord = User(username=f"coord_{idx}", password_hash=staff_password_hash, role="coordinator", camp_id=camp.id)
            db.add(coord)
            db.flush()
            coordinators[camp.id] = coord

            camp_teams = []
            for t_idx in (1, 2):
                team = User(username=f"team_{idx}_{t_idx}", password_hash=staff_password_hash, role="team", camp_id=camp.id)
                db.add(team)
                db.flush()
                camp_teams.append(team)
            teams_by_camp[camp.id] = camp_teams

        statuses = list(_STATUS_PLAN)
        rng.shuffle(statuses)

        history_count = 0
        for i in range(150):
            camp = camps[i % len(camps)]
            coord = coordinators[camp.id]
            camp_teams = teams_by_camp[camp.id]
            round_index, camp_index = divmod(i, len(camps))
            category = _CATEGORIES[(round_index + camp_index) % len(_CATEGORIES)]
            title_base, desc_base = rng.choice(_SCENARIOS[category])
            status = statuses[i]

            sev = rng.randint(1, 5)
            urg = rng.randint(1, 5)
            imp = rng.randint(1, 5)
            vul = rng.randint(1, 5)
            esc = rng.randint(1, 5)
            # Include ~20% immediate-danger cases, including some with low numeric factors
            immediate = (round_index % 5 == camp_index)
            if immediate and round_index // 5 % 3 == 0:
                sev, urg, imp, vul, esc = 1, 1, 2, 1, 1

            created_at = base_time + timedelta(hours=i * 2, minutes=rng.randint(0, 50))
            item = Incident(
                tracking_id=_make_tracking_id(rng),
                title=f"{title_base} (#{i + 1})",
                description=f"{desc_base} [بلاغ تجريبي رقم {i + 1}]",
                category=category,
                camp_id=camp.id,
                severity=sev,
                urgency=urg,
                impact=imp,
                vulnerability=vul,
                escalation_risk=esc,
                immediate_danger=immediate,
                priority_score=0.0,
                suggested_priority="Low",
                approved_priority=None,
                status="Submitted",
                assigned_to=None,
                created_at=created_at,
                updated_at=created_at,
            )
            item.priority_score, item.suggested_priority = priority(item)

            # Build valid workflow transition chain
            t = created_at
            transitions = [(None, "Submitted", None, "تم إرسال البلاغ التجريبي", t)]
            assigned_team = rng.choice(camp_teams)

            if status == "Rejected":
                if i % 2 == 0:
                    t += timedelta(minutes=rng.randint(20, 90))
                    transitions.append(("Submitted", "Rejected", coord.id, "تم رفض البلاغ لعدم الاختصاص أو التكرار", t))
                else:
                    t += timedelta(minutes=rng.randint(15, 60))
                    item.approved_priority = item.suggested_priority
                    transitions.append(("Submitted", "Verified", coord.id, "تم التحقق المبدئي", t))
                    t += timedelta(minutes=rng.randint(20, 90))
                    transitions.append(("Verified", "Rejected", coord.id, "أُغلق بالرفض بعد المراجعة الميدانية", t))
                item.status = "Rejected"
            elif status != "Submitted":
                t += timedelta(minutes=rng.randint(15, 90))
                if immediate and round_index < 5:
                    # Exercise lower approved_priority on an immediate-danger incident
                    item.approved_priority = "Low"
                elif rng.random() < 0.8:
                    item.approved_priority = item.suggested_priority
                else:
                    item.approved_priority = rng.choice(_PRIORITIES)
                transitions.append(("Submitted", "Verified", coord.id, "تم التحقق واعتماد الأولوية", t))
                item.status = "Verified"

                if status in {"Assigned", "In Progress", "Resolved", "Closed"}:
                    t += timedelta(minutes=rng.randint(15, 120))
                    item.assigned_to = assigned_team.id
                    transitions.append(("Verified", "Assigned", coord.id, f"تم التكليف إلى {assigned_team.username}", t))
                    item.status = "Assigned"

                if status in {"In Progress", "Resolved", "Closed"}:
                    t += timedelta(minutes=rng.randint(30, 180))
                    transitions.append(("Assigned", "In Progress", assigned_team.id, "باشر الفريق المعالجة الميدانية", t))
                    item.status = "In Progress"

                if status in {"Resolved", "Closed"}:
                    t += timedelta(minutes=rng.randint(45, 240))
                    transitions.append(("In Progress", "Resolved", assigned_team.id, "تمت المعالجة الميدانية", t))
                    item.status = "Resolved"

                if status == "Closed":
                    t += timedelta(minutes=rng.randint(20, 120))
                    transitions.append(("Resolved", "Closed", coord.id, "تم تأكيد الإغلاق من المنسق", t))
                    item.status = "Closed"

            item.updated_at = t
            db.add(item)
            db.flush()
            item.reference_code = f"CS-DEMO-{created_at:%Y}-{item.id:06d}"
            for old_s, new_s, actor_id, note, changed_at in transitions:
                db.add(IncidentHistory(
                    incident_id=item.id,
                    changed_by=actor_id,
                    old_status=old_s,
                    new_status=new_s,
                    notes=note,
                    changed_at=changed_at,
                ))
                history_count += 1

        db.commit()
        summary = {
            "skipped": False,
            "camps": db.query(Camp).count(),
            "users": db.query(User).count(),
            "incidents": db.query(Incident).count(),
            "incident_history": history_count,
        }
    engine.dispose()
    return summary


if __name__ == "__main__":
    result = seed_enhanced()
    print(f"Enhanced demo seed result: {result}")

