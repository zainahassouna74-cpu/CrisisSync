"""The full demonstration scenario, step by step, over HTTP."""
from concurrent.futures import ThreadPoolExecutor

from conftest import open_incident, report, send


def test_complete_scenario(world):
    public, coordinator, ngo1, ngo2 = world.client(), world.client("coord_a"), world.client("ngo1"), world.client("ngo2")
    before = world.client("root").get("/api/admin/dashboard").json()["kpis"]

    first = send(public, report(world.ids.a, 1)).json()                                            # 1-2
    assert (first["level"], first["priority_score"], first["joined_existing_incident"]) == ("Medium", 6.0, False)
    references = [first["tracking_ref"]]
    wording = ["خط المجاري الفرعي مسكر والمي الوسخة بلشت تتجمع عند الحمامات", "انسد خط الصرف وتجمعت المياه العادمة جنب الحمامات"]
    for citizen in range(2, 6):                                                                    # 3-5
        answer = send(public, report(world.ids.a, citizen, description=wording[citizen % 2], landmark="قرب مدرسة النور")).json()
        references.append(answer["tracking_ref"])
        assert answer["priority_score"] == (6.2 if citizen == 5 else 6.0)
    repeated = send(public, report(world.ids.a, 1, description=wording[0])).json()                  # 6
    references.append(repeated["tracking_ref"])
    assert repeated["priority_score"] == 6.2

    board = coordinator.get("/api/incidents").json()
    assert board["total"] == 1
    incident = board["items"][0]
    assert (incident["report_count"], incident["distinct_reporters"]) == (6, 5)
    path = f"/api/incidents/{incident['id']}"
    assert coordinator.post(path + "/status", json={"action": "review"}).json()["status"] == "Under Review"
    assert coordinator.post(path + "/status", json={"action": "approve"}).json()["status"] == "Open"

    with ThreadPoolExecutor(2) as pool:                                                            # 7-8
        answers = list(pool.map(lambda c: c.post(path + "/claim"), (ngo1, ngo2)))
    assert sorted(a.status_code for a in answers) == [200, 409]
    winner, loser = (ngo1, ngo2) if answers[0].status_code == 200 else (ngo2, ngo1)
    seen = loser.get(path).json()                                                                  # 9
    assert seen["status"] == "In Progress" and seen["taken"] and seen["institution"] is None and not seen["mine"] and not seen["can_claim"]
    assert loser.post(path + "/resolve", json={}).status_code == 403

    send(public, report(world.ids.a, 6))                       # a new report during the work keeps the owner
    assert winner.get(path).json()["mine"] is True
    assert winner.post(path + "/start").json()["started"] is True
    assert winner.post(path + "/resolve", json={"note": "تم الإصلاح"}).json()["status"] == "Resolved"   # 10
    for reference in references:                                                                   # 11
        tracked = public.get(f"/api/track/{reference}").json()
        assert tracked["status"] == "Resolved" and tracked["resolved_at"] and "institution" not in tracked
    after = world.client("root").get("/api/admin/dashboard").json()["kpis"]                                     # 12
    assert after["reports"] - before["reports"] == 7
    assert after["incidents"] - before["incidents"] == 1
    assert after["resolved"] == 1 and after["active"] == 0 and after["completion_rate"] == 100
    assert coordinator.post(path + "/status", json={"action": "close"}).json()["status"] == "Closed"


def test_priority_rise_notifies_the_owner(world):
    incident, _ = open_incident(world)
    owner = world.client("ngo1")
    assert owner.post(f"/api/incidents/{incident}/claim").status_code == 200
    unread = owner.get("/api/notifications").json()["unread"]
    for citizen in range(2, 6):
        send(world.client(), report(world.ids.a, citizen))
    messages = owner.get("/api/notifications").json()
    assert messages["unread"] == unread + 1 and "6.2/10" in messages["items"][0]["message"]


def test_release_and_reassignment(world):
    incident, _ = open_incident(world)
    path = f"/api/incidents/{incident}"
    ngo1, ngo2, coordinator = world.client("ngo1"), world.client("ngo2"), world.client("coord_a")
    ngo1.post(path + "/claim")
    assert ngo1.post(path + "/release", json={"reason": "نقص المعدات"}).json()["claim_status"] == "ReleaseRequested"
    assert ngo2.post(path + "/claim").status_code == 409                            # still owned while waiting
    assert ngo1.post(path + "/resolve", json={}).status_code == 409
    assert world.client("coord_b").post(path + "/release/decision", json={"approve": True}).status_code == 404
    released = coordinator.post(path + "/release/decision", json={"approve": True}).json()
    assert released["status"] == "Open" and released["institution"] is None
    assert ngo2.post(path + "/claim").status_code == 200
    # Refused request: the owner stays. Withdrawing an owner without a request needs a reason.
    ngo2.post(path + "/release", json={"reason": "طلب آخر"})
    assert coordinator.post(path + "/release/decision", json={"approve": False}).json()["claim_status"] == "Active"
    assert coordinator.post(path + "/release/decision", json={"approve": True}).status_code == 409
    assert coordinator.post(path + "/release/decision", json={"approve": True, "note": "لا استجابة"}).json()["status"] == "Open"


