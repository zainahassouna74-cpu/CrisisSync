"""Incident lifecycle and ownership.

    Submitted -> Under Review -> Open -> In Progress -> Resolved -> Closed        (or Rejected)

An institution may claim an incident before the coordinator verifies it, so help is not delayed.
The "verified" mark shows everybody whether the coordinator has confirmed it.

Every change follows the same steps: lock the incident row, check the rule, write, record history.
NGOs, municipalities and response teams all use the same Claim, so an incident has one owner.
"""
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import CLAIMABLE_STATUSES, AuditLog, Camp, Category, Claim, Incident, Report, StatusHistory, User, utc_now
from . import notify
from .risk import recalculate

# action: (allowed current statuses, new status, is a reason required)
COORDINATOR_ACTIONS = {
    "review": (("Submitted",), "Under Review", False),
    "approve": (("Submitted", "Under Review"), "Open", False),
    "verify": (("Open", "In Progress"), None, False),           # confirm without changing the status
    "reject": (("Submitted", "Under Review", "Open"), "Rejected", True),
    "close": (("Resolved",), "Closed", False),
    "reopen": (("Resolved", "Closed", "Rejected"), "Open", True),
}


def audit(db: Session, user: User | None, action: str, entity: str = "", details: str = "") -> None:
    db.add(AuditLog(user_id=user.id if user else None, action=action, entity=entity, details=details[:500]))


def lock_camp(db: Session, camp_id: int) -> Camp | None:
    """Reports of one camp are grouped one at a time, so two of them cannot create twin incidents.
    Order is always camp first, then incident; this prevents deadlocks."""
    return db.query(Camp).filter_by(id=camp_id).with_for_update(key_share=True).populate_existing().first()


def lock_incident(db: Session, incident_id: int) -> Incident:
    return db.query(Incident).filter_by(id=incident_id).with_for_update().populate_existing().one()


def set_status(db: Session, incident: Incident, status: str, user: User | None, note: str = "", now=None) -> None:
    if status != incident.status or note:
        db.add(StatusHistory(incident_id=incident.id, old_status=incident.status, new_status=status,
                             user_id=user.id if user else None, note=note, changed_at=now or utc_now()))
    incident.status, incident.updated_at = status, now or utc_now()


def current_claim(db: Session, incident: Incident) -> Claim | None:
    return db.query(Claim).filter(Claim.incident_id == incident.id,
                                  Claim.status.in_(("Active", "ReleaseRequested"))).first()


def own_claim(db: Session, incident: Incident, user: User) -> Claim:
    claim = current_claim(db, incident)
    if not claim or claim.institution_id != user.institution_id:
        raise HTTPException(403, "هذه الحادثة ليست مسندة إلى مؤسستك.")
    return claim


def coordinator_action(db: Session, incident_id: int, user: User, action: str, note: str, now=None) -> Incident:
    allowed, new_status, needs_reason = COORDINATOR_ACTIONS[action]
    incident = lock_incident(db, incident_id)
    if incident.status not in allowed:
        raise HTTPException(409, f"لا يمكن تنفيذ هذا الإجراء والحالة الحالية {incident.status}.")
    if needs_reason and not note:
        raise HTTPException(422, "سبب الإجراء مطلوب.")
    if action == "reopen":
        incident.resolved_at = None
        if incident.report_count == 0:           # every report had been rejected one by one
            db.query(Report).filter_by(incident_id=incident.id).update({"rejected": False})
            recalculate(db, incident, "إعادة فتح")
    if action in ("approve", "verify", "reject"):
        incident.needs_review = False
        incident.verified = action != "reject"
    if action == "reopen":
        incident.verified = True
    set_status(db, incident, new_status or incident.status, user, note or ("تحقق منها المنسق" if action == "verify" else ""), now)
    if new_status == "Open":
        notify.interested(db, incident, f"حادثة متاحة للاستلام: {incident.title} ({incident.priority_score:g}/10)")
    db.commit()
    return incident


