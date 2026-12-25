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
    assert "crisissync-pwa-v16" in worker
    assert "/app.js?v=13" in page
    assert "/style.css?v=7" in page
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


def test_all_js_dom_id_references_exist_in_html():
    import re
    web = Path(__file__).resolve().parents[1] / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for script in sorted(web.glob("*.js")):
        refs = set(re.findall(r'\$\("([^"]+)"\)', script.read_text(encoding="utf-8")))
        missing = sorted(refs - ids)
        assert not missing, f"{script.name} references missing HTML IDs: {missing}"


def test_all_html_forms_use_post_and_html_tags_are_balanced():
    import re
    from html.parser import HTMLParser
    html = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    forms = re.findall(r"<form\b[^>]*>", html)
    assert len(forms) == 5
    for tag in forms:
        assert re.search(r'\bmethod="post"', tag, re.IGNORECASE), f"Form missing method=post: {tag}"

    void_tags = {"meta", "link", "input", "br", "hr", "img", "use", "path"}
    stack = []
    errors = []

    class BalanceParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in void_tags:
                stack.append((tag, self.getpos()[0]))

        def handle_endtag(self, tag):
            if tag in void_tags:
                return
            if not stack or stack[-1][0] != tag:
                errors.append(f"Unexpected </{tag}> at line {self.getpos()[0]}; stack top={stack[-1] if stack else None}")
                return
            stack.pop()

    BalanceParser().feed(html)
    assert not errors, f"HTML balance errors: {errors}"
    assert not stack, f"Unclosed HTML tags: {stack}"


def test_service_worker_uses_network_first_for_app_code_and_skips_api():
    web = Path(__file__).resolve().parents[1] / "web"
    worker = (web / "sw.js").read_text(encoding="utf-8")
    script = (web / "app.js").read_text(encoding="utf-8")
    css = (web / "style.css").read_text(encoding="utf-8")
    assert 'url.pathname.startsWith("/api/")' in worker
    assert "function isAppCode(url)" in worker
    assert "request.mode === \"navigate\" || isAppCode(url)" in worker
    assert '"/style.css?v=7"' in worker and '"/app.js?v=13"' in worker
    assert "color:var(--navy)" in css and ".account-menu summary{cursor:pointer;list-style:none;border:1px solid var(--line);border-radius:12px;padding:10px 14px;background:#fff;color:var(--navy)" in css
    assert ".account-dialog{width:min(620px,calc(100% - 28px));max-height:88vh;border:0;border-radius:18px;padding:22px;color:var(--navy)" in css
    assert '$("dashboard").hidden=role==="humanitarian_org";' in script
    assert '$("org-dashboard").hidden=role!=="humanitarian_org";' in script
