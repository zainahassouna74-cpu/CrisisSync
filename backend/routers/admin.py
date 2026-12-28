"""System administration: camps, categories, institutions, users and the audit log."""
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.exc import IntegrityError

from ..auth import DB, check_password_strength, hash_password, require
from ..models import AuditLog, Camp, Category, Institution, User
from ..schemas import CampIn, CategoryIn, DecisionIn, InstitutionIn, UserIn
from ..services import analytics
from ..services.coordination import audit

Admin = require("admin")
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Admin])


def save(db, admin: User, item, action: str):
    """Commit one change with its audit record. A duplicate code or username becomes a clear 409."""
    try:
        db.add(item)
        db.flush()
        audit(db, admin, action, f"{item.__tablename__}:{getattr(item, 'id', None) or item.code}", getattr(item, "name", None) or getattr(item, "username", ""))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "الرمز أو الاسم مستخدم بالفعل، أو البيانات مرتبطة بسجلات أخرى.")
    return item


def find(db, model, key):
    item = db.get(model, key)
    if not item:
        raise HTTPException(404, "العنصر غير موجود.")
    return item


def camp_out(c: Camp) -> dict:
    return {"id": c.id, "code": c.code, "name": c.name, "governorate": c.governorate, "active": c.active}


@router.get("/camps")
def camps(db: DB) -> list[dict]:
    return [camp_out(c) for c in db.query(Camp).order_by(Camp.id)]


@router.post("/camps", status_code=201)
def add_camp(data: CampIn, db: DB, admin: User = Admin) -> dict:
    return camp_out(save(db, admin, Camp(**data.model_dump()), "camp_created"))


@router.put("/camps/{camp_id}")
def edit_camp(camp_id: int, data: CampIn, db: DB, admin: User = Admin) -> dict:
    camp = find(db, Camp, camp_id)
    for key, value in data.model_dump().items():
        setattr(camp, key, value)
    return camp_out(save(db, admin, camp, "camp_changed"))


@router.post("/categories", status_code=201)
def add_category(data: CategoryIn, db: DB, admin: User = Admin) -> dict:
    save(db, admin, Category(**data.model_dump()), "category_created")
    return data.model_dump()


@router.put("/categories/{code}")
def edit_category(code: str, data: CategoryIn, db: DB, admin: User = Admin) -> dict:
    category = find(db, Category, code)
    category.name, category.municipal, category.active = data.name, data.municipal, data.active
    save(db, admin, category, "category_changed")
    return {**data.model_dump(), "code": code}


def institution_out(i: Institution) -> dict:
    return {"id": i.id, "name": i.name, "code": i.code, "kind": i.kind, "active": i.active,
            "approval": i.approval, "about": i.about, "decision_note": i.decision_note,
            "camp_ids": [c.id for c in i.camps], "categories": [c.code for c in i.categories]}


def fill_institution(db, item: Institution, data: InstitutionIn) -> Institution:
    item.name, item.code, item.kind, item.active = data.name, data.code, data.kind, data.active
    item.camps = db.query(Camp).filter(Camp.id.in_(data.camp_ids)).all()
    item.categories = db.query(Category).filter(Category.code.in_(data.categories)).all()
    if len(item.camps) != len(set(data.camp_ids)) or len(item.categories) != len(set(data.categories)):
        raise HTTPException(422, "مخيم أو فئة غير موجودة.")
    if data.kind == "municipality" and not all(c.municipal for c in item.categories):
        raise HTTPException(422, "تُسند إلى البلديات فئات الخدمات البلدية فقط.")
    return item


@router.get("/institutions")
def institutions(db: DB) -> list[dict]:
    return [institution_out(i) for i in db.query(Institution).order_by(Institution.id)]


@router.post("/institutions", status_code=201)
def add_institution(data: InstitutionIn, db: DB, admin: User = Admin) -> dict:
    with db.no_autoflush:
        item = fill_institution(db, Institution(), data)
    return institution_out(save(db, admin, item, "institution_created"))


@router.put("/institutions/{institution_id}")
def edit_institution(institution_id: int, data: InstitutionIn, db: DB, admin: User = Admin) -> dict:
    item = find(db, Institution, institution_id)
    if (data.kind == "municipality") != (item.kind == "municipality") and db.query(User).filter_by(institution_id=item.id).first():
        raise HTTPException(409, "لا يمكن تغيير نوع مؤسسة لديها حسابات.")
    with db.no_autoflush:
        fill_institution(db, item, data)
    return institution_out(save(db, admin, item, "institution_changed"))


@router.post("/institutions/{institution_id}/decision")
def decide_registration(institution_id: int, data: DecisionIn, db: DB, admin: User = Admin) -> dict:
    """Accept or refuse an institution. Nobody else can do this."""
    item = find(db, Institution, institution_id)
    if not data.approve and not data.note:
        raise HTTPException(422, "اكتب سبب الرفض.")
    item.approval, item.decision_note = ("Approved" if data.approve else "Rejected"), data.note
    return institution_out(save(db, admin, item, "institution_approved" if data.approve else "institution_refused"))


@router.get("/dashboard")
def dashboard(db: DB) -> dict:
    """Statistics of the whole system. Only the administrator sees them."""
    return analytics.dashboard(db)


def user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "camp_id": u.camp_id,
            "institution_id": u.institution_id, "active": u.active}


def fill_user(db, item: User, data: UserIn) -> User:
    """A role is always saved with the scope it needs: a camp, an institution of the right kind, or none."""
    camp = db.get(Camp, data.camp_id) if data.camp_id else None
    institution = db.get(Institution, data.institution_id) if data.institution_id else None
    if data.role == "coordinator" and not camp:
        raise HTTPException(422, "اختر المخيم للمنسق.")
    if data.role in ("organization", "municipality") and (
            not institution or (institution.kind == "municipality") != (data.role == "municipality")):
        raise HTTPException(422, "اختر مؤسسة يطابق نوعها دور الحساب.")
    item.username, item.full_name, item.role, item.active = data.username, data.full_name, data.role, data.active
    item.camp_id = camp.id if data.role == "coordinator" else None
    item.institution_id = institution.id if data.role in ("organization", "municipality") else None
    if data.password:
        check_password_strength(data.password)
        item.password_hash = hash_password(data.password)
    return item


@router.get("/users")
def users(db: DB) -> list[dict]:
    return [user_out(u) for u in db.query(User).order_by(User.id)]


@router.post("/users", status_code=201)
def add_user(data: UserIn, db: DB, admin: User = Admin) -> dict:
    if not data.password:
        raise HTTPException(422, "كلمة المرور مطلوبة للحساب الجديد.")
    return user_out(save(db, admin, fill_user(db, User(auth_version=0), data), "user_created"))


@router.put("/users/{user_id}")
def edit_user(user_id: int, data: UserIn, db: DB, admin: User = Admin) -> dict:
    item = find(db, User, user_id)
    if item.id == admin.id and (data.role != "admin" or not data.active):
        raise HTTPException(409, "لا يمكنك إيقاف حسابك أو تغيير دورك.")
    fill_user(db, item, data)
    item.auth_version += 1                  # the user must log in again with the new permissions
    return user_out(save(db, admin, item, "user_changed"))


@router.get("/audit")
def audit_log(db: DB, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100)) -> dict:
    rows = (db.query(AuditLog, User.username).outerjoin(User, User.id == AuditLog.user_id)
            .order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"total": db.query(AuditLog).count(), "page": page, "page_size": page_size, "items": [
        {"id": a.id, "user": name, "action": a.action, "entity": a.entity, "details": a.details, "at": a.created_at} for a, name in rows]}
