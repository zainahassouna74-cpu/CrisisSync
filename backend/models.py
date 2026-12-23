from datetime import datetime, timezone
import secrets
from sqlalchemy import Column, Integer, String, Text, Float, Boolean, DateTime, ForeignKey, UniqueConstraint, Index, text
from .database import Base

def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Camp(Base):
    __tablename__ = "camps"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    location = Column(String(200), nullable=False)
    access_code_hash = Column(String(255), nullable=False)

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False)
    camp_id = Column(Integer, ForeignKey("camps.id"), nullable=True)

class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True)
    tracking_id = Column(String(64), unique=True, nullable=False, default=lambda: secrets.token_urlsafe(24))
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(100), nullable=False)
    camp_id = Column(Integer, ForeignKey("camps.id"), nullable=False)
    severity = Column(Integer, nullable=False)
    urgency = Column(Integer, nullable=False)
    impact = Column(Integer, nullable=False)
    vulnerability = Column(Integer, nullable=False)
    escalation_risk = Column(Integer, nullable=False)
    immediate_danger = Column(Boolean, default=False, nullable=False)
    priority_score = Column(Float, nullable=False)
    suggested_priority = Column(String(20), nullable=False)
    approved_priority = Column(String(20))
    status = Column(String(30), default="Submitted", nullable=False)
    assigned_to = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class IncidentHistory(Base):
    __tablename__ = "incident_history"
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    changed_by = Column(Integer, ForeignKey("users.id"))
    old_status = Column(String(30))
    new_status = Column(String(30), nullable=False)
    notes = Column(Text)
    changed_at = Column(DateTime, default=utc_now)


class IdempotencyRequest(Base):
    __tablename__ = "idempotency_requests"
    id = Column(Integer, primary_key=True)
    key_hash = Column(String(64), unique=True, nullable=False)
    payload_hash = Column(String(64), nullable=False)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=True)
    status = Column(String(30), nullable=False, default="InProgress")
    response_tracking_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    completed_at = Column(DateTime, nullable=True)


class HumanitarianOrganization(Base):
    __tablename__ = "humanitarian_orgs"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    code = Column(String(50), unique=True, nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utc_now)


class OrganizationUser(Base):
    __tablename__ = "organization_users"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    organization_id = Column(Integer, ForeignKey("humanitarian_orgs.id"), nullable=False)
    membership_role = Column(String(30), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "organization_id", name="uq_org_user"),)


class OrganizationCampAuthorization(Base):
    __tablename__ = "organization_camp_authorizations"
    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("humanitarian_orgs.id"), nullable=False)
    camp_id = Column(Integer, ForeignKey("camps.id"), nullable=False)
    __table_args__ = (UniqueConstraint("organization_id", "camp_id", name="uq_org_camp"),)


class OrganizationSpecialty(Base):
    __tablename__ = "organization_specialties"
    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("humanitarian_orgs.id"), nullable=False)
    category = Column(String(100), nullable=False)
    __table_args__ = (UniqueConstraint("organization_id", "category", name="uq_org_specialty"),)


class CoordinationIncidentLink(Base):
    __tablename__ = "coordination_incident_links"
    incident_id = Column(Integer, ForeignKey("incidents.id"), primary_key=True)
    coordination_id = Column(String(64), nullable=False, index=True)


class DuplicateGroup(Base):
    __tablename__ = "duplicate_groups"
    id = Column(Integer, primary_key=True)
    coordination_id = Column(String(64), unique=True, nullable=False)
    status = Column(String(30), nullable=False, default="Active")
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=utc_now)


class DuplicateGroupMember(Base):
    __tablename__ = "duplicate_group_members"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("duplicate_groups.id"), nullable=False)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    __table_args__ = (
        UniqueConstraint("group_id", "incident_id", name="uq_duplicate_member"),
        UniqueConstraint("incident_id", name="uq_duplicate_incident_group"),
    )


class DuplicateDecision(Base):
    __tablename__ = "duplicate_decisions"
    id = Column(Integer, primary_key=True)
    incident_low_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    incident_high_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    decision = Column(String(30), nullable=False)
    decided_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    reason = Column(Text, nullable=False)
    decided_at = Column(DateTime, default=utc_now)
    __table_args__ = (UniqueConstraint("incident_low_id", "incident_high_id", name="uq_duplicate_pair"),)


class IncidentClaim(Base):
    __tablename__ = "incident_claims"
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    coordination_id = Column(String(64), nullable=False)
    organization_id = Column(Integer, ForeignKey("humanitarian_orgs.id"), nullable=False)
    claimed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(30), nullable=False, default="Active")
    claimed_at = Column(DateTime, default=utc_now)
    released_at = Column(DateTime)
    release_reason = Column(Text)
    __table_args__ = (
        Index("uq_active_claim_incident", "incident_id", unique=True,
              sqlite_where=text("status IN ('Active', 'ReleaseRequested')"),
              postgresql_where=text("status IN ('Active', 'ReleaseRequested')")),
        Index("uq_active_claim_coordination", "coordination_id", unique=True,
              sqlite_where=text("status IN ('Active', 'ReleaseRequested')"),
              postgresql_where=text("status IN ('Active', 'ReleaseRequested')")),
    )


class OrganizationTask(Base):
    __tablename__ = "organization_tasks"
    id = Column(Integer, primary_key=True)
    claim_id = Column(Integer, ForeignKey("incident_claims.id"), nullable=False)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    organization_id = Column(Integer, ForeignKey("humanitarian_orgs.id"), nullable=False)
    status = Column(String(30), nullable=False, default="Assigned")
    assigned_to = Column(Integer, ForeignKey("users.id"))
    started_at = Column(DateTime)
    resolved_at = Column(DateTime)
    coordinator_note = Column(Text)

