"""Decide whether a new report describes an incident we already know.

A report joins an incident only when ALL of these agree:
same camp, same category, same neighborhood, similar landmark, similar text, within 72 hours.
Near matches are never merged; they are shown to the coordinator as a suggestion.
"""
from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import ACTIVE_STATUSES, Incident, Report
from .classifier import rarity
from .text import normalize, similarity, stem

TIME_WINDOW = timedelta(hours=72)
LANDMARK_MATCH = 0.60
TEXT_MATCH = 0.20       # chosen by ml/evaluate_clustering.py
SUGGEST_MATCH = 0.35     # similar text in the same neighborhood, but another landmark
PLACE_WORDS = {"قرب", "بجانب", "جنب", "مقابل", "عند", "خلف", "ورا", "امام", "قدام", "بجوار", "حد", "قريب", "من", "في"}


def place(text: str) -> str:
    return " ".join(stem(word) for word in normalize(text).split() if word not in PLACE_WORDS)


def landmark_similarity(left: str, right: str) -> float:
    a, b = set(place(left).split()), set(place(right).split())
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def compare(report: Report, other: Report) -> dict:
    texts = [f"{r.title} {r.description}" for r in (report, other)]
    return {"near_in_time": abs(report.occurred_at - other.occurred_at) <= TIME_WINDOW,
            "same_neighborhood": place(report.neighborhood) == place(other.neighborhood),
            "landmark": landmark_similarity(report.landmark, other.landmark), "text": similarity(*texts, rarity)}


def is_match(result: dict, text_match: float = TEXT_MATCH) -> bool:
    return (result["near_in_time"] and result["same_neighborhood"]
            and result["landmark"] >= LANDMARK_MATCH and result["text"] >= text_match)


def find_incident(db: Session, report: Report) -> tuple[Incident | None, float | None, Incident | None]:
    """Return (incident to join, similarity, related incident to suggest).

    The caller must hold the camp lock, so two simultaneous reports cannot both create an incident.
    """
    nearby = (db.query(Report).join(Incident, Report.incident_id == Incident.id)
              .filter(Incident.camp_id == report.camp_id, Incident.category == report.category,
                      Incident.status != "Rejected", Report.rejected.is_(False),
                      Report.occurred_at.between(report.occurred_at - TIME_WINDOW, report.occurred_at + TIME_WINDOW))
              .order_by(Report.id.desc()).limit(300).all())
    best, best_text, related, related_rank = None, 0.0, None, 0.0
    for other in nearby:
        result = compare(report, other)
        same_place = result["same_neighborhood"] and result["landmark"] >= LANDMARK_MATCH
        if is_match(result) and other.incident.status in ACTIVE_STATUSES:
            if result["text"] > best_text:
                best, best_text = other.incident, result["text"]
        # Not certain enough to merge (or already resolved): remember it as a suggestion.
        elif same_place or (result["same_neighborhood"] and result["text"] >= SUGGEST_MATCH):
            rank = result["text"] + (1 if same_place else 0)
            if rank > related_rank:
                related, related_rank = other.incident, rank
    return best, (round(best_text, 2) if best else None), (None if best else related)
