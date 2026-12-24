from pathlib import Path
from backend.main import app, web

def test_browser_assets_have_executable_mime():
    root = Path(__file__).resolve().parents[1] / "web"
    assert root.joinpath("index.html").is_file()
    assert root.joinpath("app.js").is_file()
    assert root.joinpath("style.css").is_file()
    assert web == root
    source = (Path(__file__).resolve().parents[1] / "backend" / "main.py").read_text(encoding="utf-8")
    assert 'response.headers["Content-Type"] = "application/javascript; charset=utf-8"' in source
    assert 'response.headers["Content-Type"] = "text/css; charset=utf-8"' in source


def test_phase9_citizen_intake_is_privacy_safe_and_refreshes_service_worker():
    web = Path(__file__).resolve().parents[1] / "web"
    script = (web / "app.js").read_text(encoding="utf-8")
    worker = (web / "sw.js").read_text(encoding="utf-8")
    page = (web / "index.html").read_text(encoding="utf-8")
    assert "تعارض في مفتاح منع التكرار" in script
    assert "تحقق من الحقول التالية" in script
    assert "crisissync-pwa-v12" in worker
    assert "/app.js?v=10" in page
    assert "/offline.js?v=9" in page
    assert "/metrics.js?v=6" in page
    assert 'name="camp_id" id="camps" required' in page
    assert 'name="access_code"' not in page
    assert 'name="severity"' not in page
    assert all(f'name="{name}"' in page for name in
               ("reporter_phone", "reporter_demo_id", "reporter_residence_area"))
    offline = (web / "offline.js").read_text(encoding="utf-8")
    assert all(f'"{name}"' in offline and "delete report.data[key]" in offline for name in
               ("reporter_name", "reporter_phone", "reporter_demo_id", "reporter_residence_area"))
    assert "const data=collectReportDraft()" in script
    assert 'hidden=!reports.length||Boolean(role)||active!=="report"' in script
    assert 'if(role||active!=="report")return;' in script
    assert 'if(online&&!role&&active==="report")syncPending();' in script
