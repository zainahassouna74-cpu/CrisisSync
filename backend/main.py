from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
import os
import asyncio
import logging

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError
import hashlib
import re
import json
import secrets
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, field_validator
from sqlalchemy import case, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url
from .database import Base, DATABASE_URL, engine, get_db
from .models import (Camp, User, AccountSecurityAudit, Incident, IncidentHistory, HumanitarianOrganization,
                     OrganizationUser, OrganizationCampAuthorization, OrganizationSpecialty,
                     CoordinationIncidentLink, DuplicateGroup, DuplicateGroupMember,
                     DuplicateDecision, IncidentClaim, OrganizationTask, IdempotencyRequest,
                     IncidentCluster, IncidentClusterMember, RiskScoreHistory, Notification, utc_now)
from .security import DUMMY_HASH, verify_secret, hash_secret, issue_token, read_token
from .guard import security_middleware, BodyLimitMiddleware, is_production
from .backup import backup_sqlite
from .duplicates import similarity, POSSIBLE_THRESHOLD, LIKELY_THRESHOLD
from .nlp import assess_report, cluster_compatibility, distinct_reporter_key, dynamic_risk, normalize_arabic

log = logging.getLogger("crisissync")

async def backup_loop():
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(backup_sqlite)
        except Exception:
            log.exception("Local backup failed")

@asynccontextmanager
async def lifespan(app):
    production = is_production()
    if production:
        if not os.getenv("SESSION_SECRET") or len(os.environ["SESSION_SECRET"]) < 32:
            raise RuntimeError("Production requires a SESSION_SECRET of at least 32 characters.")
        if not DATABASE_URL.startswith("postgresql"):
            raise RuntimeError("Production requires PostgreSQL.")
        if make_url(DATABASE_URL).query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
            raise RuntimeError("Production requires PostgreSQL TLS via sslmode.")
    task = None
    if not production and DATABASE_URL.startswith("sqlite") and os.getenv("LOCAL_BACKUPS", "1") == "1":
        try:
            await asyncio.to_thread(backup_sqlite)
        except RuntimeError:
            log.exception("Initial local backup failed")
        task = asyncio.create_task(backup_loop())
    yield
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

production = is_production()
app = FastAPI(title="CrisisSync API", version="1.0.0", lifespan=lifespan,
              docs_url=None if production else "/docs",
              redoc_url=None if production else "/redoc",
              openapi_url=None if production else "/openapi.json")
# Register BodyLimitMiddleware first so security_middleware wraps it (outermost)
# and enforces rate limits and security headers before body buffering.
app.add_middleware(BodyLimitMiddleware)
app.middleware("http")(security_middleware)
cors_origins = [origin.strip() for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if origin.strip()]
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )
DB = Annotated[Session, Depends(get_db)]
Level = Annotated[int, Field(ge=1, le=5)]
Priority = Literal["Low", "Medium", "High", "Critical"]
Status = Literal["Submitted", "Verified", "Assigned", "In Progress", "Resolved", "Closed", "Rejected"]
Category = Literal["Flooding", "Sewage", "Waste", "Shelter", "WaterShortage", "WaterContamination",
                   "FoodShortage", "MedicalSupplies", "HealthEnvironment", "Power", "Hygiene", "Other"]

class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("username", mode="before")
    @classmethod
    def _strip_username(cls, v):
        return v.strip() if isinstance(v, str) else v

class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=200)
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    username: str | None = Field(default=None, min_length=3, max_length=100)

    @field_validator("full_name", "username", mode="before")
    @classmethod
    def _strip_account_text(cls, value):
        return value.strip() if isinstance(value, str) else value

class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)
    confirm_password: str = Field(min_length=12, max_length=200)

class Report(BaseModel):
    camp_id: int
    access_code: str | None = Field(default=None, min_length=1, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=2000)
    category: Category = "Other"
    area: str | None = Field(default=None, max_length=120)
    problem_location: str | None = Field(default=None, max_length=200)
    occurred_at: datetime | None = None
    reporter_name: str | None = Field(default=None, max_length=120)
    reporter_phone: str | None = Field(default=None, max_length=40)
    reporter_demo_id: str | None = Field(default=None, max_length=64)
    reporter_residence_area: str | None = Field(default=None, max_length=120)
    severity: Level | None = None
    urgency: Level | None = None
    impact: Level | None = None
    vulnerability: Level | None = None
    escalation_risk: Level | None = None
    immediate_danger: bool = False
    website: str = Field(default="", max_length=200)

    @field_validator("access_code", mode="before")
    @classmethod
    def _strip_generated_code_copy_whitespace(cls, value):
        # Neon demo codes are 32-character URL-safe tokens. Remove only outer
        # copy/paste whitespace for that format; preserve provisioned secrets.
        if isinstance(value, str):
            candidate = value.strip()
            if len(candidate) == 32 and re.fullmatch(r"[A-Za-z0-9_-]+", candidate):
                return candidate
        return value

    @field_validator("title", "description", "area", "problem_location", "reporter_name", "reporter_phone",
                     "reporter_demo_id", "reporter_residence_area", mode="before")
    @classmethod
    def _strip_text(cls, v):
        return v.strip() if isinstance(v, str) else v

class Edit(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=3, max_length=2000)
    category: Category | None = None
    severity: Level | None = None
    urgency: Level | None = None
    impact: Level | None = None
    vulnerability: Level | None = None
    escalation_risk: Level | None = None
    immediate_danger: bool | None = None
    approved_priority: Priority | None = None
    status: Status | None = None
    assigned_to: int | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("title", "description", "notes", mode="before")
    @classmethod
    def _strip_optional_text(cls, v):
        return v.strip() if isinstance(v, str) else v

class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    reference_code: str | None = None
    title: str
    description: str
    category: str
    camp_id: int
    severity: int
    urgency: int
    impact: int
    vulnerability: int
    escalation_risk: int
    immediate_danger: bool
    priority_score: float
    suggested_priority: str
    approved_priority: str | None
    status: str
    assigned_to: int | None
    area: str | None = None
    problem_location: str | None = None
    occurred_at: datetime | None = None
    risk_score: int | None = None
    risk_level: str | None = None


class IncidentCreated(IncidentOut):
    """Submission response includes the one-time tracking secret for the reporter."""
    tracking_id: str

class DuplicateReview(BaseModel):
    candidate_id: int
    decision: Literal["confirmed", "rejected"]
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_reason(cls, v):
        return v.strip() if isinstance(v, str) else v


class ClusterSplit(BaseModel):
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_split_reason(cls, value):
        return value.strip() if isinstance(value, str) else value

WEIGHTS = {"severity": 30, "urgency": 25, "impact": 20, "vulnerability": 15, "escalation_risk": 10}
INACTIVE = ("Resolved", "Closed", "Rejected")


def band(score):
    return "Critical" if score >= 4.5 else "High" if score >= 3.5 else "Medium" if score >= 2.5 else "Low"


def priority(item):
    score = sum(getattr(item, key) * weight for key, weight in WEIGHTS.items()) / 100
    return score, "Critical" if item.immediate_danger else band(score)


def explanation(item):
    factors = [{"key": key, "value": getattr(item, key), "weight": weight,
                "points": getattr(item, key) * weight / 100} for key, weight in WEIGHTS.items()]
    peak = max(f["points"] for f in factors)
    active = item.status not in INACTIVE
    urgent = active and item.immediate_danger
    arabic_labels = {
        "severity": "الشدة",
        "urgency": "الإلحاح",
        "impact": "التأثير",
        "vulnerability": "الهشاشة",
        "escalation_risk": "خطر التصاعد",
    }
    arabic_bands = {"Low": "منخفضة", "Medium": "متوسطة", "High": "مرتفعة", "Critical": "حرجة"}
    leaders = [f["key"] for f in factors if f["points"] == peak]
    leader_text = " و".join(arabic_labels[key] for key in leaders)
    band_label = band(item.priority_score)
    summary = (
        f"الدرجة الكلية {item.priority_score:.2f} من 5؛ التصنيف الحسابي {arabic_bands[band_label]}."
        f" العامل الأكثر تأثيرًا: {leader_text} بمساهمة {peak:.2f} نقطة"
        f"{' لكل عامل' if len(leaders) > 1 else ''}."
    )
    if urgent:
        summary += " الخطر الفوري نشط ويجعل الأولوية التشغيلية حرجة رغم اعتماد المنسق لأولوية أخرى."
    return {"factors": factors, "leaders": [f["key"] for f in factors if f["points"] == peak],
            "band": band(item.priority_score), "urgent": urgent,
            "operational": ("Critical" if urgent else item.approved_priority or item.suggested_priority)
                           if active else None,
            "summary_ar": summary}