def claim(db: Session, incident_id: int, user: User, now=None) -> Incident:
    """Reserve an open incident. The row lock makes a second institution wait, then receive 409.
    The unique index 'uq_one_owner_per_incident' is a second guarantee inside the database."""
    incident = lock_incident(db, incident_id)
    if user.role == "municipality" and not db.get(Category, incident.category).municipal:
        raise HTTPException(403, "هذه المشكلة ليست من اختصاص البلديات.")
    owner = current_claim(db, incident)
    if owner:
        raise HTTPException(409, "تعمل جهة أخرى على هذه المشكلة.")
    if incident.status not in CLAIMABLE_STATUSES:
        raise HTTPException(409, "الحادثة غير متاحة للاستلام حاليًا.")
    db.add(Claim(incident_id=incident.id, institution_id=user.institution_id, claimed_by=user.id, claimed_at=now or utc_now()))
    set_status(db, incident, "In Progress", user, f"استلمتها {user.institution.name}", now)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "تعمل جهة أخرى على هذه المشكلة.")
    return incident


def start(db: Session, incident_id: int, user: User, now=None) -> Incident:
    incident = lock_incident(db, incident_id)
    mine = own_claim(db, incident, user)
    if mine.status != "Active" or mine.started_at:
        raise HTTPException(409, "بدأ التنفيذ سابقًا أو يوجد طلب تحرير معلّق.")
    mine.started_at = now or utc_now()
    set_status(db, incident, "In Progress", user, "بدأ التنفيذ الميداني", now)
    db.commit()
    return incident


def resolve(db: Session, incident_id: int, user: User, note: str, now=None) -> Incident:
    """Reports have no status of their own, so all linked citizens see the result at once."""
    incident = lock_incident(db, incident_id)
    mine = own_claim(db, incident, user)
    if mine.status != "Active":
        raise HTTPException(409, "يوجد طلب تحرير معلّق لهذه الحادثة.")
    mine.status, mine.ended_at = "Resolved", now or utc_now()
    incident.resolved_at = mine.ended_at
    set_status(db, incident, "Resolved", user, note or f"عالجتها {user.institution.name}", now)
    notify.coordinators(db, incident, f"تمت معالجة الحادثة: {incident.title}. بانتظار الإغلاق.")
    db.commit()
    return incident


def request_release(db: Session, incident_id: int, user: User, reason: str) -> Incident:
    incident = lock_incident(db, incident_id)
    mine = own_claim(db, incident, user)
    if mine.status != "Active":
        raise HTTPException(409, "يوجد طلب تحرير معلّق بالفعل.")
    mine.status, mine.release_reason = "ReleaseRequested", reason
    set_status(db, incident, incident.status, user, f"طلب تحرير: {reason}")
    notify.coordinators(db, incident, f"طلب تحرير أو إعادة إسناد: {incident.title}")
    db.commit()
    return incident


def decide_release(db: Session, incident_id: int, user: User, approve: bool, note: str) -> Incident:
    """The camp coordinator answers a release request, or withdraws an inactive owner with a reason."""
    incident = lock_incident(db, incident_id)
    active = current_claim(db, incident)
    if not active:
        raise HTTPException(409, "لا توجد مؤسسة مسؤولة حاليًا.")
    if active.status == "Active" and not (approve and note):
        raise HTTPException(409, "لا يوجد طلب تحرير. سحب الإسناد يتطلب سببًا.")
    if approve:
        active.status, active.ended_at = "Released", utc_now()
        set_status(db, incident, "Open", user, f"تحرير من {active.institution.name}. {note}".strip())
        db.flush()
        notify.interested(db, incident, f"حادثة متاحة لإعادة الإسناد: {incident.title}")
    else:
        active.status = "Active"
        set_status(db, incident, incident.status, user, f"رُفض طلب التحرير. {note}".strip())
    notify.institution(db, active.institution_id, incident,
                       ("قُبل" if approve else "رُفض") + f" طلب تحرير الحادثة: {incident.title}" + (f". {note}" if note else ""))
    db.commit()
    return incident


# ---- Corrections on single reports (coordinator) ----

def lock_report(db: Session, report: Report) -> Incident:
    lock_camp(db, report.camp_id)
    db.refresh(report)
    return lock_incident(db, report.incident_id)


def remove_if_empty(db: Session, incident: Incident) -> None:
    """Delete an incident that lost its last report, unless an institution already worked on it."""
    db.flush()
    if db.query(Report).filter_by(incident_id=incident.id).count() == 0:
        if db.query(Claim).filter_by(incident_id=incident.id).count():
            raise HTTPException(409, "لا يمكن إفراغ حادثة سبق أن استلمتها مؤسسة.")
        db.delete(incident)


