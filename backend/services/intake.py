"""Receive one citizen report: check, protect, assess, group, score, save. All in one transaction."""
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Category, Report, utc_now
from . import notify
from .classifier import assess, suggest_category
from .clustering import find_incident
from .coordination import current_claim, lock_camp, lock_incident, new_incident
from .privacy import encrypt, fingerprint, hide_numbers
from .risk import recalculate


def to_utc(value: datetime | None, now: datetime) -> datetime:
    if value is None:
        return now
    if value.tzinfo:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    if value > now + timedelta(minutes=10) or value < now - timedelta(days=60):
        raise HTTPException(422, "وقت الحادثة يجب أن يكون خلال آخر 60 يومًا وليس في المستقبل.")
    return min(value, now)


def replay(db: Session, key: str, print_: str) -> Report | None:
    """A retry of the same submission returns the saved report instead of creating a second one."""
    saved = db.query(Report).filter_by(request_key=key).first()
    if saved and saved.request_fingerprint != print_:
        raise HTTPException(409, "استُخدم مفتاح الإرسال نفسه مع بيانات مختلفة.")
    return saved


def submit(db: Session, data, request_key: str | None = None, now: datetime | None = None) -> Report:
    now = now or utc_now()
    # The fingerprint includes the citizen's identity, so two people can never be treated as one request.
    print_ = fingerprint(json.dumps(data.model_dump(mode="json"), sort_keys=True, ensure_ascii=False))
    key = fingerprint("request:" + request_key) if request_key else None

    camp = lock_camp(db, data.camp_id)
    if not camp or not camp.active:
        raise HTTPException(422, "المخيم غير موجود.")
    if key and (saved := replay(db, key, print_)):
        return saved
    title, description = hide_numbers(data.title), hide_numbers(data.description)
    category = data.category or suggest_category(title, description)[0]
    known = db.get(Category, category)
    if not known or not known.active:
        raise HTTPException(422, "فئة الحادثة غير موجودة.")

    result = assess(title, description)
    report = Report(
        tracking_ref=secrets.token_urlsafe(24), camp_id=camp.id, category=category, title=title, description=description,
        neighborhood=data.neighborhood, location=hide_numbers(data.location), landmark=data.landmark,
        occurred_at=to_utc(data.occurred_at, now), name_enc=encrypt(data.full_name), citizen_id_enc=encrypt(data.citizen_id),
        phone_enc=encrypt(data.phone), reporter_key=fingerprint("citizen:" + data.citizen_id),
        predicted_level=result["level"], predicted_danger=result["immediate_danger"], confidence=result["confidence"],
        assessment={k: result[k] for k in ("words", "dangers", "policies", "checks")}, request_key=key, request_fingerprint=print_,
        created_at=now)

    incident, report.similarity, related = find_incident(db, report)
    joined = incident is not None
    if joined:
        incident = lock_incident(db, incident.id)      # it may have been resolved a moment ago
        if incident.status not in ("Submitted", "Under Review", "Open", "In Progress"):
            incident, related, joined, report.similarity = None, incident, False, None
    if not joined:
        incident = new_incident(db, report, now)
        incident.related_incident_id = related.id if related else None
    report.incident_id = incident.id
    db.add(report)
    incident.last_report_at = max(incident.last_report_at, now)
    incident.needs_review = incident.needs_review or result["needs_review"]
    rose = recalculate(db, incident, "بلاغ جديد" if joined else "أول بلاغ", now)

    score = f"{incident.title} ({incident.priority_score:g}/10)"
    if not joined:
        first = "خطر فوري: " if incident.immediate_danger else "بلاغ جديد: "
        notify.coordinators(db, incident, first + score)
        notify.interested(db, incident, f"{first}{score}، {camp.name}")
    elif rose and (owner := current_claim(db, incident)):
        notify.institution(db, owner.institution_id, incident, f"ارتفعت أولوية حادثة مسندة إليكم: {score}")
    elif rose:
        notify.coordinators(db, incident, f"ارتفعت الأولوية: {score}")
    try:
        db.commit()
    except IntegrityError:                              # same key arrived at the same moment for another camp
        db.rollback()
        raise HTTPException(409, "تعارض في الإرسال. أعد المحاولة.")
    return report