def current_user(db: DB, authorization: Annotated[str | None, Header()] = None):
    token = authorization[7:] if authorization and authorization[:7].lower() == "bearer " else None
    uid = read_token(token) if token else None
    user = db.get(User, uid) if uid else None
    if user and read_token(token, expected_version=user.auth_version or 0) is None:
        user = None
    if not user or user.role not in {"coordinator", "team", "humanitarian_org"}:
        raise HTTPException(401, "Authentication required")
    return user

UserDep = Annotated[User, Depends(current_user)]

def find_incident(db, incident_id, user):
    item = db.get(Incident, incident_id)
    if not item or item.camp_id != user.camp_id:
        raise HTTPException(404, "Incident not found")
    if user.role == "team" and item.assigned_to != user.id:
        raise HTTPException(403, "Incident not assigned to you")
    return item

def history(db, item, user_id, old, notes=None):
    db.add(IncidentHistory(incident_id=item.id, changed_by=user_id, old_status=old, new_status=item.status, notes=notes))

@app.get("/api/health")
def health(db: DB):
    return {"status": "ok", "project": "CrisisSync"}

@app.get("/api/ready")
def ready(db: DB):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Database unavailable")
    return {"status": "ready", "project": "CrisisSync"}

@app.get("/api/camps")
def camps(db: DB):
    return [{"id": c.id, "name": c.name} for c in db.query(Camp).all()]

@app.post("/api/login")
def login(data: Login, db: DB):
    user = db.query(User).filter_by(username=data.username).first()
    if not user:
        verify_secret(data.password, DUMMY_HASH)
        raise HTTPException(401, "Invalid credentials")
    if not verify_secret(data.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    return {"access_token": issue_token(user.id, user.auth_version or 0), "token_type": "bearer", "role": user.role, "username": user.username}

def _account_audit(db: Session, user: User, event_type: str, details: str = ""):
    db.add(AccountSecurityAudit(user_id=user.id, event_type=event_type, details=details[:300]))

@app.get("/api/account")
def account_profile(db: DB, user: UserDep):
    camp = db.get(Camp, user.camp_id) if user.camp_id is not None else None
    org = db.query(HumanitarianOrganization).join(OrganizationUser,
        OrganizationUser.organization_id == HumanitarianOrganization.id).filter(
        OrganizationUser.user_id == user.id).first() if user.role == "humanitarian_org" else None
    return {"id": user.id, "username": user.username, "full_name": user.full_name,
            "role": user.role, "camp": camp.name if camp else None,
            "organization": org.name if org else None}

@app.put("/api/account")
def update_account(data: AccountUpdate, db: DB, user: UserDep):
    if not verify_secret(data.current_password, user.password_hash):
        raise HTTPException(403, "كلمة المرور الحالية غير صحيحة.")
    changed = []
    if data.username is not None and data.username != user.username:
        duplicate = db.query(User).filter(func.lower(User.username) == data.username.lower(),
                                          User.id != user.id).first()
        if duplicate:
            raise HTTPException(409, "اسم المستخدم مستخدم بالفعل.")
        user.username = data.username
        changed.append("username")
    if data.full_name is not None and data.full_name != user.full_name:
        user.full_name = data.full_name
        changed.append("full_name")
    if not changed:
        raise HTTPException(422, "لم يتم إدخال تغييرات للحفظ.")
    _account_audit(db, user, "account_updated", ",".join(changed))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "اسم المستخدم مستخدم بالفعل.")
    return {"updated": changed}

@app.post("/api/account/password")
def change_account_password(data: PasswordChange, db: DB, user: UserDep):
    if not verify_secret(data.current_password, user.password_hash):
        raise HTTPException(403, "كلمة المرور الحالية غير صحيحة.")
    if data.new_password != data.confirm_password:
        raise HTTPException(422, "تأكيد كلمة المرور الجديدة غير مطابق.")
    password = data.new_password
    if (len(password) < 12 or not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password)
            or not re.search(r"\d", password) or not re.search(r"[^A-Za-z0-9]", password)):
        raise HTTPException(422, "استخدم 12 حرفًا على الأقل مع أحرف كبيرة وصغيرة ورقم ورمز.")
    user.password_hash = hash_secret(password)
    user.auth_version = (user.auth_version or 0) + 1
    _account_audit(db, user, "password_changed", "sessions_revoked")
    db.commit()
    return {"changed": True, "reauthentication_required": True}

@app.post("/api/logout")
def secure_logout(db: DB, user: UserDep):
    user.auth_version = (user.auth_version or 0) + 1
    _account_audit(db, user, "logout", "sessions_revoked")
    db.commit()
    return {"logged_out": True}

@app.get("/api/me")
def me(user: UserDep):
    return {"id": user.id, "role": user.role, "camp_id": user.camp_id}

