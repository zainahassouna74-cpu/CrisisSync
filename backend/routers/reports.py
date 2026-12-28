"""Review of individual citizen reports. Coordinators work only inside their own camp."""
from fastapi import APIRouter

from ..auth import DB, get_report, require
from ..models import User
from ..schemas import MoveIn, Reason, ReasonIn, RiskCorrection
from ..services import coordination

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/{report_id}")
def read_report(report_id: int, db: DB, user: User = require("coordinator", "admin")) -> dict:
    r = get_report(db, user, report_id)
    return {"id": r.id, "incident_id": r.incident_id, "camp_id": r.camp_id, "category": r.category, "title": r.title,
            "description": r.description, "neighborhood": r.neighborhood, "location": r.location, "landmark": r.landmark,
            "occurred_at": r.occurred_at, "created_at": r.created_at, "rejected": r.rejected,
            "predicted_level": r.predicted_level, "predicted_danger": r.predicted_danger, "confidence": r.confidence,
            "corrected_level": r.corrected_level, "corrected_danger": r.corrected_danger, "assessment": r.assessment}


@router.post("/{report_id}/correction")
def correct(report_id: int, data: RiskCorrection, db: DB, user: User = require("coordinator")) -> dict:
    incident = coordination.correct_risk(db, get_report(db, user, report_id), user, data.level, data.immediate_danger, data.reason)
    return {"incident_id": incident.id, "priority_score": incident.priority_score}


@router.post("/{report_id}/reject")
def reject(report_id: int, data: ReasonIn, db: DB, user: User = require("coordinator")) -> dict:
    incident = coordination.reject_report(db, get_report(db, user, report_id), user, data.reason)
    return {"incident_id": incident.id, "status": incident.status}


@router.post("/{report_id}/move")
def move(report_id: int, data: MoveIn, db: DB, user: User = require("coordinator")) -> dict:
    incident = coordination.move_report(db, get_report(db, user, report_id), user, data.incident_id, data.reason)
    return {"incident_id": incident.id}


@router.delete("/{report_id}", status_code=204)
def delete(report_id: int, reason: Reason, db: DB, user: User = require("coordinator", "admin")) -> None:
    """Permanently removes a report and its encrypted identity. The audit log keeps who did it and why."""
    coordination.delete_report(db, get_report(db, user, report_id), user, reason)
