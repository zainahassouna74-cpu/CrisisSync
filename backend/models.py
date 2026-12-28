"""Database tables. A Report is what one citizen sent; an Incident is the real-world problem.
Many reports can belong to one incident, and only the incident has a status, a score and an owner."""
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

ROLES = ("organization", "municipality", "coordinator", "admin")
APPROVALS = ("Pending", "Approved", "Rejected")
KINDS = ("organization", "municipality", "response_team")
LEVELS = ("Low", "Medium", "High")
STATUSES = ("Submitted", "Under Review", "Open", "In Progress", "Resolved", "Closed", "Rejected")
ACTIVE_STATUSES = ("Submitted", "Under Review", "Open", "In Progress")
CLAIMABLE_STATUSES = ("Submitted", "Under Review", "Open")      # help does not wait for the paperwork
CLAIM_STATUSES = ("Active", "ReleaseRequested", "Released", "Resolved")
OWNED = text("status IN ('Active', 'ReleaseRequested')")


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def one_of(column: str, values: tuple, name: str):
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})", name=name)


class Category(Base):
    __tablename__ = "categories"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    municipal: Mapped[bool] = mapped_column(Boolean, default=False)     # municipalities may handle it
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Camp(Base):
    __tablename__ = "camps"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    governorate: Mapped[str] = mapped_column(String(60))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Landmark(Base):
    """Fictional places offered in the report form."""
    __tablename__ = "landmarks"
    __table_args__ = (UniqueConstraint("camp_id", "neighborhood", "name", name="uq_landmark"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id", ondelete="CASCADE"))
    neighborhood: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(150))


class Institution(Base):
    __tablename__ = "institutions"
    __table_args__ = (one_of("kind", KINDS, "ck_institution_kind"),
                      one_of("approval", APPROVALS, "ck_institution_approval"))
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    code: Mapped[str] = mapped_column(String(50), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # An institution that registers itself can do nothing until the system administrator approves it.
    approval: Mapped[str] = mapped_column(String(10), default="Approved")
    about: Mapped[str] = mapped_column(String(500), default="")
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    registered_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    camps: Mapped[list["Camp"]] = relationship(secondary="institution_camps", order_by="Camp.id")
    categories: Mapped[list["Category"]] = relationship(secondary="institution_categories", order_by="Category.code")


class InstitutionCamp(Base):
    """Where an institution is authorized to work."""
    __tablename__ = "institution_camps"
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id", ondelete="CASCADE"), primary_key=True)


class InstitutionCategory(Base):
    """The kinds of problems an institution chose to follow and be notified about."""
    __tablename__ = "institution_categories"
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True)
    category: Mapped[str] = mapped_column(ForeignKey("categories.code"), primary_key=True)


class User(Base):
    """Staff account. Citizens have no accounts; they use a tracking reference."""
    __tablename__ = "users"
    __table_args__ = (
        one_of("role", ROLES, "ck_user_role"),
        # The database itself guarantees that every account has the scope its role needs.
        CheckConstraint("(role IN ('organization', 'municipality') AND institution_id IS NOT NULL AND camp_id IS NULL)"
                        " OR (role = 'coordinator' AND camp_id IS NOT NULL AND institution_id IS NULL)"
                        " OR (role = 'admin' AND camp_id IS NULL AND institution_id IS NULL)", name="ck_user_scope"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    full_name: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    auth_version: Mapped[int] = mapped_column(Integer, default=0)       # raising it ends old sessions
    role: Mapped[str] = mapped_column(String(30))
    camp_id: Mapped[int | None] = mapped_column(ForeignKey("camps.id"))
    institution_id: Mapped[int | None] = mapped_column(ForeignKey("institutions.id"), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    institution: Mapped[Institution | None] = relationship()


class Incident(Base):
    """One real-world problem, shared by all its reports, dashboards and institutions."""
    __tablename__ = "incidents"
    __table_args__ = (
        one_of("status", STATUSES, "ck_incident_status"),
        one_of("base_level", LEVELS, "ck_incident_level"),
        CheckConstraint("priority_score BETWEEN 0 AND 10", name="ck_incident_score"),
        Index("ix_incident_matching", "camp_id", "category", "status"),
        Index("ix_incident_priority", "priority_score"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"))
    category: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    title: Mapped[str] = mapped_column(String(200))
    neighborhood: Mapped[str] = mapped_column(String(120))
    landmark: Mapped[str] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20), default="Submitted")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)      # confirmed by the camp coordinator
    # Set only by services/risk.py
    base_level: Mapped[str] = mapped_column(String(10), default="Low")
    immediate_danger: Mapped[bool] = mapped_column(Boolean, default=False)
    base_score: Mapped[float] = mapped_column(Float, default=0)
    report_count: Mapped[int] = mapped_column(Integer, default=0)
    distinct_reporters: Mapped[int] = mapped_column(Integer, default=0)
    repetition_bonus: Mapped[float] = mapped_column(Float, default=0)
    priority_score: Mapped[float] = mapped_column(Float, default=0)
    risk_explanation: Mapped[str] = mapped_column(Text, default="")
    scored_at: Mapped[datetime | None] = mapped_column(DateTime)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    # A similar incident a coordinator should compare with (resolved earlier, or only partly matching)
    related_incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    first_report_at: Mapped[datetime] = mapped_column(DateTime)
    last_report_at: Mapped[datetime] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    camp: Mapped[Camp] = relationship()
    reports: Mapped[list["Report"]] = relationship(back_populates="incident", passive_deletes="all", order_by="Report.id")
    claims: Mapped[list["Claim"]] = relationship(back_populates="incident", passive_deletes="all", order_by="Claim.id")


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (one_of("predicted_level", LEVELS, "ck_report_predicted"),
                      CheckConstraint("corrected_level IS NULL OR corrected_level IN ('Low', 'Medium', 'High')",
                                      name="ck_report_corrected"))
    id: Mapped[int] = mapped_column(primary_key=True)
    tracking_ref: Mapped[str] = mapped_column(String(64), unique=True)       # random; works like a password
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"))
    category: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    neighborhood: Mapped[str] = mapped_column(String(120))
    location: Mapped[str] = mapped_column(String(200))
    landmark: Mapped[str] = mapped_column(String(150))
    occurred_at: Mapped[datetime] = mapped_column(DateTime)
    # Identity: encrypted text plus a keyed fingerprint that recognises the same citizen
    name_enc: Mapped[str | None] = mapped_column(Text)
    citizen_id_enc: Mapped[str | None] = mapped_column(Text)
    phone_enc: Mapped[str | None] = mapped_column(Text)
    reporter_key: Mapped[str | None] = mapped_column(String(64), index=True)
    # The automatic assessment is never overwritten; a human correction is stored beside it
    predicted_level: Mapped[str] = mapped_column(String(10))
    predicted_danger: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    assessment: Mapped[dict] = mapped_column(JSON, default=dict)
    corrected_level: Mapped[str | None] = mapped_column(String(10))
    corrected_danger: Mapped[bool | None] = mapped_column(Boolean)
    # How it joined its incident
    linked_by: Mapped[str] = mapped_column(String(20), default="system")
    similarity: Mapped[float | None] = mapped_column(Float)
    rejected: Mapped[bool] = mapped_column(Boolean, default=False)
    # Safe retries over weak connections
    request_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    incident: Mapped[Incident] = relationship(back_populates="reports")


class Claim(Base):
    """Ownership of an incident. The partial unique index allows only one owner at a time."""
    __tablename__ = "claims"
    __table_args__ = (one_of("status", CLAIM_STATUSES, "ck_claim_status"),
                      Index("uq_one_owner_per_incident", "incident_id", unique=True, postgresql_where=OWNED))
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    claimed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="Active")
    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    release_reason: Mapped[str | None] = mapped_column(Text)
    incident: Mapped[Incident] = relationship(back_populates="claims")
    institution: Mapped[Institution] = relationship()


class StatusHistory(Base):
    __tablename__ = "status_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    old_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class ScoreHistory(Base):
    __tablename__ = "score_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    base_level: Mapped[str] = mapped_column(String(10))
    base_score: Mapped[float] = mapped_column(Float)
    distinct_reporters: Mapped[int] = mapped_column(Integer)
    repetition_bonus: Mapped[float] = mapped_column(Float)
    priority_score: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(200))
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuditLog(Base):
    """Sensitive actions: account changes, contact views, corrections, deletions."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(50))
    entity: Mapped[str] = mapped_column(String(80), default="")
    details: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
