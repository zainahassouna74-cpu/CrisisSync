import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import main
from backend.database import Base
from backend.models import AccountSecurityAudit, Camp, Incident, User
from backend.security import hash_secret, issue_token, verify_secret


@pytest.fixture
def account_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Camp(id=1, name="الشاطئ — BCH-02", location="Synthetic", access_code_hash=hash_secret("camp")))
    user = User(id=7, username="account_test", full_name="اسم تجريبي", role="coordinator",
                camp_id=1, password_hash=hash_secret("OldAccountPass!2026"))
    db.add(user)
    db.add(User(id=8, username="taken_name", role="team", camp_id=1,
                password_hash=hash_secret("OldAccountPass!2026")))
    db.add(Incident(title="بلاغ اصطناعي مرتبط", description="حفظ العلاقة بعد تعديل الحساب",
        category="Other", camp_id=1, severity=2, urgency=2, impact=2, vulnerability=2,
        escalation_risk=2, priority_score=2, suggested_priority="Low", assigned_to=7))
    db.commit()
    yield db, user
    db.close()
    engine.dispose()


def test_profile_update_checks_password_and_keeps_identity_and_permissions(account_db):
    db, user = account_db
    result = main.update_account(main.AccountUpdate(current_password="OldAccountPass!2026",
        full_name="اسم جديد", username="new_account_name"), db, user)
    assert result["updated"] == ["username", "full_name"]
    assert (user.id, user.role, user.camp_id) == (7, "coordinator", 1)
    linked = db.query(Incident).one()
    assert linked.assigned_to == user.id and linked.camp_id == user.camp_id
    assert main.login(main.Login(username="new_account_name", password="OldAccountPass!2026"), db)["username"] == "new_account_name"
    assert db.query(AccountSecurityAudit).one().details == "username,full_name"
    with pytest.raises(HTTPException) as wrong:
        main.update_account(main.AccountUpdate(current_password="wrong", full_name="غير مهم"), db, user)
    assert wrong.value.status_code == 403
    with pytest.raises(HTTPException) as duplicate:
        main.update_account(main.AccountUpdate(current_password="OldAccountPass!2026",
            username="TAKEN_NAME"), db, user)
    assert duplicate.value.status_code == 409
    with pytest.raises(ValidationError):
        main.AccountUpdate.model_validate({"current_password":"OldAccountPass!2026", "role":"team"})


def test_password_change_rejects_old_session_and_requires_new_login(account_db):
    db, user = account_db
    old_token = issue_token(user.id, user.auth_version)
    with pytest.raises(HTTPException) as wrong:
        main.change_account_password(main.PasswordChange(current_password="wrong",
            new_password="NewAccountPass!2026", confirm_password="NewAccountPass!2026"), db, user)
    assert wrong.value.status_code == 403
    result = main.change_account_password(main.PasswordChange(current_password="OldAccountPass!2026",
        new_password="NewAccountPass!2026", confirm_password="NewAccountPass!2026"), db, user)
    assert result["reauthentication_required"] is True
    assert verify_secret("OldAccountPass!2026", user.password_hash) is False
    assert verify_secret("NewAccountPass!2026", user.password_hash) is True
    assert db.query(AccountSecurityAudit).one().event_type == "password_changed"
    with pytest.raises(HTTPException) as revoked:
        main.current_user(db, "Bearer " + old_token)
    assert revoked.value.status_code == 401
    with pytest.raises(HTTPException):
        main.login(main.Login(username=user.username, password="OldAccountPass!2026"), db)
    fresh = main.login(main.Login(username=user.username, password="NewAccountPass!2026"), db)
    assert main.current_user(db, "Bearer " + fresh["access_token"]).id == user.id
    main.secure_logout(db, user)
    with pytest.raises(HTTPException) as logged_out:
        main.current_user(db, "Bearer " + fresh["access_token"])
    assert logged_out.value.status_code == 401
    assert db.query(AccountSecurityAudit).count() == 2
