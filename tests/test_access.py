"""Every rule is checked directly on the API, not through hidden buttons."""
import pytest

from conftest import PASSWORD, open_incident, report, send


def test_login(world):
    client = world.client()
    assert client.post("/api/auth/login", json={"username": "ngo1", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "nobody", "password": "wrong"}).status_code == 401
    assert client.get("/api/account").status_code == 401
    assert client.get("/api/account", headers={"Authorization": "Bearer fake.token"}).status_code == 401
    assert world.client("ngo1").get("/api/account").json()["institution"]["name"] == "مؤسسة أولى"


def test_logout_ends_the_session(world):
    ngo = world.client("ngo1")
    assert ngo.post("/api/auth/logout").status_code == 204
    assert ngo.get("/api/incidents").status_code == 401


def test_password_change(world):
    ngo = world.client("ngo1")
    assert ngo.put("/api/account", json={"current_password": "x", "new_password": "New-Password-2026!"}).status_code == 403
    assert ngo.put("/api/account", json={"current_password": PASSWORD, "new_password": "weak"}).status_code == 422
    assert ngo.put("/api/account", json={"current_password": PASSWORD, "new_password": "New-Password-2026!"}).status_code == 200
    assert ngo.get("/api/account").status_code == 401


# (method, path, body, roles that are allowed). Every other role must get exactly 403, never 500.
RULES = [
    ("GET", "/api/incidents", None, {"ngo1", "city", "coord_a", "root"}),
    ("POST", "/api/incidents/1/claim", None, {"ngo1", "city"}),
    ("POST", "/api/incidents/1/start", None, {"ngo1", "city"}),
    ("POST", "/api/incidents/1/resolve", {}, {"ngo1", "city"}),
    ("POST", "/api/incidents/1/release", {"reason": "سبب كاف"}, {"ngo1", "city"}),
    ("POST", "/api/incidents/1/release/decision", {"approve": True}, {"coord_a"}),
    ("POST", "/api/incidents/1/status", {"action": "review"}, {"coord_a"}),
    ("PUT", "/api/incidents/1", {"title": "عنوان", "reason": "سبب كاف"}, {"coord_a"}),
    ("GET", "/api/incidents/1/contacts", None, {"ngo1", "city", "coord_a"}),
    ("GET", "/api/reports/1", None, {"coord_a", "root"}),
    ("POST", "/api/reports/1/correction", {"level": "Low", "immediate_danger": False, "reason": "سبب كاف"}, {"coord_a"}),
    ("POST", "/api/reports/1/move", {"incident_id": None, "reason": "سبب كاف"}, {"coord_a"}),
    ("POST", "/api/reports/1/reject", {"reason": "سبب كاف"}, {"coord_a"}),
    ("DELETE", "/api/reports/1?reason=سبب كاف", None, {"coord_a", "root"}),
    ("GET", "/api/admin/users", None, {"root"}),
    ("POST", "/api/admin/camps", {"code": "NEW-1", "name": "مخيم جديد", "governorate": "غزة"}, {"root"}),
    ("GET", "/api/admin/audit", None, {"root"}),
    ("GET", "/api/admin/dashboard", None, {"root"}),
    ("POST", "/api/admin/institutions/1/decision", {"approve": True}, {"root"}),
]


@pytest.mark.parametrize("method,path,body,allowed", RULES, ids=[f"{r[0]} {r[1][:40]}" for r in RULES])
def test_role_matrix(world, method, path, body, allowed):
    send(world.client(), report(world.ids.a))
    assert world.client().request(method, path, json=body).status_code == 401
    for name in sorted({"ngo1", "city", "coord_a", "root"} - allowed) + sorted(allowed):
        status = world.client(name).request(method, path, json=body).status_code
        if name in allowed:
            assert status < 500 and status != 401, (name, status)
        else:
            assert status == 403, (name, status)


def test_coordinator_cannot_reach_another_camp(world):
    send(world.client(), report(world.ids.a))
    other = world.client("coord_b")
    assert other.get("/api/incidents").json()["total"] == 0
    assert other.get(f"/api/incidents?camp_id={world.ids.a}").json()["total"] == 0
    for method, path, body in (("GET", "/api/incidents/1", None), ("GET", "/api/reports/1", None), ("GET", "/api/incidents/1/contacts", None),
                               ("POST", "/api/incidents/1/status", {"action": "approve"}), ("DELETE", "/api/reports/1?reason=سبب", None)):
        assert other.request(method, path, json=body).status_code == 404