def correct_risk(db: Session, report: Report, user: User, level: str, danger: bool, reason: str) -> Incident:
    incident = lock_report(db, report)
    agrees = level == report.predicted_level and danger == report.predicted_danger
    report.corrected_level, report.corrected_danger = (None, None) if agrees else (level, danger)
    incident.needs_review = False
    audit(db, user, "risk_confirmed" if agrees else "risk_corrected", f"report:{report.id}",
          f"{report.predicted_level}/{report.predicted_danger} -> {level}/{danger} | {reason}")
    recalculate(db, incident, f"تصحيح بشري: {reason}"[:200])
    db.commit()
    return incident


def reject_report(db: Session, report: Report, user: User, reason: str) -> Incident:
    incident = lock_report(db, report)
    if report.rejected:
        raise HTTPException(409, "البلاغ مرفوض بالفعل.")
    report.rejected = True
    recalculate(db, incident, "رفض بلاغ")
    if incident.report_count == 0:
        if current_claim(db, incident):
            raise HTTPException(409, "هذا آخر بلاغ صالح في حادثة قيد المعالجة. حرّر الحادثة أولًا.")
        set_status(db, incident, "Rejected", user, f"رُفض آخر بلاغ صالح: {reason}")
    audit(db, user, "report_rejected", f"report:{report.id}", reason)
    db.commit()
    return incident


def move_report(db: Session, report: Report, user: User, target_id: int | None, reason: str) -> Incident:
    """Fix a grouping mistake: move a report to another incident, or into a new one."""
    source = lock_report(db, report)
    if target_id == source.id:
        raise HTTPException(422, "البلاغ موجود في هذه الحادثة.")
    if target_id is None:
        if source.report_count <= 1:
            raise HTTPException(409, "البلاغ وحيد في حادثته.")
        target = new_incident(db, report, report.created_at)
        note = f"فُصل عن الحادثة {source.id}: {reason}"
    else:
        target = db.query(Incident).filter_by(id=target_id, camp_id=report.camp_id).with_for_update().populate_existing().first()
        if not target:
            raise HTTPException(404, "الحادثة الهدف غير موجودة في هذا المخيم.")
        if target.status not in ("Submitted", "Under Review", "Open", "In Progress"):
            raise HTTPException(409, "الحادثة الهدف منتهية. أعد فتحها أولًا.")
        note = f"نُقل البلاغ {report.id} من الحادثة {source.id}: {reason}"
        target.needs_review = target.needs_review or source.needs_review
    source_id = source.id
    report.incident_id, report.category, report.linked_by, report.similarity = target.id, target.category, "coordinator", None
    set_status(db, target, target.status, user, note)
    remove_if_empty(db, source)
    db.flush()
    for incident in (target, db.get(Incident, source_id)):
        if incident:
            refresh_dates(db, incident)
            recalculate(db, incident, "تعديل التجميع")
    audit(db, user, "report_moved", f"report:{report.id}", f"{source_id} -> {target.id} | {reason}")
    db.commit()
    return target


def delete_report(db: Session, report: Report, user: User, reason: str) -> None:
    incident = lock_report(db, report)
    audit(db, user, "report_deleted", f"report:{report.id}", f"incident:{incident.id} | {reason}")
    db.delete(report)
    remove_if_empty(db, incident)
    db.flush()
    if db.get(Incident, incident.id):
        refresh_dates(db, incident)
        recalculate(db, incident, "حذف بلاغ")
    db.commit()


def new_incident(db: Session, report: Report, now) -> Incident:
    incident = Incident(camp_id=report.camp_id, category=report.category, title=report.title, status="Submitted",
                        neighborhood=report.neighborhood, landmark=report.landmark, first_report_at=now,
                        last_report_at=now, created_at=now, updated_at=now)
    db.add(incident)
    db.flush()
    db.add(StatusHistory(incident_id=incident.id, new_status="Submitted", note="وصل أول بلاغ", changed_at=now))
    return incident


def refresh_dates(db: Session, incident: Incident) -> None:
    dates = [d for (d,) in db.query(Report.created_at).filter_by(incident_id=incident.id)]
    if dates:
        incident.first_report_at, incident.last_report_at = min(dates), max(dates)
