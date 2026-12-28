"""Tries to break the privacy promises, the way an attacker would: directly on the API."""
import json

from conftest import PASSWORD, report, send

SECRETS = {"name": "اسم المواطن السري", "phone": "0500000055", "id": "DEMO-ID-000055", "text": "تفاصيل خاصة لا يراها غير صاحبها والمنسق"}


def secret_report(world, **changes):
    return send(world.client(), report(world.ids.a, 55, full_name=SECRETS["name"],
                                       description="انسد خط الصرف الفرعي والمياه تتجمع. " + SECRETS["text"], **changes)).json()


def test_citizen_gets_nothing_about_other_people(world):
    mine_first = secret_report(world)
    other = send(world.client(), report(world.ids.a, 2, title="خط المجاري مسدود عندنا")).json()        # same incident
    seen = world.client().get(f"/api/track/{other['tracking_ref']}").json()
    assert seen["title"] == "خط المجاري مسدود عندنا" and set(seen) == {
        "status", "category", "title", "submitted_at", "updated_at", "resolved_at", "timeline"}
    assert seen["timeline"][0]["at"] >= seen["submitted_at"]                                          # not when others reported
    for answer in (json.dumps(other), json.dumps(seen, ensure_ascii=False)):
        assert mine_first["tracking_ref"] not in answer and not any(value in answer for value in SECRETS.values())


def test_every_staff_address_is_closed_to_the_public(world):
    """Reads the list of all endpoints from the server itself, so a new open endpoint fails this test."""
    secret_report(world)
    allowed = {"/api/public/options", "/api/public/suggest-category", "/api/reports", "/api/track/{reference}", "/api/auth/login",
               "/api/institutions/register", "/api/health", "/api/ready"}
    checked = 0
    for path, methods in world.client().get("/openapi.json").json()["paths"].items():
        for method in methods:
            if path in allowed:
                continue
            address = path
            for name in ("incident_id", "report_id", "camp_id", "institution_id", "user_id", "code"):
                address = address.replace("{" + name + "}", "1")
            answer = world.client().request(method.upper(), address, json={} if method in ("post", "put") else None)
            assert answer.status_code == 401, (method, path, answer.status_code)
            checked += 1
    assert checked >= 30


def test_reports_cannot_be_guessed(world):
    created = secret_report(world)
    reference = created["tracking_ref"]
    for guess in ("1", "%", "' OR 1=1 --", reference[:-1], reference.swapcase(), reference + "x", "null"):
        assert world.client().get(f"/api/track/{guess}").status_code == 404
    answers = [world.client().get(f"/api/track/guess{i}").status_code for i in range(40)]
    assert 429 in answers                                                                             # guessing is slowed down


