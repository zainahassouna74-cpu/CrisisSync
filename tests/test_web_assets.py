from fastapi.testclient import TestClient
from backend.main import app

def test_browser_assets_have_executable_mime():
    client = TestClient(app)
    page = client.get("/")
    script = client.get("/app.js?v=2")
    style = client.get("/style.css?v=2")
    assert page.status_code == 200
    assert script.status_code == 200
    assert script.headers["content-type"].startswith("application/javascript")
    assert script.headers["x-content-type-options"] == "nosniff"
    assert style.headers["content-type"].startswith("text/css")
