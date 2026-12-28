"""The only place where priority is calculated.

    Priority = min(10, base + 0.2 x floor(distinct reporters / 5))

    base: Low 3.0, Medium 6.0, High 8.5, immediate danger 10.0
"""
from sqlalchemy.orm import Session

from ..models import LEVELS, Incident, Report, ScoreHistory, utc_now

BASE_SCORES = {"Low": 3.0, "Medium": 6.0, "High": 8.5}
DANGER_SCORE = 10.0
BONUS, REPORTERS_PER_BONUS = 0.2, 5
MEDIUM_FROM, HIGH_FROM = 4.0, 7.0
LEVEL_NAMES = {"Low": "عادي", "Medium": "متوسط", "High": "خطير"}


def calculate(level: str, immediate_danger: bool, distinct_reporters: int) -> dict:
    base = DANGER_SCORE if immediate_danger else BASE_SCORES[level]
    bonus = round(BONUS * (distinct_reporters // REPORTERS_PER_BONUS), 1)
    return {"base_score": base, "repetition_bonus": bonus, "priority_score": round(min(10.0, base + bonus), 1)}


def priority_level(score: float) -> str:
    return "High" if score >= HIGH_FROM else "Medium" if score >= MEDIUM_FROM else "Low"


def report_risk(report: Report) -> tuple[str, bool]:
    """The human correction if there is one, otherwise the automatic result."""
    danger = report.predicted_danger if report.corrected_danger is None else report.corrected_danger
    return report.corrected_level or report.predicted_level, danger


def recalculate(db: Session, incident: Incident, reason: str, now=None) -> bool:
    """Refresh counters and priority from the incident's valid reports. Returns True if priority rose."""
    db.flush()
    reports = db.query(Report).filter_by(incident_id=incident.id, rejected=False).all()
    risks = [report_risk(report) for report in reports]
    level = max((level for level, _ in risks), key=LEVELS.index, default="Low")
    danger = any(danger for _, danger in risks)
    reporters = len({report.reporter_key for report in reports if report.reporter_key})
    old_score, result = incident.priority_score or 0, calculate(level, danger, reporters)
    before = (incident.base_level, incident.base_score, incident.distinct_reporters, incident.priority_score)

    incident.base_level, incident.immediate_danger = level, danger
    incident.report_count, incident.distinct_reporters = len(reports), reporters
    for key, value in result.items():
        setattr(incident, key, value)
    incident.risk_explanation = explain(incident, reports)
    incident.scored_at = incident.updated_at = now = now or utc_now()
    if before != (level, result["base_score"], reporters, result["priority_score"]) or old_score == 0:
        db.add(ScoreHistory(incident_id=incident.id, base_level=level, distinct_reporters=reporters, reason=reason, changed_at=now, **result))
    return result["priority_score"] > old_score


def explain(incident: Incident, reports: list[Report]) -> str:
    if incident.immediate_danger:
        dangers = sorted({d for r in reports for d in (r.assessment or {}).get("dangers", [])})
        text = "خطر فوري" + (f" ({'، '.join(dangers)})" if dangers else "") + ": الدرجة 10 مباشرة."
    else:
        text = f"مستوى الخطورة {LEVEL_NAMES[incident.base_level]}: درجة أساسية {incident.base_score:g}."
    if incident.repetition_bonus and not incident.immediate_danger:
        text += f" أُضيفت {incident.repetition_bonus:g} لأن {incident.distinct_reporters} مواطنين مختلفين أبلغوا عنها."
    policies = sorted({p for r in reports if report_risk(r)[0] == "High" for p in (r.assessment or {}).get("policies", [])})
    if policies:
        text += f" أولوية عليا حسب سياسة المشروع: {'، '.join(policies)}."
    words = [w for r in reports for w in (r.assessment or {}).get("words", [])]
    if words:
        text += " كلمات مؤثرة: " + "، ".join(list(dict.fromkeys(words))[:5]) + "."
    if any(r.corrected_level or r.corrected_danger is not None for r in reports):
        text += " يتضمن تصحيحًا بشريًا موثقًا."
    return text
