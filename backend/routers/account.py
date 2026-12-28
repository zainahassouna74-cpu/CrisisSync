"""Login, own account and notifications."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func

from ..auth import (DB, DUMMY_HASH, RESPONDERS, check_institution, check_password_strength, create_token, current_user, hash_password, require,
                    verify_password)
from ..middleware import limiter
from ..models import Camp, Category, Notification, User, utc_now
from ..schemas import InterestsIn, LoginIn, ProfileIn
from ..services.coordination import audit

router = APIRouter(prefix="/api", tags=["account"])
Me = Annotated[User, Depends(current_user)]


@router.post("/auth/login")
def login(data: LoginIn, db: DB) -> dict:
    # A second limit per account: changing the network address does not give more guesses.
    if not limiter.allow(("login", data.username.lower()), 10, seconds=300):
        raise HTTPException(429, "محاولات كثيرة لهذا الحساب. انتظر خمس دقائق.")
    user = db.query(User).filter(func.lower(User.username) == data.username.lower()).first()
    correct = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if not user or not correct or not user.active:
        audit(db, user, "login_failed")
        db.commit()
        raise HTTPException(401, "اسم المستخدم أو كلمة المرور غير صحيحة.")
    check_institution(user)
    audit(db, user, "login")
    db.commit()
    return {"access_token": create_token(user), "token_type": "bearer", "role": user.role}


@router.post("/auth/logout", status_code=204)
def logout(db: DB, user: Me) -> None:
    user.auth_version += 1
    db.commit()


@router.get("/account")
def me(db: DB, user: Me) -> dict:
    place = user.institution
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "camp_id": user.camp_id,
            "camp": db.get(Camp, user.camp_id).name if user.camp_id else None,
            "institution": {"id": place.id, "name": place.name, "kind": place.kind, "categories": [c.code for c in place.categories],
                            "camps": [{"id": c.id, "name": c.name} for c in place.camps]} if place else None}


@router.put("/account")
def update_me(data: ProfileIn, db: DB, user: Me) -> dict:
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(403, "كلمة المرور الحالية غير صحيحة.")
    if data.full_name:
        user.full_name = data.full_name
    if data.new_password:
        check_password_strength(data.new_password)
        user.password_hash = hash_password(data.new_password)
        user.auth_version += 1                                      # ends every open session
    audit(db, user, "password_changed" if data.new_password else "profile_changed")
    db.commit()
    return {"login_again": bool(data.new_password)}


@router.put("/account/interests")
def choose_interests(data: InterestsIn, db: DB, user: User = require(*RESPONDERS)) -> dict:
    """The institution itself decides which kinds of problems it follows and is notified about."""
    chosen = db.query(Category).filter(Category.code.in_(data.categories), Category.active.is_(True)).all()
    if len(chosen) != len(set(data.categories)):
        raise HTTPException(422, "نوع مشكلة غير موجود.")
    if user.role == "municipality" and not all(c.municipal for c in chosen):
        raise HTTPException(422, "تختار البلدية من الخدمات البلدية فقط.")
    user.institution.categories = chosen
    audit(db, user, "interests_changed", f"institutions:{user.institution_id}", ", ".join(sorted(c.code for c in chosen)))
    db.commit()
    return {"categories": sorted(c.code for c in chosen)}


@router.get("/notifications")
def notifications(db: DB, user: Me) -> dict:
    mine = db.query(Notification).filter_by(user_id=user.id)
    return {"unread": mine.filter_by(read_at=None).count(),
            "items": [{"id": n.id, "incident_id": n.incident_id, "message": n.message, "at": n.created_at, "read": n.read_at is not None}
                      for n in mine.order_by(Notification.id.desc()).limit(30)]}


@router.post("/notifications/read", status_code=204)
def mark_read(db: DB, user: Me) -> None:
    db.query(Notification).filter_by(user_id=user.id, read_at=None).update({"read_at": utc_now()})
    db.commit()