def test_wrong_status_changes_are_refused(world):
    send(world.client(), report(world.ids.a))
    coordinator = world.client("coord_a")
    path = "/api/incidents/1"
    for action in ("close", "reopen"):
        assert coordinator.post(path + "/status", json={"action": action, "note": "سبب"}).status_code == 409
    assert coordinator.post(path + "/status", json={"action": "reject"}).status_code == 422          # reason required
    assert coordinator.post(path + "/status", json={"action": "reject", "note": "غير صحيح"}).json()["status"] == "Rejected"
    assert coordinator.post(path + "/status", json={"action": "reopen", "note": "تأكد لاحقًا"}).json()["status"] == "Open"


def test_new_report_after_resolution_starts_a_new_incident(world):
    incident, first = open_incident(world)
    ngo = world.client("ngo1")
    ngo.post(f"/api/incidents/{incident}/claim")
    ngo.post(f"/api/incidents/{incident}/resolve", json={})
    again = send(world.client(), report(world.ids.a, 2)).json()
    assert again["joined_existing_incident"] is False and again["status"] == "Submitted"
    assert world.client().get(f"/api/track/{first}").json()["status"] == "Resolved"
    detail = world.client("coord_a").get("/api/incidents?status=Submitted").json()["items"][0]
    detail = world.client("coord_a").get(f"/api/incidents/{detail['id']}").json()
    assert detail["related_incident_id"] == incident                                # suggested to the coordinator
    # The coordinator decides it is the same problem: reopen, then move the report.
    coordinator = world.client("coord_a")
    move = {"incident_id": incident, "reason": "المشكلة نفسها عادت"}
    assert coordinator.post(f"/api/reports/{detail['reports'][0]['id']}/move", json=move).status_code == 409
    coordinator.post(f"/api/incidents/{incident}/status", json={"action": "reopen", "note": "عادت المشكلة"})
    assert coordinator.post(f"/api/reports/{detail['reports'][0]['id']}/move", json=move).status_code == 200
    merged = coordinator.get(f"/api/incidents/{incident}").json()
    assert (merged["report_count"], merged["distinct_reporters"], merged["status"]) == (2, 2, "Open")
    assert coordinator.get("/api/incidents").json()["total"] == 1


def test_help_does_not_wait_for_verification(world):
    send(world.client(), report(world.ids.a))
    ngo, coordinator = world.client("ngo1"), world.client("coord_a")
    seen = ngo.get("/api/incidents/1").json()
    assert seen["can_claim"] and not seen["verified"]
    assert ngo.post("/api/incidents/1/claim").json()["status"] == "In Progress"
    assert coordinator.get("/api/incidents?status=pending").json()["total"] == 1       # still on the coordinator's list
    done = coordinator.post("/api/incidents/1/status", json={"action": "verify"}).json()
    assert done["verified"] and done["status"] == "In Progress" and done["institution"] == "مؤسسة أولى"
    assert coordinator.get("/api/incidents?status=pending").json()["total"] == 0


def test_institution_chooses_what_it_follows(world):
    ngo = world.client("ngo2")
    assert ngo.put("/api/account/interests", json={"categories": ["Orphans", "Shelter"]}).status_code == 200
    send(world.client(), report(world.ids.a, 1))                                          # sewage: not followed
    send(world.client(), report(world.ids.a, 2, category="Orphans", title="إخوة أيتام بلا مأوى", landmark="السوق",
                                description="ثلاثة إخوة أيتام فقدوا أهلهم وينامون قرب السوق بلا مأوى"))
    followed = ngo.get("/api/incidents?interests=true&available=true").json()
    assert [i["category"] for i in followed["items"]] == ["Orphans"] and followed["items"][0]["priority_level"] == "High"
    messages = ngo.get("/api/notifications").json()["items"]
    assert len(messages) == 1 and "أيتام" in messages[0]["message"]
    assert ngo.get("/api/incidents").json()["total"] == 2                                 # everything stays visible
    assert ngo.post("/api/incidents/1/claim").status_code == 200                          # and it may take any problem
    assert ngo.get("/api/incidents?q=صرف").json()["total"] == 1 and ngo.get("/api/incidents?q=أيتام مخيم").json()["total"] == 1
    city = world.client("city")
    assert city.put("/api/account/interests", json={"categories": ["Orphans"]}).status_code == 422
    assert ngo.put("/api/account/interests", json={"categories": []}).status_code == 422
    assert world.client("coord_a").put("/api/account/interests", json={"categories": ["Waste"]}).status_code == 403


def test_overview_shows_areas_and_who_works_on_what(world):
    open_incident(world)
    send(world.client(), report(world.ids.b, 2))
    world.client("ngo1").post("/api/incidents/1/claim")
    view = world.client("ngo2").get("/api/incidents/overview").json()                     # authorized in camp A only
    assert [(c["camp"], c["active"], c["in_progress"], c["waiting"]) for c in view["camps"]] == [("مخيم أ", 1, 1, 0)]
    assert view["workers"] == []                                                           # not told who is working
    view = world.client("coord_a").get("/api/incidents/overview").json()
    assert view["workers"][0]["institution"] == "مؤسسة أولى" and view["workers"][0]["incidents"][0]["id"] == 1
    assert len(world.client("ngo1").get("/api/incidents/overview").json()["camps"]) == 2
