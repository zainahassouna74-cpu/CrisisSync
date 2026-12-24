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
    full_name = Column(String(120), nullable=True)
    password_hash = Column(String(255), nullable=False)
    auth_version = Column(Integer, nullable=False, default=0, server_default="0")
    role = Column(String(30), nullable=False)
    camp_id = Column(Integer, ForeignKey("camps.id"), nullable=True)

class AccountSecurityAudit(Base):
    __tablename__ = "account_security_audit"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    event_type = Column(String(40), nullable=False)
    details = Column(String(300), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=utc_now)

class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incidents_reference_code", "reference_code", unique=True),)
    id = Column(Integer, primary_key=True)
    tracking_id = Column(String(64), unique=True, nullable=False, default=lambda: secrets.token_urlsafe(24))
    reference_code = Column(String(24))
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
    area = Column(String(120))
    problem_location = Column(String(200))
    occurred_at = Column(DateTime)
    reporter_name_enc = Column(Text)
    reporter_phone_enc = Column(Text)
    reporter_demo_id_enc = Column(Text)
    reporter_residence_area_enc = Column(Text)
    reporter_key = Column(String(64), index=True)
    risk_score = Column(Integer)
    risk_level = Column(String(20))
    risk_explanation = Column(Text)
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


class IncidentCluster(Base):
    __tablename__ = "incident_clusters"
    id = Column(Integer, primary_key=True)
    camp_id = Column(Integer, ForeignKey("camps.id"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    category = Column(String(100), nullable=False)
    area = Column(String(120), nullable=False)
    status = Column(String(30), nullable=False, default="Open")
    first_report_at = Column(DateTime, nullable=False, default=utc_now)
    last_report_at = Column(DateTime, nullable=False, default=utc_now)
    report_count = Column(Integer, nullable=False, default=1)
    distinct_reporters = Column(Integer, nullable=False, default=0)
    risk_score = Column(Integer, nullable=False, default=0)
    risk_level = Column(String(20), nullable=False, default="Low")
    immediate_danger = Column(Boolean, nullable=False, default=False)
    risk_explanation = Column(Text, nullable=False, default="{}")
    organization_id = Column(Integer, ForeignKey("humanitarian_orgs.id"))
    created_at = Column(DateTime, nullable=False, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)


class IncidentClusterMember(Base):
    __tablename__ = "incident_cluster_members"
    id = Column(Integer, primary_key=True)
    cluster_id = Column(Integer, ForeignKey("incident_clusters.id", ondelete="CASCADE"), nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, unique=True)
    linked_by = Column(String(20), nullable=False, default="system")
    similarity = Column(Float, nullable=False, default=1.0)
    linked_at = Column(DateTime, nullable=False, default=utc_now)
    __table_args__ = (UniqueConstraint("cluster_id", "incident_id", name="uq_cluster_member"),)


class RiskScoreHistory(Base):
    __tablename__ = "risk_score_history"
    id = Column(Integer, primary_key=True)
    cluster_id = Column(Integer, ForeignKey("incident_clusters.id", ondelete="CASCADE"), nullable=False, index=True)
    score = Column(Integer, nullable=False)
    level = Column(String(20), nullable=False)
    explanation = Column(Text, nullable=False)
    changed_at = Column(DateTime, nullable=False, default=utc_now)


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id", ondelete="CASCADE"))
    cluster_id = Column(Integer, ForeignKey("incident_clusters.id", ondelete="CASCADE"))
    event_type = Column(String(40), nullable=False)
    title = Column(String(160), nullable=False)
    body = Column(String(500), nullable=False)
    dedupe_key = Column(String(128), nullable=False, unique=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    read_at = Column(DateTime)

