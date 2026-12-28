"""Passwords, login tokens, and the role checks used by every protected endpoint."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import SESSION_SECRET
from .database import get_db
from .models import Incident, InstitutionCamp, Report, User

TOKEN_SECONDS = 8 * 3600
HASH_ROUNDS = 600_000
DB = Annotated[Session, Depends(get_db)]


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), HASH_ROUNDS).hex()
    return f"{HASH_ROUNDS}:{salt}:{digest}"


def verify_password(password: str, stored: str) -> bool:
    parts = stored.split(":")
    rounds, salt, digest = parts if len(parts) == 3 else (310_000, *parts)      # accounts created before version 2
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds)).hex()
    return hmac.compare_digest(actual, digest)


DUMMY_HASH = hash_password("same-time-for-unknown-users")


def check_password_strength(password: str) -> None:
    rules = (r".{12,}", r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]")
    if not all(re.search(rule, password) for rule in rules):
        raise HTTPException(422, "كلمة المرور: 12 حرفًا على الأقل مع حرف كبير وحرف صغير ورقم ورمز.")


def _sign(payload: str) -> str:
    return hmac.new(SESSION_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()


def create_token(user: User) -> str:
    body = {"uid": user.id, "ver": user.auth_version, "exp": int(time.time()) + TOKEN_SECONDS}
    payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode()
    return f"{payload}.{_sign(payload)}"


def read_token(token: str) -> dict | None:
    payload, _, signature = token.partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(payload).encode()):
        return None
    body = json.loads(base64.urlsafe_b64decode(payload))
    return body if body["exp"] > time.time() else None


def current_user(db: DB, authorization: Annotated[str, Header()] = "") -> User:
    scheme, _, token = authorization.partition(" ")
    body = read_token(token) if scheme.lower() == "bearer" else None
    user = db.get(User, body["uid"]) if body else None
    if not user or user.auth_version != body["ver"] or not user.active:
        raise HTTPException(401, "يلزم تسجيل الدخول.")
    check_institution(user)
    return user


def check_institution(user: User) -> None:
    place = user.institution
    if place and place.approval == "Pending":
        raise HTTPException(403, "طلب تسجيل مؤسستكم بانتظار موافقة المشرف.")
    if place and place.approval == "Rejected":
        raise HTTPException(403, f"لم يوافق المشرف على طلب التسجيل. {place.decision_note}".strip())
    if place and not place.active:
        raise HTTPException(403, "حساب المؤسسة موقوف.")


def require(*roles: str):
    """Use as: user: User = require("coordinator"). Any other role receives 403."""
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise HTTPException(403, "ليست لديك صلاحية لهذا الإجراء.")
        return user
    return Depends(check)


STAFF = ("organization", "municipality", "coordinator", "admin")
RESPONDERS = ("organization", "municipality")


# ---- Which incidents may this user see? One rule, used by lists and by single items ----

def visible_incidents(db: Session, user: User):
    query = db.query(Incident)
    if user.role == "coordinator":
        return query.filter(Incident.camp_id == user.camp_id)
    if user.role in RESPONDERS:
        camps = db.query(InstitutionCamp.camp_id).filter_by(institution_id=user.institution_id)
        return query.filter(Incident.camp_id.in_(camps), Incident.status != "Rejected")
    return query


def get_incident(db: Session, user: User, incident_id: int) -> Incident:
    incident = visible_incidents(db, user).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(404, "الحادثة غير موجودة ضمن نطاق صلاحيتك.")
    return incident


def get_report(db: Session, user: User, report_id: int) -> Report:
    report = db.get(Report, report_id)
    if not report or (user.role == "coordinator" and report.camp_id != user.camp_id):
        raise HTTPException(404, "البلاغ غير موجود ضمن نطاق صلاحيتك.")
    return report
