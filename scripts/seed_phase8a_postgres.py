"""Seed synthetic Phase 8A data into an already migrated isolated PostgreSQL database."""
import os
from datetime import datetime, timedelta
import secrets

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from backend.models import (Base, Camp, User, Incident, IncidentHistory,
                            HumanitarianOrganization, OrganizationUser,
                            OrganizationCampAuthorization, OrganizationSpecialty)
from backend.security import hash_secret


def main():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL explicitly.")
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql":
        raise SystemExit("Phase 8A synthetic seeding requires PostgreSQL.")
    if os.getenv("ALLOW_PHASE8A_SEED") != "1":
        raise SystemExit("Set ALLOW_PHASE8A_SEED=1 for an explicitly isolated target.")

    engine = create_engine(url, pool_pre_ping=True)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        if db.query(Camp).first():
            raise SystemExit("Target already contains camps; refusing to seed.")
        password = hash_secret("Phase8ADemoOnly123!")
        camps = [Camp(name=f"Synthetic Camp {index}", location=f"Synthetic sector {index}",
                      access_code_hash=hash_secret(f"PHASE8-CAMP-{index}"))
                 for index in range(1, 6)]
        db.add_all(camps)
        db.flush()
        for camp in camps:
            db.add(User(username=f"coord_{camp.id}", password_hash=password,
                        role="coordinator", camp_id=camp.id))
            for team_index in range(2):
                db.add(User(username=f"team_{camp.id}_{team_index+1}", password_hash=password,
                            role="team", camp_id=camp.id))
        db.flush()
        organizations = [HumanitarianOrganization(name=f"Synthetic Humanitarian Org {index}",
                                                   code=f"SYN-ORG-{index}", active=True)
                         for index in range(1, 6)]
        db.add_all(organizations)
        db.flush()
        categories = ["Flooding", "Sewage", "Waste", "Shelter", "Other"]
        for index, organization in enumerate(organizations, start=1):
            camp_id = index
            db.add(OrganizationCampAuthorization(organization_id=organization.id, camp_id=camp_id))
            db.add(OrganizationSpecialty(organization_id=organization.id,
                                         category=categories[(index - 1) % len(categories)]))
            org_user = User(username=f"org_{index}", password_hash=password,
                            role="humanitarian_org", camp_id=None)
            db.add(org_user)
            db.flush()
            db.add(OrganizationUser(user_id=org_user.id, organization_id=organization.id,
                                    membership_role="org_admin", active=True))

        status_plan = (["Submitted"] * 25 + ["Verified"] * 20 + ["Assigned"] * 25 +
                       ["In Progress"] * 25 + ["Resolved"] * 20 + ["Closed"] * 20 +
                       ["Rejected"] * 15)
        now = datetime.utcnow()
        for index in range(150):
            camp = camps[index % 5]
            status = status_plan[index]
            values = [3, 3, 3, 3, 3]
            score = sum(value * weight for value, weight in zip(values, [30, 25, 20, 15, 10])) / 100
            incident = Incident(
                tracking_id=secrets.token_urlsafe(24),
                title=f"Synthetic incident {index+1}",
                description="Synthetic deployment display incident.",
                category=categories[index % 5],
                camp_id=camp.id,
                severity=3, urgency=3, impact=3, vulnerability=3, escalation_risk=3,
                immediate_danger=(index % 5 == 0),
                priority_score=score,
                suggested_priority="Medium",
                status=status,
                created_at=now - timedelta(days=index % 30),
            )
            db.add(incident)
            db.flush()
            db.add(IncidentHistory(incident_id=incident.id, old_status=None,
                                   new_status="Submitted", notes="Synthetic seed"))
        db.commit()
    engine.dispose()
    print("Synthetic Phase 8A seed complete.")


if __name__ == "__main__":
    main()