def test_token_cannot_be_forged_or_upgraded(world):
    import base64
    client = world.client("ngo1")
    payload, signature = client.headers["Authorization"][7:].split(".")
    body = json.loads(base64.urlsafe_b64decode(payload))
    for change in ({"uid": 3}, {"exp": 9999999999}):
        forged = base64.urlsafe_b64encode(json.dumps({**body, **change}).encode()).decode()
        for token in (f"{forged}.{signature}", f"{forged}.", forged):
            assert world.client().get("/api/admin/users", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_institutions_never_learn_who_took_a_problem(world):
    secret_report(world)
    owner, other = world.client("ngo1"), world.client("ngo2")
    name = "مؤسسة أولى"
    def pages(client):
        paths = ["/api/incidents", "/api/incidents/1", "/api/incidents/overview", "/api/notifications", "/api/account"]
        return " ".join(client.get(path).text for path in paths) + client.post("/api/incidents/1/claim").text
    assert owner.post("/api/incidents/1/claim").status_code == 200
    seen = other.get("/api/incidents/1").json()
    assert seen["taken"] is True and seen["institution"] is None and seen["institution_id"] is None
    assert name not in pages(other) and name not in pages(world.client("city"))
    assert other.get(f"/api/incidents?institution_id={world.ids.ngo1}").status_code == 403           # no indirect way either
    assert not any(value in pages(other) for value in SECRETS.values())
    # Still hidden after a handover to the next institution, and after the problem is solved.
    owner.post("/api/incidents/1/release", json={"reason": "نقص معدات عند مؤسسة أولى"})
    world.client("coord_a").post("/api/incidents/1/release/decision", json={"approve": True})
    assert other.post("/api/incidents/1/claim").status_code == 200
    assert name not in pages(other)
    other.post("/api/incidents/1/resolve", json={})
    assert "مؤسسة ثانية" not in pages(owner)
    assert world.client("coord_a").get("/api/incidents/1").json()["institution"] == "مؤسسة ثانية"       # the coordinator knows
    reference = send(world.client(), report(world.ids.a, 9)).json()["tracking_ref"]
    assert "مؤسسة" not in world.client().get(f"/api/track/{reference}").text


def registration(world, **changes):
    return {**dict(name="جمعية جديدة", kind="organization", about="جمعية إغاثية تجريبية للاختبار", categories=["Orphans", "Shelter"],
                   full_name="مسؤول تجريبي", username="new_org", password=PASSWORD), **changes}


def test_registration_needs_approval(world):
    public, root = world.client(), world.client("root")
    login = lambda: public.post("/api/auth/login", json={"username": "new_org", "password": PASSWORD})
    assert public.post("/api/institutions/register", json=registration(world)).status_code == 201
    assert login().status_code == 403 and "بانتظار" in login().json()["detail"]
    assert public.post("/api/auth/login", json={"username": "new_org", "password": "wrong"}).status_code == 401
    assert "جمعية جديدة" in root.get("/api/notifications").text
    new = next(i for i in root.get("/api/admin/institutions").json() if i["approval"] == "Pending")
    decision = f"/api/admin/institutions/{new['id']}/decision"
    for name in ("ngo1", "coord_a", "city"):
        assert world.client(name).post(decision, json={"approve": True}).status_code == 403
    assert root.post(decision, json={"approve": False}).status_code == 422                             # a reason is required
    assert root.post(decision, json={"approve": False, "note": "بيانات ناقصة"}).status_code == 200
    assert login().status_code == 403 and "بيانات ناقصة" in login().json()["detail"]
    assert root.post(decision, json={"approve": True}).status_code == 200
    token = login().json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    account = public.get("/api/account", headers=headers).json()["institution"]
    assert sorted(account["categories"]) == ["Orphans", "Shelter"] and len(account["camps"]) == 2      # the whole Strip
    # Taking the approval back closes an open session immediately.
    root.post(decision, json={"approve": False, "note": "مراجعة"})
    assert public.get("/api/incidents", headers=headers).status_code == 403


def test_registration_cannot_grant_itself_power(world):
    public = world.client()
    for bad in ({"approval": "Approved"}, {"role": "admin"}, {"active": True}, {"kind": "response_team"}, {"kind": "admin"}, {"password": "weak"},
                {"categories": []}, {"categories": ["Nothing"]}, {"camp_ids": [999]}, {"kind": "municipality", "categories": ["Waste"]},
                {"kind": "municipality", "camp_ids": [1], "categories": ["Orphans"]}):
        from backend.middleware import limiter
        limiter.hits.clear()
        assert public.post("/api/institutions/register", json=registration(world, **bad)).status_code == 422, bad
    limiter.hits.clear()
    assert public.post("/api/institutions/register", json=registration(world, username="NGO1")).status_code == 409
    waiting = [i for i in world.client("root").get("/api/admin/institutions").json() if i["approval"] != "Approved"]
    assert waiting == []


def test_a_waiting_institution_is_not_notified(world):
    public, root = world.client(), world.client("root")
    public.post("/api/institutions/register", json=registration(world, categories=["Sewage"]))
    secret_report(world)
    from sqlalchemy import text
    from backend.database import engine
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM notifications n JOIN users u ON u.id = n.user_id WHERE u.username = 'new_org'")).scalar() == 0
