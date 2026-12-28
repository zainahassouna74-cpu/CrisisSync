"""Endpoints for citizens and the public. No login."""
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException

from ..auth import DB
from ..models import Camp, Category, Landmark, Report, StatusHistory
from ..schemas import ReportCreated, ReportIn, TextIn, TrackOut
from ..services import intake
from ..services.classifier import suggest_category

router = APIRouter(prefix="/api", tags=["public"])


@router.get("/public/options")
def options(db: DB) -> dict:
    """Lists for the report form and for labels."""
    places: dict[int, dict[str, list[str]]] = {}
    for row in db.query(Landmark).order_by(Landmark.id):
        places.setdefault(row.camp_id, {}).setdefault(row.neighborhood, []).append(row.name)
    return {"camps": [{"id": c.id, "name": c.name, "governorate": c.governorate, "places": places.get(c.id, {})}
                      for c in db.query(Camp).filter_by(active=True).order_by(Camp.id)],
            "categories": [{"code": c.code, "name": c.name, "active": c.active, "municipal": c.municipal}
                           for c in db.query(Category).order_by(Category.name)]}


@router.post("/public/suggest-category")
def suggest(data: TextIn) -> dict:
    category, confidence = suggest_category(data.title, data.description)
    return {"category": category, "confidence": confidence}


@router.post("/reports", status_code=201)
def create_report(data: ReportIn, db: DB,
                  idempotency_key: Annotated[str | None, Header(pattern=r"^[A-Za-z0-9_-]{16,128}$")] = None) -> ReportCreated:
    report = intake.submit(db, data, idempotency_key)
    incident = report.incident
    return ReportCreated(tracking_ref=report.tracking_ref, status=incident.status, category=report.category,
                         category_was_suggested=data.category is None, level=report.predicted_level,
                         immediate_danger=report.predicted_danger, priority_score=incident.priority_score,
                         joined_existing_incident=incident.report_count > 1)


@router.get("/track/{reference}")
def track(reference: str, db: DB) -> TrackOut:
    """Only this report's own title and status. Nothing about other citizens or the responsible institution."""
    report = db.query(Report).filter_by(tracking_ref=reference.strip()[:64]).first()
    if not report:
        raise HTTPException(404, "رقم التتبع غير موجود.")
    incident = report.incident
    if report.rejected:
        return TrackOut(status="Rejected", category=report.category, title=report.title,
                        submitted_at=report.created_at, updated_at=incident.updated_at, resolved_at=None, timeline=[])
    # Steps that happened before this citizen reported belong to other people's reports, so they are not shown.
    steps = [row for row in db.query(StatusHistory).filter_by(incident_id=incident.id).order_by(StatusHistory.id)
             if row.old_status != row.new_status]
    earlier = [row.new_status for row in steps if row.changed_at < report.created_at]
    timeline = [{"status": earlier[-1], "at": report.created_at}] if earlier else []
    timeline += [{"status": row.new_status, "at": row.changed_at} for row in steps if row.changed_at >= report.created_at]
    return TrackOut(status=incident.status, category=report.category, title=report.title,
                    submitted_at=report.created_at,
                    updated_at=incident.updated_at, resolved_at=incident.resolved_at, timeline=timeline)
