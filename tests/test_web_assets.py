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
    assert "crisissync-pwa-v15" in worker
    assert "/app.js?v=12" in page
    assert "/offline.js?v=9" in page
    assert "/priority.js?v=6" in page
    assert "/metrics.js?v=6" in page
    assert 'name="camp_id" id="camps" required' in page
    assert 'name="access_code"' not in page
    assert 'name="severity"' not in page
    assert 'name="reporter_demo_id"' not in page
    assert all(f'name="{name}"' in page for name in
               ("reporter_name", "reporter_phone", "reporter_residence_area"))
    offline = (web / "offline.js").read_text(encoding="utf-8")
    assert all(f'"{name}"' in offline and "delete report.data[key]" in offline for name in
               ("reporter_name", "reporter_phone", "reporter_demo_id", "reporter_residence_area"))
    assert "const data=collectReportDraft()" in script
    assert 'hidden=!reports.length||Boolean(role)||active!=="report"' in script
    assert 'if(role||active!=="report")return;' in script
    assert 'if(online&&!role&&active==="report")syncPending();' in script


def test_shared_account_settings_are_present_for_all_staff_portals():
    page = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    script = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    assert page.count('class="account-menu"') == 2
    assert 'id="account-dialog"' in page
    assert 'name="current_password"' in page and 'name="confirm_password"' in page
    assert 'data-toggle-password' in page and 'id="password-strength"' in page
    assert 'api("/account/password"' in script and 'fetch("/api/logout"' in script


def test_priority_panel_defines_arabic_labels_for_all_backend_factors():
    source = (Path(__file__).resolve().parents[1] / "web" / "priority.js").read_text(encoding="utf-8")
    assert "const priorityFactorLabels" in source
    assert "labels[f.key]" not in source
    assert all(f'{key}:"{label}"' in source for key, label in {
        "severity": "الشدة", "urgency": "الإلحاح", "impact": "التأثير",
        "vulnerability": "الهشاشة", "escalation_risk": "خطر التصاعد",
    }.items())
