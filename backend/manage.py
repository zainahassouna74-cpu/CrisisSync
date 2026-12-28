"""Administration commands. None of them ever runs automatically.

    python -m backend.manage new-secrets       print three fresh secrets for the hosting platform
    python -m backend.manage create-admin      first administrator (ADMIN_USERNAME, ADMIN_PASSWORD)
    python -m backend.manage seed-demo         synthetic demo data and accounts (DEMO_PASSWORD)
    python -m backend.manage rescore           re-run the risk model on all stored reports
"""
import argparse
import json
import os
import random
import secrets
from datetime import timedelta
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi import HTTPException

from .auth import check_password_strength, hash_password
from .config import PRODUCTION, check_settings
from .database import SessionLocal
from .models import Camp, Category, Incident, Institution, Landmark, Report, User, utc_now
from .schemas import ReportIn
from .services import coordination, intake
from .services.classifier import assess
from .services.risk import recalculate

DATA = Path(__file__).resolve().parent.parent / "data"
MUNICIPAL = ["Sewage", "Waste", "Flooding", "WaterShortage", "BlockedPath", "Infrastructure", "HealthEnvironment"]
EVERYWHERE = None        # relief organizations work in the whole Gaza Strip
INSTITUTIONS = [  # username, name, kind, camp codes, chosen problems
    ("water_org", "مؤسسة نبع للمياه والإصحاح (تجريبية)", "organization", EVERYWHERE, ["WaterShortage", "WaterContamination", "Sewage", "Hygiene", "Waste"]),
    ("shelter_org", "جمعية مأوى للإغاثة (تجريبية)", "organization", EVERYWHERE, ["Shelter", "Flooding", "FireHazard", "FoodShortage", "Other"]),
    ("health_org", "مؤسسة عافية الصحية (تجريبية)", "organization", EVERYWHERE, ["MedicalSupplies", "SkinDisease", "HealthEnvironment", "Power", "WaterContamination"]),
    ("orphan_org", "جمعية سند للأيتام (تجريبية)", "organization", EVERYWHERE, ["Orphans", "FoodShortage", "Shelter", "SkinDisease"]),
    ("north_city", "بلديات شمال غزة (تجريبية)", "municipality", ["BLH-11", "JAB-01"], MUNICIPAL),
    ("gaza_city", "بلدية غزة (تجريبية)", "municipality", ["BCH-02", "GZA-12"], MUNICIPAL),
    ("middle_city", "بلديات الوسطى (تجريبية)", "municipality", ["NUS-03", "BRJ-06", "MGZ-07", "DBL-08"], MUNICIPAL),
    ("khan_city", "بلدية خان يونس (تجريبية)", "municipality", ["KNY-04", "MWK-09"], MUNICIPAL),
    ("rafah_city", "بلدية رفح (تجريبية)", "municipality", ["MWR-10", "RAF-05"], MUNICIPAL),
    ("rapid_team", "فريق الاستجابة السريعة (تجريبي)", "response_team", EVERYWHERE, ["FireHazard", "Infrastructure", "BlockedPath", "Power"]),
]
# Share of demo incidents per area. Storm damage follows the December 2026 pattern in docs/needs-study.md
# (half in Khan Younis, a fifth in Al Mawasi). Rafah city has none: it is mostly not accessible.
AREA_WEIGHTS = {"BLH-11": 5, "JAB-01": 9, "BCH-02": 10, "GZA-12": 15, "NUS-03": 10, "BRJ-06": 6, "MGZ-07": 5, "DBL-08": 11, "KNY-04": 13, "MWK-09": 13, "MWR-10": 3, "RAF-05": 0}
STORM_WEIGHTS = {**AREA_WEIGHTS, "KNY-04": 28, "MWK-09": 24}
FIRST = ["سامر", "ليان", "يزن", "رهف", "كرم", "جنى", "تيم", "سلمى", "آدم", "نور"]


def password_from(name: str) -> str:
    password = os.getenv(name, "")
    try:
        check_password_strength(password)
    except HTTPException as error:
        raise SystemExit(f"Set {name} first. {error.detail}")
    return password


def new_secrets() -> None:
    print(f"SESSION_SECRET={secrets.token_urlsafe(48)}\nREPORTER_HASH_KEY={secrets.token_urlsafe(48)}\n"
          f"PII_ENCRYPTION_KEY={Fernet.generate_key().decode()}")


def create_admin(db) -> None:
    username = os.getenv("ADMIN_USERNAME", "").strip()
    if len(username) < 3:
        raise SystemExit("Set ADMIN_USERNAME first (3 characters or more).")
    if db.query(User).filter_by(username=username).first():
        raise SystemExit("This username already exists.")
    db.add(User(username=username, full_name="مدير النظام", role="admin", password_hash=hash_password(password_from("ADMIN_PASSWORD"))))
    db.commit()
    print(f"Administrator '{username}' created.")


def rescore(db) -> None:
    """Human corrections are kept; only the automatic part is refreshed."""
    for report in db.query(Report):
        result = assess(report.title, report.description)
        report.predicted_level, report.predicted_danger = result["level"], result["immediate_danger"]
        report.confidence, report.assessment = result["confidence"], {k: result[k] for k in ("words", "dangers", "policies", "checks")}
    for incident in db.query(Incident):
        recalculate(db, incident, "إعادة تقييم بالنموذج الحالي")
    db.commit()
    print(f"Rescored {db.query(Report).count()} reports in {db.query(Incident).count()} incidents.")