@app.get("/api/teams")
def teams(db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    return [{"id": u.id, "username": u.username} for u in db.query(User).filter_by(camp_id=user.camp_id, role="team")]


def organization_for_user(db, user):
    if user.role != "humanitarian_org":
        return None
    membership = db.query(OrganizationUser).filter_by(user_id=user.id, active=True).first()
    if not membership:
        raise HTTPException(403, "Organization membership required")
    organization = db.get(HumanitarianOrganization, membership.organization_id)
    if not organization or not organization.active:
        raise HTTPException(403, "Organization inactive")
    return organization, membership


def coordination_id_for(db, incident):
    link = db.query(CoordinationIncidentLink).filter_by(incident_id=incident.id).first()
    if link:
        return link.coordination_id
    coordination_id = f"incident-{incident.id}"
    db.add(CoordinationIncidentLink(incident_id=incident.id, coordination_id=coordination_id))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        link = db.query(CoordinationIncidentLink).filter_by(incident_id=incident.id).first()
        if not link:
            raise
        return link.coordination_id
    return coordination_id


SPECIALTY_COMPATIBILITY = {
    "WaterShortage": ("Sewage", "Flooding", "Other"),
    "WaterContamination": ("Sewage", "Other"),
    "FoodShortage": ("Other",), "MedicalSupplies": ("Other",),
    "HealthEnvironment": ("Sewage", "Other"), "Power": ("Other",), "Hygiene": ("Sewage", "Other"),
}


def organization_specialty_matches(db, organization_id, category):
    supported = (category,) + SPECIALTY_COMPATIBILITY.get(category, ())
    return db.query(OrganizationSpecialty).filter(OrganizationSpecialty.organization_id == organization_id,
        OrganizationSpecialty.category.in_(supported)).first() is not None


def org_claim_allowed(db, organization, incident):
    if incident.status != "Verified" or incident.assigned_to is not None:
        return False, "البلاغ غير متاح للاستلام"
    if not db.query(OrganizationCampAuthorization).filter_by(
            organization_id=organization.id, camp_id=incident.camp_id).first():
        return False, "المؤسسة غير مخولة لهذا المخيم"
    if not organization_specialty_matches(db, organization.id, incident.category):
        return False, "الفئة خارج تخصص المؤسسة"
    return True, None


@app.get("/api/org/me")
def org_me(db: DB, user: UserDep):
    organization, membership = organization_for_user(db, user)
    specialties = [row.category for row in db.query(OrganizationSpecialty).filter_by(
        organization_id=organization.id).all()]
    authorized_camps = db.query(Camp).join(
        OrganizationCampAuthorization,
        OrganizationCampAuthorization.camp_id == Camp.id,
    ).filter(OrganizationCampAuthorization.organization_id == organization.id).all()
    return {
        "organization": {"id": organization.id, "name": organization.name, "code": organization.code},
        "membership_role": membership.membership_role,
        "specialties": specialties,
        "authorized_camps": [{"id": camp.id, "name": camp.name} for camp in authorized_camps],
    }


@app.get("/api/org/dashboard")
def org_dashboard(db: DB, user: UserDep):
    organization, _ = organization_for_user(db, user)
    specialty_categories = [row.category for row in db.query(OrganizationSpecialty).filter_by(
        organization_id=organization.id).all()]
    camps = [row.camp_id for row in db.query(OrganizationCampAuthorization).filter_by(
        organization_id=organization.id).all()]
    claims = db.query(IncidentClaim).filter_by(organization_id=organization.id).all()
    claim_incident_ids = [claim.incident_id for claim in claims]
    incidents = db.query(Incident).filter(Incident.camp_id.in_(camps)).all()
    available = []
    active_claims = []
    resolved = []
    for claim in claims:
        item = db.get(Incident, claim.incident_id)
        if not item:
            continue
        row = {"claim_id": claim.id, "incident_id": item.id, "title": item.title,
               "category": item.category, "status": item.status,
               "priority": item.approved_priority or item.suggested_priority,
               "immediate_danger": item.immediate_danger,
               "camp_id": item.camp_id,
               "camp_name": db.get(Camp, item.camp_id).name if db.get(Camp, item.camp_id) else "",
               "created_at": item.created_at,
               "claim_status": claim.status}
        if claim.status == "Active" or claim.status == "ReleaseRequested":
            active_claims.append(row)
        elif claim.status == "Resolved":
            resolved.append(row)
    active_incident_ids = {claim.incident_id for claim in claims if claim.status in {"Active", "ReleaseRequested"}}
    for item in incidents:
        allowed, _ = org_claim_allowed(db, organization, item)
        if allowed and item.id not in active_incident_ids:
            coordination_id = coordination_id_for(db, item)
            active_coord_claim = db.query(IncidentClaim).filter(
                IncidentClaim.status.in_(["Active", "ReleaseRequested"]),
                ((IncidentClaim.incident_id == item.id) |
                 (IncidentClaim.coordination_id == coordination_id))
            ).first()
            if not active_coord_claim:
                available.append({"incident_id": item.id, "title": item.title, "category": item.category,
                                  "status": item.status,
                                  "priority": item.approved_priority or item.suggested_priority,
                                  "immediate_danger": item.immediate_danger,
                                  "camp_id": item.camp_id,
                                  "camp_name": db.get(Camp, item.camp_id).name if db.get(Camp, item.camp_id) else "",
                                  "created_at": item.created_at})
    total = len(claims)
    completed = len(resolved)
    return {"available": available, "active": active_claims, "resolved": resolved,
            "metrics": {"claimed": total, "completed": completed,
                        "completion_rate": round(completed * 100 / total, 1) if total else 0}}


@app.post("/api/org/incidents/{incident_id}/claim")
def claim_incident(incident_id: int, db: DB, user: UserDep):
    organization, _ = organization_for_user(db, user)
    item = db.get(Incident, incident_id)
    if not item:
        raise HTTPException(404, "Incident not found")
    allowed, reason = org_claim_allowed(db, organization, item)
    if not allowed:
        raise HTTPException(409, reason)
    if DATABASE_URL.startswith("sqlite"):
        db.rollback()
        db.execute(text("BEGIN IMMEDIATE"))
        item = db.get(Incident, incident_id)
        allowed, reason = org_claim_allowed(db, organization, item)
        if not allowed:
            raise HTTPException(409, reason)
    coordination_id = coordination_id_for(db, item)
    active = db.query(IncidentClaim).filter(
        IncidentClaim.status.in_(["Active", "ReleaseRequested"]),
        ((IncidentClaim.incident_id == item.id) | (IncidentClaim.coordination_id == coordination_id))
    ).first()
    if active:
        raise HTTPException(409, "Incident or coordination ID already claimed")
    claim = IncidentClaim(incident_id=item.id, coordination_id=coordination_id,
                          organization_id=organization.id, claimed_by=user.id, status="Active")
    db.add(claim)
    db.flush()
    task = OrganizationTask(claim_id=claim.id, incident_id=item.id,
                            organization_id=organization.id, status="Assigned")
    db.add(task)
    if coordination_id.startswith("cluster-"):
        cluster_id = coordination_id.removeprefix("cluster-")
        if cluster_id.isdigit() and (cluster := db.get(IncidentCluster, int(cluster_id))):
            cluster.organization_id = organization.id
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Incident or coordination ID already claimed")
    return {"claim_id": claim.id, "coordination_id": coordination_id}


@app.post("/api/org/clusters/{cluster_id}/claim")
def claim_cluster(cluster_id: int, db: DB, user: UserDep):
    cluster = db.get(IncidentCluster, cluster_id)
    if not cluster:
        raise HTTPException(404, "Incident cluster not found")
    org_cluster_access(db, user, cluster)
    member = db.query(Incident).join(IncidentClusterMember,
        IncidentClusterMember.incident_id == Incident.id).filter(
        IncidentClusterMember.cluster_id == cluster.id, Incident.status == "Verified",
        Incident.assigned_to.is_(None)).order_by(Incident.created_at).first()
    if not member:
        raise HTTPException(409, "Incident cluster has no reports")
    return claim_incident(member.id, db, user)


def organization_claim(db, claim_id, user):
    organization, _ = organization_for_user(db, user)
    claim = db.get(IncidentClaim, claim_id)
    if not claim or claim.organization_id != organization.id:
        raise HTTPException(404, "Claim not found")
    return organization, claim


@app.get("/api/org/incidents/{incident_id}")
def org_incident_detail(incident_id: int, db: DB, user: UserDep):
    organization, _ = organization_for_user(db, user)
    item = db.get(Incident, incident_id)
    if not item:
        raise HTTPException(404, "Incident not found")
    allowed, _ = org_claim_allowed(db, organization, item)
    own_claim = db.query(IncidentClaim).filter(
        IncidentClaim.incident_id == item.id,
        IncidentClaim.organization_id == organization.id,
        IncidentClaim.status != "Released",
    ).first()
    if not allowed and not own_claim:
        raise HTTPException(404, "Incident not available to organization")
    if not db.query(OrganizationCampAuthorization).filter_by(
            organization_id=organization.id, camp_id=item.camp_id).first():
        raise HTTPException(404, "Incident not available to organization")
    if not organization_specialty_matches(db, organization.id, item.category):
        raise HTTPException(404, "Incident not available to organization")
    camp = db.get(Camp, item.camp_id)
    return {
        "id": item.id,
        "title": item.title,
        "description": item.description,
        "category": item.category,
        "camp_id": item.camp_id,
        "camp_name": camp.name if camp else "",
        "status": item.status,
        "priority": item.approved_priority or item.suggested_priority,
        "immediate_danger": item.immediate_danger,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def org_cluster_access(db, user, cluster):
    organization, _ = organization_for_user(db, user)
    camp_ok = db.query(OrganizationCampAuthorization).filter_by(
        organization_id=organization.id, camp_id=cluster.camp_id).first()
    if not camp_ok or not organization_specialty_matches(db, organization.id, cluster.category):
        raise HTTPException(404, "Incident cluster not available to organization")
    return organization


@app.get("/api/org/clusters")
def org_clusters(db: DB, user: UserDep):
    organization, _ = organization_for_user(db, user)
    camps = {row.camp_id for row in db.query(OrganizationCampAuthorization).filter_by(
        organization_id=organization.id).all()}
    specialties = {row.category for row in db.query(OrganizationSpecialty).filter_by(
        organization_id=organization.id).all()}
    clusters = db.query(IncidentCluster).filter(IncidentCluster.camp_id.in_(camps),
        IncidentCluster.status != "Empty").order_by(
        IncidentCluster.risk_score.desc(), IncidentCluster.last_report_at.desc()).all() if camps else []
    result = []
    for cluster in clusters:
        if not organization_specialty_matches(db, organization.id, cluster.category):
            continue
        camp = db.get(Camp, cluster.camp_id)
        members = db.query(Incident).join(IncidentClusterMember,
            IncidentClusterMember.incident_id == Incident.id).filter(
            IncidentClusterMember.cluster_id == cluster.id).order_by(Incident.created_at).all()
        claim = db.query(IncidentClaim).filter_by(coordination_id=f"cluster-{cluster.id}").filter(
            IncidentClaim.status.in_(["Active", "ReleaseRequested", "Resolved"])).first()
        member = next((row for row in members if row.status == "Verified" and row.assigned_to is None),
                      members[0] if members else None)
        eligible = bool(member and org_claim_allowed(db, organization, member)[0])
        result.append({"id": cluster.id, "incident_id": member.id if member else None,
            "title": cluster.title, "category": cluster.category, "area": cluster.area,
            "camp_id": cluster.camp_id, "camp_name": camp.name if camp else "",
            "report_count": cluster.report_count, "distinct_reporters": cluster.distinct_reporters,
            "risk_score": cluster.risk_score, "risk_level": cluster.risk_level,
            "immediate_danger": cluster.immediate_danger,
            "risk_explanation": json.loads(cluster.risk_explanation or "{}"), "status": cluster.status,
            "first_report_at": cluster.first_report_at, "last_report_at": cluster.last_report_at,
            "claim_id": claim.id if claim and claim.organization_id == organization.id else None,
            "claimed_by_other": bool(claim and claim.organization_id != organization.id),
            "eligible": eligible,
            "claim_status": claim.status if claim and claim.organization_id == organization.id else None})
    return result


@app.get("/api/org/clusters/{cluster_id}/timeline")
def org_cluster_timeline(cluster_id: int, db: DB, user: UserDep):
    cluster = db.get(IncidentCluster, cluster_id)
    if not cluster:
        raise HTTPException(404, "Incident cluster not found")
    org_cluster_access(db, user, cluster)
    member_ids = [row.incident_id for row in db.query(IncidentClusterMember).filter_by(
        cluster_id=cluster.id).all()]
    events = [{"type": "report", "at": cluster.first_report_at, "label": "وصول أول بلاغ"}]
    for event in db.query(IncidentHistory).filter(IncidentHistory.incident_id.in_(member_ids)).all() if member_ids else []:
        if event.old_status != event.new_status:
            events.append({"type": "status", "at": event.changed_at,
                           "label": f"تغيرت الحالة إلى {event.new_status}"})
    for incident in db.query(Incident).filter(Incident.id.in_(member_ids)).all() if member_ids else []:
        if incident.created_at and incident.created_at != cluster.first_report_at:
            events.append({"type": "report", "at": incident.created_at, "label": "وصل بلاغ مرتبط جديد"})
    for risk in db.query(RiskScoreHistory).filter_by(cluster_id=cluster.id).all():
        events.append({"type": "risk", "at": risk.changed_at,
                       "label": f"درجة الخطورة {risk.score}/100 · {risk.level}"})
    claim = db.query(IncidentClaim).filter_by(coordination_id=f"cluster-{cluster.id}").filter(
        IncidentClaim.status.in_(["Active", "ReleaseRequested", "Resolved"])).first()
    if claim:
        events.append({"type": "claim", "at": claim.claimed_at, "label": "تم استلام الحادثة من مؤسسة"})
    return sorted(events, key=lambda row: row["at"] or datetime.min)


@app.get("/api/org/incidents/{incident_id}/contact")
def org_incident_contact(incident_id: int, db: DB, user: UserDep):
    organization, _ = organization_for_user(db, user)
    item = db.get(Incident, incident_id)
    if not item:
        raise HTTPException(404, "Incident not found")
    claim = db.query(IncidentClaim).filter_by(incident_id=item.id, organization_id=organization.id,
        status="Active").first()
    if not claim:
        raise HTTPException(404, "Contact is available only to the active response owner")
    contact = decrypt_reporter_contact(item)
    history(db, item, user.id, item.status, "Reporter contact viewed by active organization responder")
    db.commit()
    return contact


@app.get("/api/coordinator/incidents/{incident_id}/contact")
def coordinator_incident_contact(incident_id: int, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    item = find_incident(db, incident_id, user)
    contact = decrypt_reporter_contact(item)
    history(db, item, user.id, item.status, "Reporter contact viewed by coordinator")
    db.commit()
    return contact


@app.get("/api/coordinator/clusters")
def coordinator_clusters(db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    rows = db.query(IncidentCluster).filter(IncidentCluster.camp_id == user.camp_id,
        IncidentCluster.status != "Empty").order_by(
        IncidentCluster.risk_score.desc(), IncidentCluster.last_report_at.desc()).all()
    return [{"id": row.id, "title": row.title, "category": row.category, "area": row.area,
        "report_count": row.report_count, "distinct_reporters": row.distinct_reporters,
        "risk_score": row.risk_score, "risk_level": row.risk_level,
        "immediate_danger": row.immediate_danger, "risk_explanation": json.loads(row.risk_explanation or "{}"),
        "members": [member.incident_id for member in db.query(IncidentClusterMember).filter_by(cluster_id=row.id).all()]}
        for row in rows]


@app.get("/api/coordinator/clusters/{cluster_id}/timeline")
def coordinator_cluster_timeline(cluster_id: int, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    cluster = db.get(IncidentCluster, cluster_id)
    if not cluster or cluster.camp_id != user.camp_id:
        raise HTTPException(404, "Incident cluster not found")
    rows = db.query(RiskScoreHistory).filter_by(cluster_id=cluster_id).order_by(RiskScoreHistory.changed_at).all()
    return [{"score": row.score, "level": row.level, "changed_at": row.changed_at} for row in rows]


def decrypt_reporter_contact(item):
    fields = {"name": item.reporter_name_enc, "phone": item.reporter_phone_enc,
              "demo_id": item.reporter_demo_id_enc,
              "residence_area": item.reporter_residence_area_enc}
    if not any(fields.values()):
        return {key: None for key in fields}
    try:
        from cryptography.fernet import Fernet
        cipher = Fernet(os.getenv("PII_ENCRYPTION_KEY", "").encode("ascii"))
        return {key: cipher.decrypt(value.encode()).decode() if value else None
                for key, value in fields.items()}
    except Exception:
        raise HTTPException(503, "بيانات التواصل غير متاحة بأمان.")


@app.get("/api/notifications")
def notifications(db: DB, user: UserDep):
    rows = db.query(Notification).filter_by(user_id=user.id).order_by(Notification.created_at.desc()).limit(50).all()
    return {"unread": sum(row.read_at is None for row in rows), "items": [
        {"id": row.id, "type": row.event_type, "title": row.title, "body": row.body,
         "incident_id": row.incident_id, "cluster_id": row.cluster_id,
         "created_at": row.created_at, "read": row.read_at is not None} for row in rows]}


@app.post("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, db: DB, user: UserDep):
    row = db.get(Notification, notification_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    row.read_at = row.read_at or utc_now()
    db.commit()
    return {"id": row.id, "read": True}


@app.post("/api/notifications/read-all")
def mark_all_notifications_read(db: DB, user: UserDep):
    db.query(Notification).filter_by(user_id=user.id, read_at=None).update({Notification.read_at: utc_now()})
    db.commit()
    return {"read": True}


@app.post("/api/coordinator/clusters/{cluster_id}/split/{incident_id}")
def split_cluster_member(cluster_id: int, incident_id: int, data: ClusterSplit, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    cluster = db.get(IncidentCluster, cluster_id)
    item = find_incident(db, incident_id, user)
    member = db.query(IncidentClusterMember).filter_by(cluster_id=cluster_id, incident_id=incident_id).first()
    if not cluster or cluster.camp_id != user.camp_id or not member:
        raise HTTPException(404, "Cluster member not found")
    active_claim = db.query(IncidentClaim).filter_by(coordination_id=f"cluster-{cluster_id}").filter(
        IncidentClaim.status.in_(["Active", "ReleaseRequested"])).first()
    if active_claim:
        raise HTTPException(409, "Release or reassign the active response before splitting this cluster")
    db.delete(member)
    db.flush()
    recalculate_cluster(db, cluster)
    new_cluster = IncidentCluster(camp_id=item.camp_id, title=item.title, category=item.category,
        area=item.area or item.problem_location or "غير محددة", status="Open",
        first_report_at=item.created_at, last_report_at=item.created_at,
        report_count=1, distinct_reporters=1 if item.reporter_key else 0,
        risk_score=item.risk_score or 0, risk_level=item.risk_level or "Low",
        immediate_danger=item.immediate_danger, risk_explanation=item.risk_explanation or "{}",
        created_at=utc_now(), updated_at=utc_now())
    db.add(new_cluster)
    db.flush()
    db.add(IncidentClusterMember(cluster_id=new_cluster.id, incident_id=item.id,
        linked_by="coordinator", similarity=0, linked_at=utc_now()))
    link = db.query(CoordinationIncidentLink).filter_by(incident_id=item.id).first()
    if link:
        link.coordination_id = f"cluster-{new_cluster.id}"
    else:
        db.add(CoordinationIncidentLink(incident_id=item.id, coordination_id=f"cluster-{new_cluster.id}"))
    db.add(IncidentHistory(incident_id=item.id, changed_by=user.id, old_status=item.status,
        new_status=item.status, notes=f"Cluster split: {cluster_id} -> {new_cluster.id} | {data.reason}"))
    db.commit()
    return {"cluster_id": new_cluster.id, "incident_id": item.id}


@app.post("/api/org/claims/{claim_id}/start")
def start_org_task(claim_id: int, db: DB, user: UserDep):
    _, claim = organization_claim(db, claim_id, user)
    if claim.status != "Active":
        raise HTTPException(409, "Claim is not active")
    task = db.query(OrganizationTask).filter_by(claim_id=claim_id).first()
    if not task:
        raise HTTPException(404, "Organization task not found")
    task.status = "In Progress"
    task.started_at = task.started_at or utc_now()
    incident = db.get(Incident, claim.incident_id)
    if claim.coordination_id.startswith("cluster-"):
        cluster_id = claim.coordination_id.removeprefix("cluster-")
        if cluster_id.isdigit() and (cluster := db.get(IncidentCluster, int(cluster_id))):
            cluster.status = "In Progress"
    if incident and incident.status == "Verified":
        old_status = incident.status
        incident.status = "In Progress"
        history(db, incident, user.id, old_status, "Organization task started")
    db.commit()
    return {"claim_id": claim_id, "status": task.status}


@app.post("/api/org/claims/{claim_id}/resolve")
def resolve_org_task(claim_id: int, db: DB, user: UserDep):
    _, claim = organization_claim(db, claim_id, user)
    if claim.status != "Active":
        raise HTTPException(409, "Claim is not active")
    task = db.query(OrganizationTask).filter_by(claim_id=claim_id).first()
    task.status = "Resolved"
    task.resolved_at = utc_now()
    claim.status = "Resolved"
    if claim.coordination_id.startswith("cluster-"):
        cluster_id = claim.coordination_id.removeprefix("cluster-")
        if cluster_id.isdigit() and (cluster := db.get(IncidentCluster, int(cluster_id))):
            cluster.status = "Resolved"
    incident = db.get(Incident, claim.incident_id)
    if incident and incident.status != "Resolved":
        old_status = incident.status
        incident.status = "Resolved"
        history(db, incident, user.id, old_status, "Organization task resolved")
    db.commit()
    return {"claim_id": claim_id, "status": "Resolved"}


@app.post("/api/org/claims/{claim_id}/release-request")
def request_org_release(claim_id: int, db: DB, user: UserDep, reason: str):
    _, claim = organization_claim(db, claim_id, user)
    if claim.status != "Active":
        raise HTTPException(409, "Claim is not active")
    if not reason.strip():
        raise HTTPException(422, "Release reason required")
    claim.status = "ReleaseRequested"
    claim.release_reason = reason.strip()
    task = db.query(OrganizationTask).filter_by(claim_id=claim_id).first()
    task.coordinator_note = reason.strip()
    db.commit()
    return {"claim_id": claim_id, "status": claim.status}


@app.post("/api/coordinator/claims/{claim_id}/approve-release")
def approve_org_release(claim_id: int, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    claim = db.get(IncidentClaim, claim_id)
    if not claim or claim.status != "ReleaseRequested":
        raise HTTPException(404, "Release request not found")
    claim.status = "Released"
    claim.released_at = utc_now()
    if claim.coordination_id.startswith("cluster-"):
        cluster_id = claim.coordination_id.removeprefix("cluster-")
        if cluster_id.isdigit() and (cluster := db.get(IncidentCluster, int(cluster_id))):
            cluster.organization_id = None
            cluster.status = "Open"
    db.commit()
    return {"claim_id": claim_id, "status": "Released"}

def report_payload_hash(data: Report):
    payload = data.model_dump(mode="json", exclude={
        "access_code", "website", "reporter_name", "reporter_phone",
        "reporter_demo_id", "reporter_residence_area"})
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def incident_matches_payload(item, data: Report):
    # Legacy rows may contain server-owned severity fields that the new citizen
    # API intentionally leaves unset. Compare only fields the caller supplied.
    excluded = {"access_code", "website", "reporter_name", "reporter_phone",
                "reporter_demo_id", "reporter_residence_area"}
    supplied = data.model_fields_set - excluded
    payload = data.model_dump(include=supplied)
    return all(getattr(item, key, None) == value for key, value in payload.items())


def build_incident(data: Report, *, legacy: bool):
    if data.website.strip():
        raise HTTPException(400, "تعذر قبول البلاغ.")
    values = data.model_dump(exclude={"access_code", "website", "reporter_name", "reporter_phone",
                                     "reporter_demo_id", "reporter_residence_area"})
    analysis = assess_report(data.title, data.description, data.category)
    if not legacy:
        values.update({key: analysis[key] for key in
                       ("severity", "urgency", "impact", "vulnerability", "escalation_risk", "immediate_danger")})
        if values["category"] == "Other" and analysis["category"] != "Other":
            values["category"] = analysis["category"]
    else:
        for key in ("severity", "urgency", "impact", "vulnerability", "escalation_risk"):
            values[key] = values[key] or 3
    name, phone = data.reporter_name, data.reporter_phone
    demo_id, residence_area = data.reporter_demo_id, data.reporter_residence_area
    if name or phone or demo_id or residence_area:
        key = os.getenv("PII_ENCRYPTION_KEY", "")
        try:
            from cryptography.fernet import Fernet
            cipher = Fernet(key.encode("ascii"))
            values["reporter_name_enc"] = cipher.encrypt(name.encode()).decode() if name else None
            values["reporter_phone_enc"] = cipher.encrypt(phone.encode()).decode() if phone else None
            values["reporter_demo_id_enc"] = cipher.encrypt(demo_id.encode()).decode() if demo_id else None
            values["reporter_residence_area_enc"] = cipher.encrypt(residence_area.encode()).decode() if residence_area else None
        except (ValueError, UnicodeError, ImportError) as exc:
            # Log only the exception class. Never include the configured key or contact data.
            log.error("Reporter contact encryption unavailable (%s)", type(exc).__name__)
            raise HTTPException(503, "ميزة بيانات التواصل غير مهيأة للحفظ الآمن.")
        if phone or demo_id:
            hmac_key = os.getenv("REPORTER_HASH_KEY", "")
            if not hmac_key:
                log.error("Reporter HMAC configuration unavailable (ValueError)")
                raise HTTPException(503, "ميزة تقدير المبلغين غير مهيأة بأمان.")
            # New citizen reports use the normalized phone HMAC. The optional
            # demo ID remains accepted only for compatibility with old clients.
            values["reporter_key"] = distinct_reporter_key(
                phone if phone else demo_id, secret=hmac_key,
                kind="phone" if phone else "demo_id")
    values.update(priority_score=0, suggested_priority="Low", status="Submitted",
                  tracking_id=secrets.token_urlsafe(32))
    baseline_risk = dynamic_risk(severity=values["severity"], urgency=values["urgency"],
        distinct_reporters=0, impact=values["impact"], continuity=1,
        immediate_danger=values["immediate_danger"])
    values.update(risk_score=baseline_risk["score"], risk_level=baseline_risk["level"],
                  risk_explanation=json.dumps(baseline_risk, ensure_ascii=False))
    item = Incident(**values)
    item.priority_score, item.suggested_priority = priority(item)
    return item


def _report_text(item):
    return f"{item.title} {item.description}"


def update_incident_cluster(db, item, user=None):
    """Link only same-camp/category/normalized-area reports within 72h and text threshold."""
    report_time = item.created_at or utc_now()
    event_time = item.occurred_at or report_time
    area = normalize_arabic(item.area or item.problem_location or "")
    selected, selected_score = None, 0.0
    candidates = db.query(IncidentCluster).filter_by(camp_id=item.camp_id, category=item.category).order_by(
        IncidentCluster.last_report_at.desc()).limit(100).all()
    for candidate in candidates:
        if normalize_arabic(candidate.area) != area or not area:
            continue
        member = db.query(Incident).join(IncidentClusterMember,
            IncidentClusterMember.incident_id == Incident.id).filter(
            IncidentClusterMember.cluster_id == candidate.id).order_by(Incident.created_at).first()
        if not member:
            continue
        match = cluster_compatibility(camp_id=item.camp_id, other_camp_id=member.camp_id,
            category=item.category, other_category=member.category, area=item.area or item.problem_location or "",
            other_area=member.area or member.problem_location or "", text=_report_text(item),
            other_text=_report_text(member), occurred_at=event_time,
            other_occurred_at=member.occurred_at or member.created_at,
            problem_location=item.problem_location, other_problem_location=member.problem_location)
        if match["eligible"] and match["text_similarity"] > selected_score:
            selected, selected_score = candidate, match["text_similarity"]
    created_cluster = selected is None
    if selected is None:
        selected = IncidentCluster(camp_id=item.camp_id, title=item.title, category=item.category,
            area=item.area or item.problem_location or "غير محددة", status="Open",
            first_report_at=report_time, last_report_at=report_time, report_count=0, distinct_reporters=0,
            created_at=utc_now(), updated_at=utc_now())
        db.add(selected)
        db.flush()
    existing = db.query(IncidentClusterMember).filter_by(incident_id=item.id).first()
    if not existing:
        db.add(IncidentClusterMember(cluster_id=selected.id, incident_id=item.id,
                                     linked_by="system", similarity=selected_score or 1.0))
        selected.report_count += 1
        # SessionLocal uses autoflush=False in the real application. Flush the
        # new membership before aggregating so this report contributes to
        # distinct reporters and risk in the same transaction.
        db.flush()
    selected.last_report_at = report_time
    if item.immediate_danger:
        selected.immediate_danger = True
    members = db.query(Incident).join(IncidentClusterMember,
        IncidentClusterMember.incident_id == Incident.id).filter(
        IncidentClusterMember.cluster_id == selected.id).all()
    reporter_keys = {member.reporter_key for member in members if member.reporter_key}
    selected.distinct_reporters = len(reporter_keys)
    assessment = dynamic_risk(severity=max((m.severity for m in members), default=3),
        urgency=max((m.urgency for m in members), default=3), distinct_reporters=len(reporter_keys),
        impact=max((m.impact for m in members), default=3),
        continuity=min(5, 1 + max(0, len(members) - 1) // 3), immediate_danger=selected.immediate_danger)
    old_score, old_level = selected.risk_score, selected.risk_level
    selected.risk_score, selected.risk_level = assessment["score"], assessment["level"]
    selected.risk_explanation = json.dumps(assessment, ensure_ascii=False)
    selected.updated_at = utc_now()
    coordination_id = f"cluster-{selected.id}"
    link = db.query(CoordinationIncidentLink).filter_by(incident_id=item.id).first()
    if link:
        link.coordination_id = coordination_id
    else:
        db.add(CoordinationIncidentLink(incident_id=item.id, coordination_id=coordination_id))
    if created_cluster or old_score != selected.risk_score or old_level != selected.risk_level:
        db.add(RiskScoreHistory(cluster_id=selected.id, score=selected.risk_score,
            level=selected.risk_level, explanation=selected.risk_explanation, changed_at=utc_now()))
    db.flush()
    # Persist one scoped, deduplicated notification per relevant organization account.
    org_ids = [row.organization_id for row in db.query(OrganizationCampAuthorization).filter_by(
        camp_id=item.camp_id).all()]
    for org_id in org_ids:
        if not organization_specialty_matches(db, org_id, item.category):
            continue
        users = db.query(OrganizationUser).filter_by(organization_id=org_id, active=True).all()
        for membership in users:
            kind = "risk_escalated" if old_score and selected.risk_score >= old_score + 15 else "new_report"
            dedupe = f"{kind}:{selected.id}:{item.id}:{membership.user_id}"
            if not db.query(Notification).filter_by(dedupe_key=dedupe).first():
                db.add(Notification(user_id=membership.user_id, incident_id=item.id, cluster_id=selected.id,
                    event_type=kind, title="تحديث حادثة ضمن اختصاص مؤسستكم",
                    body=f"{item.category} · درجة الخطورة {selected.risk_score}/100",
                    dedupe_key=dedupe, created_at=utc_now()))
    return selected


def recalculate_cluster(db, cluster):
    members = db.query(Incident).join(IncidentClusterMember,
        IncidentClusterMember.incident_id == Incident.id).filter(
        IncidentClusterMember.cluster_id == cluster.id).all()
    previous_score, previous_level = cluster.risk_score, cluster.risk_level
    cluster.report_count = len(members)
    cluster.distinct_reporters = len({item.reporter_key for item in members if item.reporter_key})
    cluster.immediate_danger = any(item.immediate_danger for item in members)
    if not members:
        cluster.status = "Empty"
        cluster.risk_score, cluster.risk_level = 0, "Low"
        cluster.risk_explanation = "{}"
    else:
        times = [item.created_at for item in members]
        cluster.first_report_at, cluster.last_report_at = min(times), max(times)
        assessment = dynamic_risk(severity=max(item.severity for item in members),
            urgency=max(item.urgency for item in members), distinct_reporters=cluster.distinct_reporters,
            impact=max(item.impact for item in members),
            continuity=min(5, 1 + max(0, len(members) - 1) // 3), immediate_danger=cluster.immediate_danger)
        cluster.risk_score, cluster.risk_level = assessment["score"], assessment["level"]
        cluster.risk_explanation = json.dumps(assessment, ensure_ascii=False)
    cluster.updated_at = utc_now()
    if previous_score != cluster.risk_score or previous_level != cluster.risk_level:
        db.add(RiskScoreHistory(cluster_id=cluster.id, score=cluster.risk_score,
            level=cluster.risk_level, explanation=cluster.risk_explanation, changed_at=utc_now()))
    db.flush()


@app.post("/api/incidents", response_model=IncidentCreated, status_code=201)
def create(data: Report, db: DB,
           idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None):
    camp = db.get(Camp, data.camp_id)
    if not camp:
        verify_secret(data.access_code or "", DUMMY_HASH)
        raise HTTPException(403, "Invalid camp access code")
    if data.access_code is not None and not verify_secret(data.access_code, camp.access_code_hash):
        raise HTTPException(403, "Invalid camp access code")
    if data.website.strip():
        raise HTTPException(400, "تعذر قبول البلاغ.")

    if not idempotency_key:
        item = build_incident(data, legacy=data.access_code is not None)
        db.add(item)
        db.flush()
        item.reference_code = f"CS-{item.created_at:%Y}-{item.id:06d}"
        update_incident_cluster(db, item)
        history(db, item, None, None)
        db.commit()
        db.refresh(item)
        return item

    key = idempotency_key.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
        raise HTTPException(422, "Invalid Idempotency-Key")
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
    payload_hash = report_payload_hash(data)

    request_record = db.query(IdempotencyRequest).filter_by(key_hash=key_hash).first()
    if request_record:
        if request_record.payload_hash != payload_hash:
            raise HTTPException(409, "Idempotency-Key reused with different report data")
        if request_record.incident_id:
            item = db.get(Incident, request_record.incident_id)
            if item:
                return item
        raise HTTPException(409, "Idempotency request is in progress")

    legacy_tracking_id = "idem-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:59]
    legacy = db.query(Incident).filter_by(tracking_id=legacy_tracking_id).first()
    if legacy:
        if not incident_matches_payload(legacy, data):
            raise HTTPException(409, "Idempotency-Key reused with different report data")
        db.add(IdempotencyRequest(key_hash=key_hash, payload_hash=payload_hash,
                                  incident_id=legacy.id, status="Succeeded",
                                  response_tracking_id=legacy.tracking_id,
                                  completed_at=utc_now()))
        db.commit()
        return legacy

    request_record = IdempotencyRequest(key_hash=key_hash, payload_hash=payload_hash,
                                        status="InProgress")
    db.add(request_record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        request_record = db.query(IdempotencyRequest).filter_by(key_hash=key_hash).first()
        if not request_record or request_record.payload_hash != payload_hash:
            raise HTTPException(409, "Idempotency-Key reused with different report data")
        if request_record.incident_id:
            item = db.get(Incident, request_record.incident_id)
            if item:
                return item
        raise HTTPException(409, "Idempotency request is in progress")

    item = build_incident(data, legacy=data.access_code is not None)
    db.add(item)
    db.flush()
    item.reference_code = f"CS-{item.created_at:%Y}-{item.id:06d}"
    update_incident_cluster(db, item)
    history(db, item, None, None)
    request_record.incident_id = item.id
    request_record.status = "Succeeded"
    request_record.response_tracking_id = item.tracking_id
    request_record.completed_at = utc_now()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    db.refresh(item)
    return item

@app.get("/api/track/{tracking_id}")
def track(tracking_id: str, db: DB):
    ref = tracking_id.strip()
    if not ref or len(ref) > 128:
        raise HTTPException(404, "Tracking reference not found")
    item = db.query(Incident).filter_by(tracking_id=ref).first()
    if not item:
        raise HTTPException(404, "Tracking reference not found")
    events = db.query(IncidentHistory).filter_by(incident_id=item.id).order_by(IncidentHistory.id)
    timeline = [{"status": e.new_status, "changed_at": e.changed_at}
                for e in events if e.old_status != e.new_status]
    return {"status": item.status,
            "updated_at": item.updated_at, "timeline": timeline}

def scoped_incidents(db, user):
    query = db.query(Incident).filter_by(camp_id=user.camp_id)
    if user.role == "team":
        query = query.filter_by(assigned_to=user.id)
    effective_priority = func.coalesce(Incident.approved_priority, Incident.suggested_priority)
    priority_rank = case(
        (effective_priority == "Critical", 4),
        (effective_priority == "High", 3),
        (effective_priority == "Medium", 2),
        else_=1,
    )
    return query.order_by(
        case((Incident.status.in_(INACTIVE), 0), (Incident.immediate_danger, 2), else_=1).desc(),
        priority_rank.desc(),
        Incident.priority_score.desc(),
        Incident.created_at.desc(),
    )


@app.get("/api/incidents", response_model=list[IncidentOut])
def list_incidents(db: DB, user: UserDep):
    return scoped_incidents(db, user).limit(200).all()


@app.get("/api/dashboard")
def dashboard(db: DB, user: UserDep):
    # Aggregate only the milestones necessary for duration statistics.
    h = IncidentHistory
    scoped = scoped_incidents(db, user)
    times = db.query(
        h.incident_id,
        func.min(case((h.new_status == "In Progress", h.changed_at))).label("started"),
        func.min(case((h.new_status == "Resolved", h.changed_at))).label("resolved"),
    ).filter(h.incident_id.in_(scoped.order_by(None).with_entities(Incident.id))).group_by(h.incident_id).subquery()
    rows = scoped.outerjoin(times, times.c.incident_id == Incident.id).add_columns(times.c.started, times.c.resolved)
    return [
        dict(IncidentOut.model_validate(item).model_dump(exclude={"tracking_id"}),
             explanation=explanation(item), created_at=item.created_at, started_at=start, resolved_at=end)
        for item, start, end in rows
    ]


def duplicate_reason(parts):
    reasons = []
    if parts["title"] >= 50:
        reasons.append("تشابه واضح في عنوان البلاغ")
    if parts["description"] >= 50:
        reasons.append("تشابه واضح في وصف البلاغ")
    if parts["category"]:
        reasons.append("الفئة متطابقة")
    if parts["location"] >= 50:
        reasons.append("ذُكر موقع مماثل في النص")
    if parts["time"] >= 75:
        reasons.append("تاريخا البلاغين قريبان")
    if parts["status"] >= 70:
        reasons.append("حالة البلاغ مماثلة")
    return reasons


def duplicate_reviews(db, incident_id):
    reviews = {}
    rows = db.query(IncidentHistory).filter_by(incident_id=incident_id).all()
    for row in rows:
        note = row.notes or ""
        if not note.startswith("Duplicate review:"):
            continue
        try:
            head, detail = note.split("|", 1)
            decision = head.split(":", 1)[1].strip().split()[0]
            candidate = int(head.rsplit("candidate=", 1)[1].split()[0])
            reviews[candidate] = {"decision": decision, "reason": detail.strip()}
        except (ValueError, IndexError):
            continue
    return reviews


@app.get("/api/duplicates")
def duplicates(db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    incidents = db.query(Incident).filter_by(camp_id=user.camp_id).all()
    result = []
    for item in incidents:
        candidates = []
        reviews = duplicate_reviews(db, item.id)
        for candidate in incidents:
            if candidate.id == item.id or candidate.camp_id != item.camp_id:
                continue
            score, parts = similarity(item, candidate)
            if score < POSSIBLE_THRESHOLD:
                continue
            candidates.append({
                "id": candidate.id,
                "title": candidate.title,
                "category": candidate.category,
                "status": candidate.status,
                "created_at": candidate.created_at,
                "priority": candidate.approved_priority or candidate.suggested_priority,
                "similarity": score,
                "classification": "مرتبط احتمالًا" if score < LIKELY_THRESHOLD else "تشابه مرتفع",
                "reasons": duplicate_reason(parts),
                "review": reviews.get(candidate.id),
            })
        candidates.sort(key=lambda row: (-row["similarity"], row["id"]))
        if candidates:
            result.append({"incident_id": item.id, "candidates": candidates})
    return result


@app.get("/api/incidents/{incident_id}/duplicates")
def incident_duplicates(incident_id: int, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    item = find_incident(db, incident_id, user)
    incidents = db.query(Incident).filter_by(camp_id=user.camp_id).all()
    candidates = []
    reviews = duplicate_reviews(db, item.id)
    for candidate in incidents:
        if candidate.id == item.id:
            continue
        score, parts = similarity(item, candidate)
        if score >= POSSIBLE_THRESHOLD:
            candidates.append({
                "id": candidate.id,
                "title": candidate.title,
                "category": candidate.category,
                "status": candidate.status,
                "created_at": candidate.created_at,
                "priority": candidate.approved_priority or candidate.suggested_priority,
                "similarity": score,
                "classification": "مرتبط احتمالًا" if score < LIKELY_THRESHOLD else "تشابه مرتفع",
                "reasons": duplicate_reason(parts),
                "review": reviews.get(candidate.id),
            })
    candidates.sort(key=lambda row: (-row["similarity"], row["id"]))
    return {"incident_id": item.id, "candidates": candidates}


@app.post("/api/incidents/{incident_id}/duplicate-review", status_code=204)
def duplicate_review(incident_id: int, data: DuplicateReview, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    item = find_incident(db, incident_id, user)
    candidate = db.get(Incident, data.candidate_id)
    if not candidate or candidate.camp_id != user.camp_id:
        raise HTTPException(404, "Candidate incident not found")
    if data.decision == "confirmed":
        low, high = sorted((item.id, candidate.id))
        coord_low = db.query(CoordinationIncidentLink).filter_by(incident_id=low).first()
        coord_high = db.query(CoordinationIncidentLink).filter_by(incident_id=high).first()
        coord_low_id = coord_low.coordination_id if coord_low else f"incident-{low}"
        coord_high_id = coord_high.coordination_id if coord_high else f"incident-{high}"
        if coord_low_id != coord_high_id:
            active_claim_coords = db.query(IncidentClaim).filter(
                IncidentClaim.status.in_(["Active", "ReleaseRequested"]),
                IncidentClaim.coordination_id.in_([coord_low_id, coord_high_id]),
            ).all()
            if len({claim.organization_id for claim in active_claim_coords}) > 1:
                raise HTTPException(409, "Cannot merge coordination groups with conflicting active claims")

        target_coordination = next(
            (coord for coord in (coord_low_id, coord_high_id) if coord.startswith("duplicate-")),
            f"duplicate-{low}-{high}",
        )
        members = [row.incident_id for row in db.query(CoordinationIncidentLink).filter(
            CoordinationIncidentLink.coordination_id.in_([coord_low_id, coord_high_id])
        ).all()]
        members = list(dict.fromkeys(members + [low, high]))
        existing_link_ids = {row.incident_id for row in db.query(CoordinationIncidentLink).filter(
            CoordinationIncidentLink.incident_id.in_(members)).all()}
        for member_id in members:
            if member_id not in existing_link_ids:
                db.add(CoordinationIncidentLink(incident_id=member_id,
                                                coordination_id=f"incident-{member_id}"))
        db.flush()
        db.query(CoordinationIncidentLink).filter(
            CoordinationIncidentLink.incident_id.in_(members)
        ).update({CoordinationIncidentLink.coordination_id: target_coordination},
                  synchronize_session=False)
        group = db.query(DuplicateGroup).filter_by(coordination_id=target_coordination).first()
        if not group:
            group = DuplicateGroup(coordination_id=target_coordination, status="Active", created_by=user.id)
            db.add(group)
            db.flush()
        existing_members = {row.incident_id for row in db.query(DuplicateGroupMember).filter_by(group_id=group.id)}
        for member_id in members:
            if member_id not in existing_members:
                db.add(DuplicateGroupMember(group_id=group.id, incident_id=member_id))
        pair = db.query(DuplicateDecision).filter_by(
            incident_low_id=low, incident_high_id=high).first()
        if not pair:
            db.add(DuplicateDecision(incident_low_id=low, incident_high_id=high,
                                     decision="Confirmed", decided_by=user.id,
                                     reason=data.reason.strip()))
        else:
            pair.decision = "Confirmed"
            pair.decided_by = user.id
            pair.reason = data.reason.strip()
    db.add(IncidentHistory(
        incident_id=item.id,
        changed_by=user.id,
        old_status=item.status,
        new_status=item.status,
        notes=f"Duplicate review: {data.decision} candidate={candidate.id} | {data.reason.strip()}",
    ))
    db.commit()

@app.get("/api/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: int, db: DB, user: UserDep):
    return find_incident(db, incident_id, user)

@app.put("/api/incidents/{incident_id}", response_model=IncidentOut)
def update(incident_id: int, data: Edit, db: DB, user: UserDep):
    item = find_incident(db, incident_id, user)
    values = data.model_dump(exclude_unset=True, exclude_none=True)
    old = item.status
    if old in {"Closed", "Rejected"}:
        raise HTTPException(409, "Closed or rejected incidents cannot be modified")
    if user.role == "team":
        if set(values) - {"status", "notes"} or (old, values.get("status")) not in {("Assigned", "In Progress"), ("In Progress", "Resolved")}:
            raise HTTPException(403, "Teams may only advance assigned work")
    elif user.role == "coordinator":
        transitions = {"Submitted": {"Verified", "Rejected"}, "Verified": {"Assigned", "Rejected"},
                       "Assigned": {"In Progress"}, "In Progress": {"Resolved"}, "Resolved": {"Closed"}}
        if "status" in values and values["status"] != old and values["status"] not in transitions.get(old, set()):
            raise HTTPException(409, "Invalid status transition")
        if "assigned_to" in values and values.get("status") != "Assigned":
            raise HTTPException(409, "Assign a team when moving to Assigned")
        if values.get("status") == "Verified" and not values.get("approved_priority"):
            raise HTTPException(422, "Approve a priority when verifying")
        if "assigned_to" in values:
            team = db.get(User, values["assigned_to"])
            if not team or team.role != "team" or team.camp_id != user.camp_id:
                raise HTTPException(422, "Invalid response team")
        if values.get("status") == "Assigned" and not (values.get("assigned_to") or item.assigned_to):
            raise HTTPException(422, "Assign a response team first")
        if "approved_priority" in values and old == "Submitted" and values.get("status") != "Verified":
            raise HTTPException(409, "Verify the report before approving priority")
    else:
        raise HTTPException(403, "Role not permitted")
    notes = values.pop("notes", None)
    if not values:
        raise HTTPException(422, "No valid fields provided for update")
    previous = item.approved_priority
    previous_category = item.category
    if values.get("category") and values["category"] != item.category:
        if not notes or not notes.strip():
            raise HTTPException(422, "تصحيح نوع البلاغ يتطلب سببًا للمراجعة")
        notes = f"Category: {item.category} -> {values['category']} | {notes.strip()}"
    for key, value in values.items():
        setattr(item, key, value)
    if "category" in values and item.category != previous_category:
        membership = db.query(IncidentClusterMember).filter_by(incident_id=item.id).first()
        if membership:
            cluster = db.get(IncidentCluster, membership.cluster_id)
            active_claim = db.query(IncidentClaim).filter_by(coordination_id=f"cluster-{cluster.id}").filter(
                IncidentClaim.status.in_(["Active", "ReleaseRequested"])).first() if cluster else None
            if active_claim:
                raise HTTPException(409, "Release or reassign the active response before changing cluster category")
            if cluster:
                db.delete(membership)
                db.flush()
                recalculate_cluster(db, cluster)
            else:
                db.delete(membership)
        update_incident_cluster(db, item, user)
    item.priority_score, item.suggested_priority = priority(item)
    if "approved_priority" in values:
        baseline = previous or item.suggested_priority
        if item.approved_priority != baseline:
            if not notes or not notes.strip():
                raise HTTPException(422, "Priority change requires a reason")
            notes = f"Priority: {baseline} -> {item.approved_priority} | {notes}"
    history(db, item, user.id, old, notes)
    if "status" in values and item.status != old:
        link = db.query(CoordinationIncidentLink).filter_by(incident_id=item.id).first()
        if link:
            org_ids = [claim.organization_id for claim in db.query(IncidentClaim).filter_by(
                coordination_id=link.coordination_id, status="Active").all()]
        else:
            org_ids = []
        for org_id in set(org_ids):
            for membership in db.query(OrganizationUser).filter_by(organization_id=org_id, active=True).all():
                key = f"status:{item.id}:{item.status}:{membership.user_id}"
                if not db.query(Notification).filter_by(dedupe_key=key).first():
                    db.add(Notification(user_id=membership.user_id, incident_id=item.id,
                        event_type="status_changed", title="تحديث حالة الحادثة",
                        body=f"الحالة الجديدة: {item.status}", dedupe_key=key, created_at=utc_now()))
    db.commit()
    db.refresh(item)
    return item

@app.delete("/api/incidents/{incident_id}", status_code=204)
def delete(incident_id: int, db: DB, user: UserDep):
    if is_production():
        raise HTTPException(403, "Incident deletion is disabled outside isolated test environments")
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    item = find_incident(db, incident_id, user)
    if db.query(IncidentClaim).filter_by(incident_id=item.id).first() or db.query(OrganizationTask).filter_by(incident_id=item.id).first():
        raise HTTPException(409, "Claimed incidents cannot be deleted")
    membership = db.query(IncidentClusterMember).filter_by(incident_id=item.id).first()
    db.query(IncidentHistory).filter_by(incident_id=item.id).delete()
    db.query(DuplicateGroupMember).filter_by(incident_id=item.id).delete()
    db.query(DuplicateDecision).filter(
        (DuplicateDecision.incident_low_id == item.id) |
        (DuplicateDecision.incident_high_id == item.id)).delete(synchronize_session=False)
    db.query(CoordinationIncidentLink).filter_by(incident_id=item.id).delete()
    db.query(Notification).filter_by(incident_id=item.id).delete()
    db.query(IdempotencyRequest).filter_by(incident_id=item.id).update(
        {"incident_id": None, "response_tracking_id": None, "status": "Deleted"},
        synchronize_session=False)
    db.query(IncidentClusterMember).filter_by(incident_id=item.id).delete()
    db.flush()
    if membership:
        cluster = db.get(IncidentCluster, membership.cluster_id)
        if cluster:
            recalculate_cluster(db, cluster)
    db.delete(item)
    db.commit()

@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], include_in_schema=False)
def api_not_found(rest: str):
    raise HTTPException(404, "Endpoint not found")

class WebStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        suffix = Path(path).suffix.lower()
        if suffix in {".js", ".mjs"}:
            response.headers["Content-Type"] = "application/javascript; charset=utf-8"
        elif suffix == ".css":
            response.headers["Content-Type"] = "text/css; charset=utf-8"
        if suffix in {".js", ".mjs", ".css", ".html"}:
            response.headers["Cache-Control"] = "no-cache"
        return response

web = Path(__file__).resolve().parent.parent / "web"
if web.exists():
    app.mount("/", WebStaticFiles(directory=web, html=True), name="web")


