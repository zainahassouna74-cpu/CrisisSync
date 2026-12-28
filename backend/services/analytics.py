"""Aggregated numbers for the administrator and the staff board.

Definitions used everywhere:
  report      one citizen submission that was not rejected
  incident    one real-world problem (a group of reports) that was not rejected
  active      Submitted, Under Review, Open or In Progress
  high        active incident with priority 7 or more
  completion  resolved or closed incidents / all incidents
"""
from datetime import timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ..models import ACTIVE_STATUSES, Camp, Category, Incident, Report, utc_now
from .risk import HIGH_FROM, MEDIUM_FROM

DAYS = 30


def dashboard(db: Session) -> dict:
    is_active = Incident.status.in_(ACTIVE_STATUSES)
    is_high = is_active & (Incident.priority_score >= HIGH_FROM)
    is_done = Incident.status.in_(("Resolved", "Closed"))
    count = lambda condition: func.count(case((condition, 1)))
    valid = Incident.status != "Rejected"

    total, active, high, processing, done, reports = db.query(
        func.count(Incident.id), count(is_active), count(is_high), count(Incident.status == "In Progress"),
        count(is_done), func.coalesce(func.sum(Incident.report_count), 0)).filter(valid).one()
    level = case((Incident.priority_score >= HIGH_FROM, "High"), (Incident.priority_score >= MEDIUM_FROM, "Medium"), else_="Low")

    camps = (db.query(Camp.name, Camp.governorate, func.sum(Incident.report_count), func.count(Incident.id), count(is_active), count(is_high))
             .join(Incident).filter(valid).group_by(Camp.id).order_by(func.sum(Incident.report_count).desc()))
    categories = (db.query(Category.name, func.count(Incident.id), func.sum(Incident.report_count), func.avg(Incident.priority_score))
                  .join(Incident, Incident.category == Category.code).filter(valid).group_by(Category.code)
                  .order_by(func.count(Incident.id).desc(), Category.code))
    areas = (db.query(Camp.name, Incident.neighborhood, func.sum(Incident.report_count), count(is_active), count(is_high))
             .join(Camp).filter(valid).group_by(Camp.id, Incident.neighborhood)).all()
    since = (utc_now() - timedelta(days=DAYS - 1)).date()
    per_day = dict(db.query(func.date(Report.created_at), func.count(Report.id)).join(Incident)
                   .filter(valid, Report.rejected.is_(False), Report.created_at >= since).group_by(func.date(Report.created_at)).all())
    area_rows = [{"camp": c, "area": a, "reports": int(r), "active": x, "high": h} for c, a, r, x, h in areas]
    return {
        "kpis": {"reports": int(reports), "incidents": total, "active": active, "high_priority": high, "in_progress": processing,
                 "resolved": done, "completion_rate": round(100 * done / total, 1) if total else 0},
        "camps": [{"name": n, "governorate": g, "reports": int(r), "incidents": i, "active": a, "high": h} for n, g, r, i, a, h in camps],
        "categories": [{"name": n, "incidents": i, "reports": int(r), "average_priority": round(p, 1)} for n, i, r, p in categories],
        "levels": dict(db.query(level, func.count(Incident.id)).filter(valid).group_by(level).all()),
        "statuses": dict(db.query(Incident.status, func.count(Incident.id)).filter(valid).group_by(Incident.status).all()),
        "days": [{"date": str(since + timedelta(days=i)), "reports": per_day.get(since + timedelta(days=i), 0)} for i in range(DAYS)],
        "areas_by_reports": sorted(area_rows, key=lambda row: (-row["reports"], row["area"]))[:8],
        "areas_by_attention": sorted((r for r in area_rows if r["active"]), key=lambda r: (-r["high"], -r["active"], r["area"]))[:8],
        "generated_at": utc_now(),
    }


def overview(incidents: list[Incident], only_institution: int | None = None) -> dict:
    """Group active incidents by camp and by owner. An institution sees only its own work, not the names of others."""
    camps, workers = {}, {}
    for incident in incidents:
        camp = camps.setdefault(incident.camp_id, {
            "camp_id": incident.camp_id, "camp": incident.camp.name, "governorate": incident.camp.governorate,
            "active": 0, "high": 0, "waiting": 0, "in_progress": 0, "categories": {}})
        owner = next((c for c in incident.claims if c.status in ("Active", "ReleaseRequested")), None)
        camp["active"] += 1
        camp["high"] += incident.priority_score >= HIGH_FROM
        camp["in_progress" if owner else "waiting"] += 1
        camp["categories"][incident.category] = camp["categories"].get(incident.category, 0) + 1
        if owner and only_institution in (None, owner.institution_id):
            worker = workers.setdefault(owner.institution_id, {"institution_id": owner.institution_id, "institution": owner.institution.name,
                                                               "kind": owner.institution.kind, "incidents": []})
            worker["incidents"].append({"id": incident.id, "title": incident.title, "camp": incident.camp.name, "category": incident.category,
                                        "priority_score": incident.priority_score, "started": bool(owner.started_at)})
    for camp in camps.values():
        camp["categories"] = sorted(({"code": code, "count": n} for code, n in camp["categories"].items()), key=lambda c: -c["count"])
    return {"camps": sorted(camps.values(), key=lambda c: (-c["high"], -c["waiting"], c["camp"])),
            "workers": sorted(workers.values(), key=lambda w: -len(w["incidents"]))}
