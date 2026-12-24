from contextlib import asynccontextmanager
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
from .models import (Camp, User, Incident, IncidentHistory, HumanitarianOrganization,
                     OrganizationUser, OrganizationCampAuthorization, OrganizationSpecialty,
                     CoordinationIncidentLink, DuplicateGroup, DuplicateGroupMember,
                     DuplicateDecision, IncidentClaim, OrganizationTask, IdempotencyRequest, utc_now)
from .security import DUMMY_HASH, verify_secret, issue_token, read_token
from .guard import security_middleware, BodyLimitMiddleware, is_production
from .backup import backup_sqlite
from .duplicates import similarity, POSSIBLE_THRESHOLD, LIKELY_THRESHOLD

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
Category = Literal["Flooding", "Sewage", "Waste", "Shelter", "Other"]

class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("username", mode="before")
    @classmethod
    def _strip_username(cls, v):
        return v.strip() if isinstance(v, str) else v

class Report(BaseModel):
    camp_id: int
    access_code: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=2000)
    category: Category
    severity: Level = 3
    urgency: Level = 3
    impact: Level = 3
    vulnerability: Level = 3
    escalation_risk: Level = 3
    immediate_danger: bool = False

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

    @field_validator("title", "description", mode="before")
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
    tracking_id: str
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

class DuplicateReview(BaseModel):
    candidate_id: int
    decision: Literal["confirmed", "rejected"]
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_reason(cls, v):
        return v.strip() if isinstance(v, str) else v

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
    uid = read_token(authorization[7:]) if authorization and authorization[:7].lower() == "bearer " else None
    user = db.get(User, uid) if uid else None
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
    return {"access_token": issue_token(user.id), "token_type": "bearer", "role": user.role, "username": user.username}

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


def org_claim_allowed(db, organization, incident):
    if incident.status != "Verified" or incident.assigned_to is not None:
        return False, "البلاغ غير متاح للاستلام"
    if not db.query(OrganizationCampAuthorization).filter_by(
            organization_id=organization.id, camp_id=incident.camp_id).first():
        return False, "المؤسسة غير مخولة لهذا المخيم"
    if not db.query(OrganizationSpecialty).filter_by(
            organization_id=organization.id, category=incident.category).first():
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
    incidents = db.query(Incident).filter(Incident.camp_id.in_(camps),
                                          Incident.category.in_(specialty_categories)).all()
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
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Incident or coordination ID already claimed")
    return {"claim_id": claim.id, "coordination_id": coordination_id}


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
    if not db.query(OrganizationSpecialty).filter_by(
            organization_id=organization.id, category=item.category).first():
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
    db.commit()
    return {"claim_id": claim_id, "status": "Released"}

def report_payload_hash(data: Report):
    payload = data.model_dump(exclude={"access_code"})
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def incident_matches_payload(item, data: Report):
    payload = data.model_dump(exclude={"access_code"})
    return all(getattr(item, key) == value for key, value in payload.items())


@app.post("/api/incidents", response_model=IncidentOut, status_code=201)
def create(data: Report, db: DB,
           idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None):
    camp = db.get(Camp, data.camp_id)
    if not camp:
        verify_secret(data.access_code, DUMMY_HASH)
        raise HTTPException(403, "Invalid camp access code")
    if not verify_secret(data.access_code, camp.access_code_hash):
        raise HTTPException(403, "Invalid camp access code")

    if not idempotency_key:
        item = Incident(**data.model_dump(exclude={"access_code"}), priority_score=0,
                        suggested_priority="Low", status="Submitted",
                        tracking_id=secrets.token_urlsafe(32))
        item.priority_score, item.suggested_priority = priority(item)
        db.add(item)
        db.flush()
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

    item = Incident(**data.model_dump(exclude={"access_code"}), priority_score=0,
                    suggested_priority="Low", status="Submitted",
                    tracking_id=secrets.token_urlsafe(32))
    item.priority_score, item.suggested_priority = priority(item)
    db.add(item)
    db.flush()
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
    return {"tracking_id": item.tracking_id, "status": item.status,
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
    for key, value in values.items():
        setattr(item, key, value)
    item.priority_score, item.suggested_priority = priority(item)
    if "approved_priority" in values:
        baseline = previous or item.suggested_priority
        if item.approved_priority != baseline:
            if not notes or not notes.strip():
                raise HTTPException(422, "Priority change requires a reason")
            notes = f"Priority: {baseline} -> {item.approved_priority} | {notes}"
    history(db, item, user.id, old, notes)
    db.commit()
    db.refresh(item)
    return item

@app.delete("/api/incidents/{incident_id}", status_code=204)
def delete(incident_id: int, db: DB, user: UserDep):
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinator required")
    item = find_incident(db, incident_id, user)
    db.query(IncidentHistory).filter_by(incident_id=item.id).delete()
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


