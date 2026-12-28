"""In-app notifications for staff."""
from sqlalchemy.orm import Session

from ..models import Incident, Institution, InstitutionCamp, InstitutionCategory, Notification, User


def _send(db: Session, users, incident: Incident, message: str) -> None:
    for (user_id,) in users.with_entities(User.id):
        db.add(Notification(user_id=user_id, incident_id=incident.id, message=message))


def coordinators(db: Session, incident: Incident, message: str) -> None:
    _send(db, db.query(User).filter_by(role="coordinator", camp_id=incident.camp_id, active=True), incident, message)


def institution(db: Session, institution_id: int, incident: Incident, message: str) -> None:
    _send(db, db.query(User).filter_by(institution_id=institution_id, active=True), incident, message)


def interested(db: Session, incident: Incident, message: str) -> None:
    """Institutions that work in this camp and chose this kind of problem."""
    ids = (db.query(InstitutionCamp.institution_id)
           .join(InstitutionCategory, InstitutionCategory.institution_id == InstitutionCamp.institution_id)
           .join(Institution, Institution.id == InstitutionCamp.institution_id)
           .filter(Institution.approval == "Approved", Institution.active.is_(True), InstitutionCamp.camp_id == incident.camp_id, InstitutionCategory.category == incident.category))
    _send(db, db.query(User).filter(User.institution_id.in_(ids), User.active.is_(True)), incident, message)
