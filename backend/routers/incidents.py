"""The shared incident board and the actions of institutions and coordinators."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import and_, case, or_
from sqlalchemy.orm import joinedload, selectinload

from ..auth import DB, RESPONDERS, STAFF, get_incident, require, visible_incidents
from ..models import (ACTIVE_STATUSES, CLAIMABLE_STATUSES, Camp, Category, Claim, Incident, InstitutionCategory, Report, ScoreHistory,
                      StatusHistory, User)
from ..schemas import (ActionIn, IncidentDetail, IncidentEdit, IncidentOut, IncidentPage, NoteIn, ReasonIn,
                       ReleaseDecision)
from ..services import analytics, coordination
from ..services.privacy import decrypt
from ..services.risk import HIGH_FROM, MEDIUM_FROM, priority_level, recalculate

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


def summary(incident: Incident, user: User, scope: dict) -> dict:
    claim = next((c for c in reversed(incident.claims) if c.status != "Released"), None)
    mine = bool(claim and claim.institution_id == user.institution_id)
    # Other institutions learn only that the problem is taken, never by whom.
    who = claim if claim and (mine or user.role not in RESPONDERS) else None
    return dict(
        id=incident.id, title=incident.title, category=incident.category, camp_id=incident.camp_id, camp=incident.camp.name,
        governorate=incident.camp.governorate, neighborhood=incident.neighborhood, landmark=incident.landmark,
        status=incident.status, report_count=incident.report_count, distinct_reporters=incident.distinct_reporters,
        priority_score=incident.priority_score, priority_level=priority_level(incident.priority_score),
        base_level=incident.base_level, immediate_danger=incident.immediate_danger, needs_review=incident.needs_review,
        taken=bool(claim), institution_id=who.institution_id if who else None, institution=who.institution.name if who else None,
        claim_status=who.status if who else None, started=bool(who and who.started_at), mine=mine,
        verified=incident.verified, interesting=incident.category in scope["interests"],
        can_claim=incident.status in CLAIMABLE_STATUSES and incident.category in scope["claimable"],
        created_at=incident.created_at, updated_at=incident.updated_at)


def scope_of(db, user: User) -> dict:
    """interests: chosen by the institution. claimable: any problem for relief organizations,
    municipal services for municipalities."""
    if not user.institution_id:
        return {"interests": set(), "claimable": set()}
    codes = db.query(Category.code)
    return {"interests": {c for (c,) in db.query(InstitutionCategory.category).filter_by(institution_id=user.institution_id)},
            "claimable": {c for (c,) in (codes.filter_by(municipal=True) if user.role == "municipality" else codes)}}


def one(db, incident: Incident, user: User) -> dict:
    db.refresh(incident)
    return summary(incident, user, scope_of(db, user))


@router.get("")
def list_incidents(db: DB, governorate: str | None = None, camp_id: int | None = None, category: str | None = None,
                   level: str | None = Query(None, pattern="^(Low|Medium|High)$"), min_score: float = Query(0, ge=0, le=10),
                   status: str | None = None, institution_id: int | None = None, mine: bool = False,
                   needs_review: bool | None = None, interests: bool = False, available: bool = False,
                   q: str = Query("", max_length=100), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                   user: User = require(*STAFF)) -> IncidentPage:
    query = visible_incidents(db, user).filter(Incident.priority_score >= min_score)
    if governorate:
        query = query.filter(Incident.camp_id.in_(db.query(Camp.id).filter_by(governorate=governorate)))
    if camp_id:
        query = query.filter(Incident.camp_id == camp_id)
    if category:
        query = query.filter(Incident.category == category)
    if level:
        low, high = {"Low": (0, MEDIUM_FROM), "Medium": (MEDIUM_FROM, HIGH_FROM), "High": (HIGH_FROM, 11)}[level]
        query = query.filter(Incident.priority_score >= low, Incident.priority_score < high)
    if status:
        waiting = or_(Incident.status.in_(("Submitted", "Under Review")),
                      and_(Incident.status.in_(("Open", "In Progress")), Incident.verified.is_(False)))
        query = query.filter(waiting if status == "pending" else
                             Incident.status.in_(ACTIVE_STATUSES if status == "active" else (status,)))
    scope = scope_of(db, user)
    if interests:                  # "the problems we follow"
        query = query.filter(Incident.category.in_(scope["interests"]))
    if available:                  # nobody is working on it yet
        query = query.filter(Incident.status.in_(CLAIMABLE_STATUSES))
    for word in q.split():
        pattern = f"%{word.replace('%', '').replace('_', '')}%"
        query = query.filter(or_(Incident.title.ilike(pattern), Incident.neighborhood.ilike(pattern), Incident.landmark.ilike(pattern),
                                 Incident.category.in_(db.query(Category.code).filter(Category.name.ilike(pattern))),
                                 Incident.camp_id.in_(db.query(Camp.id).filter(Camp.name.ilike(pattern)))))
    if needs_review is not None:
        query = query.filter(Incident.needs_review == needs_review)
    if institution_id and user.role in RESPONDERS:
        raise HTTPException(403, "لا يمكن معرفة أعمال المؤسسات الأخرى.")
    owner = user.institution_id if mine else institution_id
    if owner or mine:
        query = query.filter(Incident.id.in_(db.query(Claim.incident_id).filter(
            Claim.institution_id == owner, Claim.status != "Released")))
    total = query.count()
    # Active first, then immediate danger, then priority, then the oldest report.
    rows = (query.options(joinedload(Incident.camp), selectinload(Incident.claims).joinedload(Claim.institution))
            .order_by(case((Incident.status.in_(ACTIVE_STATUSES), 0), else_=1), Incident.immediate_danger.desc(),
                      Incident.priority_score.desc(), Incident.first_report_at, Incident.id)
            .offset((page - 1) * page_size).limit(page_size).all())
    return IncidentPage(total=total, page=page, page_size=page_size, items=[summary(row, user, scope) for row in rows])


@router.get("/overview")
def overview(db: DB, interests: bool = False, user: User = require(*STAFF)) -> dict:
    """What is happening in every area now, and which institution is working on what."""
    query = visible_incidents(db, user).filter(Incident.status.in_(ACTIVE_STATUSES))
    if interests:
        query = query.filter(Incident.category.in_(scope_of(db, user)["interests"]))
    rows = query.options(joinedload(Incident.camp), selectinload(Incident.claims).joinedload(Claim.institution)).all()
    return analytics.overview(rows, only_institution=user.institution_id if user.role in RESPONDERS else None)


@router.get("/{incident_id}")
def incident_detail(incident_id: int, db: DB, user: User = require(*STAFF)) -> IncidentDetail:
    incident = get_incident(db, user, incident_id)
    base = summary(incident, user, scope_of(db, user))
    is_coordinator, owns = user.role == "coordinator", base["mine"]
    # Free text may contain personal details, so only the coordinator and the responsible institution read it.
    reports = [{"id": r.id, "title": r.title, "description": r.description, "location": r.location, "landmark": r.landmark,
                "created_at": r.created_at, "occurred_at": r.occurred_at, "rejected": r.rejected,
                **({"predicted_level": r.predicted_level, "predicted_danger": r.predicted_danger, "confidence": r.confidence,
                    "corrected_level": r.corrected_level, "corrected_danger": r.corrected_danger,
                    "checks": (r.assessment or {}).get("checks", []), "similarity": r.similarity, "linked_by": r.linked_by}
                   if is_coordinator else {})}
               for r in incident.reports if is_coordinator or not r.rejected] if is_coordinator or owns else []
    claim = next((c for c in incident.claims if c.status == "ReleaseRequested"), None)
    # A note can name an earlier institution, so institutions read only the notes of their own staff.
    colleagues = {i for (i,) in db.query(User.id).filter_by(institution_id=user.institution_id)} if user.institution_id else set()
    reads_notes = lambda row: user.role not in RESPONDERS or row.user_id in colleagues
    history = db.query(StatusHistory).filter_by(incident_id=incident.id).order_by(StatusHistory.id)
    scores = db.query(ScoreHistory).filter_by(incident_id=incident.id).order_by(ScoreHistory.id)
    return IncidentDetail(
        **base, base_score=incident.base_score, repetition_bonus=incident.repetition_bonus,
        risk_explanation=incident.risk_explanation, scored_at=incident.scored_at, resolved_at=incident.resolved_at,
        release_reason=claim.release_reason if claim and (is_coordinator or owns) else None,
        related_incident_id=incident.related_incident_id if is_coordinator else None, reports=reports,
        status_history=[{"status": h.new_status, "note": h.note if reads_notes(h) else "",
                         "at": h.changed_at} for h in history],
        score_history=[{"score": s.priority_score, "level": s.base_level, "reporters": s.distinct_reporters,
                        "reason": s.reason, "at": s.changed_at} for s in scores])


@router.put("/{incident_id}")
def edit_incident(incident_id: int, data: IncidentEdit, db: DB, user: User = require("coordinator")) -> IncidentOut:
    """Correct the title, category or place. Priority cannot be typed in by anyone."""
    get_incident(db, user, incident_id)
    incident = coordination.lock_incident(db, incident_id)
    changes = data.model_dump(exclude_none=True, exclude={"reason"})
    if not changes:
        raise HTTPException(422, "لم تُرسل أي تغييرات.")
    if "category" in changes:
        if not db.get(Category, changes["category"]):
            raise HTTPException(422, "فئة الحادثة غير موجودة.")
        if coordination.current_claim(db, incident):
            raise HTTPException(409, "لا يمكن تغيير الفئة أثناء معالجة مؤسسة للحادثة.")
        db.query(Report).filter_by(incident_id=incident.id).update({"category": changes["category"]})
    details = "; ".join(f"{key}: {getattr(incident, key)} -> {value}" for key, value in changes.items())
    for key, value in changes.items():
        setattr(incident, key, value)
    coordination.audit(db, user, "incident_edited", f"incident:{incident.id}", f"{details} | {data.reason}")
    coordination.set_status(db, incident, incident.status, user, f"تصحيح بيانات: {data.reason}")
    recalculate(db, incident, "تصحيح بيانات")
    db.commit()
    return one(db, incident, user)


# ---- Coordinator ----

@router.post("/{incident_id}/status")
def change_status(incident_id: int, data: ActionIn, db: DB, user: User = require("coordinator")) -> IncidentOut:
    get_incident(db, user, incident_id)
    return one(db, coordination.coordinator_action(db, incident_id, user, data.action, data.note), user)


@router.post("/{incident_id}/release/decision")
def decide_release(incident_id: int, data: ReleaseDecision, db: DB, user: User = require("coordinator")) -> IncidentOut:
    get_incident(db, user, incident_id)
    return one(db, coordination.decide_release(db, incident_id, user, data.approve, data.note), user)


# ---- Organizations and municipalities ----

@router.post("/{incident_id}/claim")
def claim_incident(incident_id: int, db: DB, user: User = require(*RESPONDERS)) -> IncidentOut:
    get_incident(db, user, incident_id)
    return one(db, coordination.claim(db, incident_id, user), user)


@router.post("/{incident_id}/start")
def start_incident(incident_id: int, db: DB, user: User = require(*RESPONDERS)) -> IncidentOut:
    get_incident(db, user, incident_id)
    return one(db, coordination.start(db, incident_id, user), user)


@router.post("/{incident_id}/resolve")
def resolve_incident(incident_id: int, data: NoteIn, db: DB, user: User = require(*RESPONDERS)) -> IncidentOut:
    get_incident(db, user, incident_id)
    return one(db, coordination.resolve(db, incident_id, user, data.note), user)


@router.post("/{incident_id}/release")
def request_release(incident_id: int, data: ReasonIn, db: DB, user: User = require(*RESPONDERS)) -> IncidentOut:
    get_incident(db, user, incident_id)
    return one(db, coordination.request_release(db, incident_id, user, data.reason), user)


@router.get("/{incident_id}/contacts")
def contacts(incident_id: int, db: DB, user: User = require("coordinator", *RESPONDERS)) -> list[dict]:
    """Name and phone only (never the ID), only for the coordinator or the current owner. Every view is logged."""
    incident = get_incident(db, user, incident_id)
    if user.role in RESPONDERS:
        coordination.own_claim(db, incident, user)
    coordination.audit(db, user, "contacts_viewed", f"incident:{incident.id}")
    db.commit()
    people = {r.reporter_key or r.id: r for r in incident.reports if not r.rejected and r.phone_enc}
    return [{"name": decrypt(r.name_enc), "phone": decrypt(r.phone_enc)} for r in people.values()]