def seed_demo(db, allow_production: bool) -> None:
    """Loads demo data through the same functions the real API uses: same scoring, grouping and rules."""
    if PRODUCTION and not allow_production:
        raise SystemExit("Refused in production. Add --allow-production if this is the synthetic course database.")
    if db.query(Report).first():
        raise SystemExit("The database already contains reports. Seeding needs a database without reports.")
    password = hash_password(password_from("DEMO_PASSWORD"))
    rng = random.Random(2026)

    camps = []
    for row in json.loads((DATA / "places.json").read_text("utf-8")):
        camp = db.query(Camp).filter_by(code=row["code"]).first() or Camp(code=row["code"], name=row["name"], governorate=row["governorate"])
        db.add(camp)
        db.flush()
        camps.append(camp)
        for neighborhood, names in row["places"].items():
            db.add_all(Landmark(camp_id=camp.id, neighborhood=neighborhood, name=name) for name in names)
    account = lambda username, full_name, role, **scope: User(username=username, full_name=full_name, role=role, password_hash=password, **scope)
    db.add(account("demo_admin", "مدير النظام التجريبي", "admin"))
    coordinators = {c.id: account(f"coord_{i}", f"منسق {c.name}", "coordinator", camp_id=c.id) for i, c in enumerate(camps, start=1)}
    db.add_all(coordinators.values())
    staff = []
    for username, name, kind, places, codes in INSTITUTIONS:
        institution = Institution(name=name, code=username.upper().replace("_", "-"), kind=kind, camps=[c for c in camps if places is None or c.code in places],
                                  categories=[db.get(Category, code) for code in codes])
        user = account(username, f"مسؤول {name}", "municipality" if kind == "municipality" else "organization")
        user.institution = institution
        db.add(user)
        staff.append(user)
    db.commit()

    rows = [line.split("|") for line in (DATA / "demo_incidents.txt").read_text("utf-8").splitlines() if line and line[0] != "#"]
    spots = {camp.code: rng.sample(found := db.query(Landmark).filter_by(camp_id=camp.id).all(), len(found)) for camp in camps}
    used, assigned = {code: 0 for code in spots}, {}
    citizen, finished = 1, ("Resolved", "Closed", "Rejected")
    for category, _, _, reporters, final, title, *wordings in rows:
        weights = STORM_WEIGHTS if category in ("Flooding", "Shelter", "Sewage") else AREA_WEIGHTS
        # Next area = the one furthest below its share, so the demo keeps the intended pattern.
        given = assigned.setdefault(id(weights), dict.fromkeys(weights, 0))
        code = max(weights, key=lambda c: weights[c] / sum(weights.values()) * (sum(given.values()) + 1) - given[c])
        given[code] += 1
        camp = next(c for c in camps if c.code == code)
        spot = spots[camp.code][used[camp.code] % len(spots[camp.code])]
        used[camp.code] += 1
        hours = {"Submitted": (30, 70), "Under Review": (30, 70), "Open": (80, 200), "In Progress": (80, 330)}.get(final, (150, 650))
        start = utc_now() - timedelta(hours=rng.uniform(*hours))
        moment, people = start, []
        for number in range(int(reporters) + (int(reporters) > 3)):      # one citizen of the larger groups reports twice
            if number < int(reporters):
                people.append(citizen)
                citizen += 1
            person = people[number] if number < len(people) else people[0]
            report = intake.submit(db, ReportIn(
                full_name=f"{FIRST[person % 10]} التجريبي", citizen_id=f"DEMO-ID-{person:06d}", phone=f"0500{person:06d}",
                camp_id=camp.id, neighborhood=spot.neighborhood, location=f"{rng.choice(['قرب', 'بجانب', 'مقابل'])} {spot.name}",
                landmark=spot.name, title=title, description=wordings[number % 2], category=category), now=moment)
            moment += timedelta(minutes=rng.uniform(10, 110))
        incident, coordinator = report.incident, coordinators[camp.id]
        if final == "Submitted":
            continue
        step = lambda: moment + timedelta(hours=rng.uniform(1, 6))
        moment = step()
        coordination.coordinator_action(db, incident.id, coordinator, "review", "", moment)
        if final == "Rejected":
            coordination.coordinator_action(db, incident.id, coordinator, "reject", "استفسار وليس حادثة", step())
        if final in ("Under Review", "Rejected"):
            continue
        moment = step()
        coordination.coordinator_action(db, incident.id, coordinator, "approve", "تم التحقق ميدانيًا", moment)
        if final == "Open":
            continue
        able = [u for u in staff if camp in u.institution.camps and category in [c.code for c in u.institution.categories]]
        owner = rng.choice(able)
        moment = step()
        coordination.claim(db, incident.id, owner, moment)
        if final == "In Progress" and rng.random() < 0.4:
            continue
        moment = step()
        coordination.start(db, incident.id, owner, moment)
        if final in finished:
            moment += timedelta(hours=rng.uniform(4, 60))
            coordination.resolve(db, incident.id, owner, "تمت المعالجة والتحقق مع السكان", moment)
        if final == "Closed":
            coordination.coordinator_action(db, incident.id, coordinator, "close", "", step())
    print(f"Created {db.query(Report).count()} synthetic reports in {db.query(Incident).count()} incidents, "
          f"{db.query(Institution).count()} institutions and {db.query(User).count()} accounts.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["new-secrets", "create-admin", "seed-demo", "rescore"])
    parser.add_argument("--allow-production", action="store_true", help="only for seed-demo on the synthetic course database")
    args = parser.parse_args()
    if args.command == "new-secrets":
        return new_secrets()
    check_settings()
    with SessionLocal() as db:
        if args.command == "seed-demo":
            seed_demo(db, args.allow_production)
        else:
            {"create-admin": create_admin, "rescore": rescore}[args.command](db)


if __name__ == "__main__":
    main()
