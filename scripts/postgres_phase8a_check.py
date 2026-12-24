import concurrent.futures
import json
import urllib.request
import urllib.error
import socket
import time
import os


BASE = "http://127.0.0.1:8000"
DEMO_PASSWORD = os.getenv("DEMO_SEED_PASSWORD", "")
DEMO_CAMP_ACCESS_CODE = os.getenv("DEMO_CAMP_ACCESS_CODE", "")
if len(DEMO_PASSWORD) < 12 or not DEMO_CAMP_ACCESS_CODE:
    raise RuntimeError("Set unique DEMO_SEED_PASSWORD and DEMO_CAMP_ACCESS_CODE values for the local PostgreSQL check.")


def request(method, path, payload=None, headers=None):
    data = None if payload is None else json.dumps(payload).encode()
    req_headers = {"Content-Type": "application/json"}
    req_headers.update(headers or {})
    request = urllib.request.Request(BASE + path, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as error:
        body = error.read()
        try:
            parsed = json.loads(body) if body else None
        except json.JSONDecodeError:
            parsed = body.decode(errors="replace")
        return error.code, parsed


def login(username):
    status, body = request("POST", "/api/login", {"username": username, "password": DEMO_PASSWORD})
    assert status == 200, (username, status, body)
    return body["access_token"]


health = request("GET", "/api/health")
ready = request("GET", "/api/ready")
assert health[0] == ready[0] == 200, (health, ready)

coordinator_token = login("coord_1")
coordinator_headers = {"Authorization": "Bearer " + coordinator_token}

status, incidents = request("GET", "/api/incidents", headers=coordinator_headers)
assert status == 200
verified = [incident for incident in incidents
            if incident["camp_id"] == 1 and incident["category"] == "Flooding"
            and incident["status"] == "Verified"]

org1_token = login("org_1")
org2_token = login("org_2")

idempotency_payload = {
    "camp_id": 1,
    "access_code": DEMO_CAMP_ACCESS_CODE,
    "title": "PostgreSQL idempotency check",
    "description": "Synthetic isolated PostgreSQL request",
    "category": "Flooding",
    "severity": 3,
    "urgency": 3,
    "impact": 3,
    "vulnerability": 3,
    "escalation_risk": 3,
    "immediate_danger": False,
}
idem_key = "postgres-phase8a-idempotency-001"
idem_headers = {"Idempotency-Key": idem_key}


def create_idempotent(headers):
    return request("POST", "/api/incidents", idempotency_payload,
                   {**idem_headers, **headers})


with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    idem_responses = list(pool.map(lambda _: create_idempotent({}), [None, None]))
assert [status for status, _ in idem_responses] == [201, 201], idem_responses
assert {body["id"] for _, body in idem_responses}.__len__() == 1
assert idem_responses[0][1]["tracking_id"] == idem_responses[1][1]["tracking_id"]

replay = request("POST", "/api/incidents", idempotency_payload,
                 idem_headers)
assert replay[0] == 201
assert replay[1]["id"] == idem_responses[0][1]["id"]
assert replay[1]["tracking_id"] == idem_responses[0][1]["tracking_id"]

different = dict(idempotency_payload, title="Different payload")
conflict = request("POST", "/api/incidents", different, idem_headers)
assert conflict[0] == 409, conflict

lost_payload = dict(idempotency_payload, title="Lost response PostgreSQL check")
lost_key = "postgres-phase8a-lost-response-001"
lost_body = json.dumps(lost_payload).encode()
raw = socket.create_connection(("127.0.0.1", 8000), timeout=5)
raw.sendall(
    b"POST /api/incidents HTTP/1.1\r\n"
    b"Host: 127.0.0.1\r\n"
    b"Content-Type: application/json\r\n"
    b"Idempotency-Key: " + lost_key.encode() + b"\r\n"
    + ("Content-Length: %d\r\n" % len(lost_body)).encode()
    + b"Connection: close\r\n\r\n"
    + lost_body
)
raw.close()
time.sleep(1)
lost_replay = request("POST", "/api/incidents", lost_payload,
                      {"Idempotency-Key": lost_key})
assert lost_replay[0] == 201, lost_replay

claim_results = None
claimed_incident_id = None
for candidate in verified:
    incident_id = candidate["id"]

    def claim(token):
        return request("POST", f"/api/org/incidents/{incident_id}/claim", None,
                       {"Authorization": "Bearer " + token})

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        candidate_results = list(pool.map(claim, [org1_token, org2_token]))
    statuses = sorted(status for status, _ in candidate_results)
    if statuses == [200, 409]:
        claim_results = candidate_results
        claimed_incident_id = incident_id
        break
assert claim_results is not None, "No available verified incident produced 200/409 claim race"

print(json.dumps({
    "health": health,
    "ready": ready,
    "idempotency": [(status, body.get("id"), body.get("tracking_id")) for status, body in idem_responses],
    "replay": replay,
    "conflict": conflict,
    "lost_response_replay": lost_replay,
    "verified_candidate_count": len(verified),
    "claimed_incident_id": claimed_incident_id,
    "claims": claim_results,
}, ensure_ascii=False, default=str))