def test_institution_scope(world):
    in_b = send(world.client(), report(world.ids.b, 9))
    assert in_b.status_code == 201
    assert world.client("ngo2").get("/api/incidents").json()["total"] == 0          # not authorized in camp B
    assert world.client("ngo2").post("/api/incidents/1/claim").status_code == 404
    power, _ = open_incident(world, category="Power", title="انقطاع إنارة", description="انقطعت الإنارة عن مربع كامل منذ ليلتين")
    seen = world.client("ngo2").get(f"/api/incidents/{power}").json()                 # visible on the shared board
    assert seen["can_claim"] is True and seen["interesting"] is False                 # any problem may be taken
    assert world.client("city").get(f"/api/incidents/{power}").json()["can_claim"] is False
    assert world.client("city").post(f"/api/incidents/{power}/claim").status_code == 403   # not a municipal service


def test_municipality_uses_the_same_ownership(world):
    incident, _ = open_incident(world)
    assert world.client("city").post(f"/api/incidents/{incident}/claim").json()["institution"] == "بلدية"
    assert world.client("ngo1").post(f"/api/incidents/{incident}/claim").status_code == 409


def test_other_institution_cannot_touch_or_read_private_data(world):
    incident, _ = open_incident(world)
    path = f"/api/incidents/{incident}"
    world.client("ngo1").post(path + "/claim")
    other = world.client("ngo2")
    assert other.get(path).json()["reports"] == []                                    # no citizen text
    assert other.get(path + "/contacts").status_code == 403
    for action, body in (("start", None), ("resolve", {}), ("release", {"reason": "سبب كاف"})):
        assert other.post(f"{path}/{action}", json=body).status_code == 403
    contacts = world.client("ngo1").get(path + "/contacts").json()
    assert contacts == [{"name": "مواطن تجريبي", "phone": "0500000001"}]              # never the ID
    log = world.client("root").get("/api/admin/audit").json()["items"]
    assert any(row["action"] == "contacts_viewed" and row["user"] == "ngo1" for row in log)


def test_disabled_accounts_and_institutions(world):
    root, ngo = world.client("root"), world.client("ngo1")
    institution = next(i for i in root.get("/api/admin/institutions").json() if i["id"] == world.ids.ngo1)
    body = {k: v for k, v in institution.items() if k not in ("id", "approval", "about", "decision_note")}
    assert root.put(f"/api/admin/institutions/{world.ids.ngo1}", json={**body, "active": False}).status_code == 200
    assert ngo.get("/api/incidents").status_code == 403


def test_admin_rules(world):
    root = world.client("root")
    base = {"username": "new_user", "full_name": "مستخدم جديد", "password": "Good-Password-2026!"}
    assert root.post("/api/admin/users", json={**base, "role": "coordinator"}).status_code == 422                      # needs a camp
    assert root.post("/api/admin/users", json={**base, "role": "organization", "institution_id": world.ids.city}).status_code == 422
    assert root.post("/api/admin/users", json={**base, "role": "organization", "institution_id": world.ids.ngo1}).status_code == 201
    assert root.post("/api/admin/users", json={**base, "role": "organization", "institution_id": world.ids.ngo1}).status_code == 409
    city = {"name": "بلدية جديدة", "code": "CITY-2", "kind": "municipality", "camp_ids": [world.ids.a]}
    assert root.post("/api/admin/institutions", json={**city, "categories": ["FoodShortage"]}).status_code == 422
    assert root.post("/api/admin/institutions", json={**city, "categories": ["Waste"]}).status_code == 201
    assert root.post("/api/admin/categories", json={"code": "Noise", "name": "ضوضاء"}).status_code == 201
    assert root.put("/api/admin/categories/Noise", json={"code": "Noise", "name": "ضوضاء", "active": False}).status_code == 200
    me = next(u for u in root.get("/api/admin/users").json() if u["username"] == "root")
    assert root.put(f"/api/admin/users/{me['id']}", json={"username": "root", "full_name": "root", "role": "admin", "active": False}).status_code == 409
