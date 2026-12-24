"""Explicit local demo seed. Never use these credentials in a public deployment."""
import os
import secrets
from .database import Base, engine, SessionLocal
from .models import Camp, User, Incident, IncidentHistory
from .security import hash_secret
from .guard import is_production
from .main import priority

def seed():
    if is_production():
        raise RuntimeError("Demo seeding is disabled in production.")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.query(Camp).first():
            print("Database already contains camps; seed skipped.")
            return
        demo_password = os.getenv("DEMO_SEED_PASSWORD")
        if not demo_password or len(demo_password) < 12:
            raise RuntimeError("Set a unique DEMO_SEED_PASSWORD of at least 12 characters for local demo seeding.")
        camp_access_code = secrets.token_urlsafe(24)
        camp = Camp(name="Demo Camp A", location="Synthetic location A", access_code_hash=hash_secret(camp_access_code))
        db.add(camp)
        db.flush()
        for name, role in [("coordinator", "coordinator"), ("response", "team")]:
            db.add(User(username=name, password_hash=hash_secret(demo_password), role=role, camp_id=camp.id))
        scenarios = [
            ("Water pooling", "Flooding", "Water is pooling near the walkway."),
            ("Sewage overflow", "Sewage", "Overflow reported near a shared wash area."),
            ("Waste buildup", "Waste", "Waste has accumulated near the collection point."),
            ("Damaged shelter", "Shelter", "A shelter covering needs repair."),
            ("Blocked access", "Other", "A shared access path needs inspection.")
        ]
        for i in range(50):
            title, category, description = scenarios[i % len(scenarios)]
            level = 1 + (i // 5) % 5
            item = Incident(title=f"{title} {i+1}", category=category, description=description,
                camp_id=camp.id, severity=level, urgency=level, impact=level,
                vulnerability=level, escalation_risk=level, immediate_danger=False,
                priority_score=0, suggested_priority="Low", status="Submitted")
            item.priority_score, item.suggested_priority = priority(item)
            db.add(item)
            db.flush()
            db.add(IncidentHistory(incident_id=item.id, new_status="Submitted", notes="Synthetic seed"))
        db.commit()
        print("Created 50 synthetic incidents and local demo accounts.")

if __name__ == "__main__":
    seed()


