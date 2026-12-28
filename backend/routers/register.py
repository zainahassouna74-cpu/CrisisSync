"""Self-registration of institutions. Creates a closed account; only the administrator can open it."""
import secrets

from fastapi import APIRouter, HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..auth import DB, check_password_strength, hash_password
from ..models import Camp, Category, Institution, Notification, User
from ..schemas import RegisterIn
from ..services.coordination import audit

router = APIRouter(prefix="/api", tags=["registration"])


@router.post("/institutions/register", status_code=201)
def register(data: RegisterIn, db: DB) -> dict:
    check_password_strength(data.password)
    camps = db.query(Camp).filter(Camp.active.is_(True))
    if data.camp_ids:
        camps = camps.filter(Camp.id.in_(data.camp_ids))
    elif data.kind == "municipality":
        raise HTTPException(422, "اختاروا المناطق التابعة للبلدية.")
    camps = camps.all()
    categories = db.query(Category).filter(Category.code.in_(data.categories), Category.active.is_(True)).all()
    if len(categories) != len(set(data.categories)) or (data.camp_ids and len(camps) != len(set(data.camp_ids))):
        raise HTTPException(422, "منطقة أو نوع مشكلة غير موجود.")
    if data.kind == "municipality" and not all(c.municipal for c in categories):
        raise HTTPException(422, "تختار البلدية من الخدمات البلدية فقط.")
    if db.query(User).filter(func.lower(User.username) == data.username.lower()).first():
        raise HTTPException(409, "اسم المستخدم مستخدم بالفعل. اختاروا اسمًا آخر.")

    institution = Institution(name=data.name, code="REG-" + secrets.token_hex(5).upper(), kind=data.kind, about=data.about,
                              approval="Pending", camps=camps, categories=categories)
    user = User(username=data.username, full_name=data.full_name, role=data.kind, password_hash=hash_password(data.password),
                institution=institution)
    try:
        db.add_all([institution, user])
        db.flush()
        audit(db, None, "institution_registered", f"institutions:{institution.id}", data.name)
        for (admin_id,) in db.query(User.id).filter_by(role="admin", active=True):
            db.add(Notification(user_id=admin_id, message=f"طلب تسجيل جديد بانتظار موافقتك: {data.name}"))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "اسم المستخدم مستخدم بالفعل. اختاروا اسمًا آخر.")
    return {"status": "Pending"}
