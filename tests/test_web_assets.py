from pathlib import Path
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


def test_submission_assets_surface_http_reasons_and_refresh_service_worker():
    web = Path(__file__).resolve().parents[1] / "web"
    script = (web / "app.js").read_text(encoding="utf-8")
    worker = (web / "sw.js").read_text(encoding="utf-8")
    page = (web / "index.html").read_text(encoding="utf-8")
    assert "رمز المخيم غير صحيح" in script
    assert "تعارض في مفتاح منع التكرار" in script
    assert "تحقق من الحقول التالية" in script
    assert "crisissync-pwa-v9" in worker
    assert "/app.js?v=7" in page
    assert 'name="access_code" type="password" dir="ltr"' in page
    assert "report.data.access_code=String(report.data.access_code||\"\").trim()" in script
    assert "const data=collectReportDraft()" in script
    assert "انسخ الرمز وحده من السطر المنفصل" in script
