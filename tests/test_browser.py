"""The real website in a real browser: phone size, offline writing, and the staff workflow.

Skipped when Playwright is not installed:  pip install playwright && playwright install chromium
"""
import os

import pytest

from conftest import PASSWORD, open_incident, report, send

playwright = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.timeout(120)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        try:
            engine = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
        except playwright.Error as error:
            pytest.skip(f"Chromium is not available: {error}")
        yield engine
        engine.close()


@pytest.fixture
def page(browser, world):
    context = browser.new_context(viewport={"width": 375, "height": 740}, locale="ar")
    page = context.new_page()
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    page.goto(world.url)
    page.wait_for_selector("#camp option:nth-child(2)", state="attached")
    yield page
    context.close()
    assert problems == []


def fill(page, camp, title="طفح صرف صحي", description="المجاري طافحة وفاتت على الخيم والأطفال نايمين فيها"):
    page.fill("#report-form [name=title]", title)
    page.fill("#report-form [name=description]", description)
    page.click("#next")
    page.select_option("#camp", str(camp))
    page.fill("#report-form [name=neighborhood]", "المربع الشمالي")
    page.fill("#report-form [name=landmark]", "مدرسة النور")
    page.fill("#report-form [name=location]", "خلف المدرسة")
    page.click("#next")


def login(page, name):
    page.goto(page.url.split("#")[0] + "#portal")
    page.fill("#login-form [name=username]", name)
    page.fill("#login-form [name=password]", PASSWORD)
    page.click("#login-form button")
    page.wait_for_selector("#portal:not([hidden])")


def test_citizen_reports_and_tracks_on_a_phone(page, world):
    page.click("#next")
    assert "أكمل الحقل" in page.inner_text("#message")
    fill(page, world.ids.a)
    page.click("#fill-demo")
    page.click("#send")
    page.wait_for_selector("#receipt:not([hidden])")
    assert "من 10" in page.inner_text("#receipt")
    assert page.evaluate("localStorage.getItem('draft')") is None
    page.click("#receipt .primary")
    page.click("#track-form button")
    page.wait_for_selector("#track-result .steps")
    assert "مُرسل" in page.inner_text("#track-result .now")


@pytest.mark.parametrize("hash_", ["report", "track", "register", "portal"])
@pytest.mark.parametrize("width", [320, 375, 768, 1280])
def test_no_page_is_wider_than_the_screen(page, world, hash_, width):
    send(world.client(), report(world.ids.a))
    page.set_viewport_size({"width": width, "height": 740})
    page.goto(world.url + "/#" + hash_)
    page.wait_for_timeout(250)
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_offline_draft_never_keeps_identity(page, world):
    page.evaluate("navigator.serviceWorker.ready.then(() => 1)")
    page.wait_for_timeout(300)
    fill(page, world.ids.a)
    page.fill("#report-form [name=full_name]", "اسم سري")
    page.fill("#report-form [name=citizen_id]", "DEMO-ID-123456")
    page.fill("#report-form [name=phone]", "0500123456")
    page.context.set_offline(True)
    page.click("#send")
    page.wait_for_selector("#draft-note:not([hidden])")
    stored = page.evaluate("""async () => { const parts = [JSON.stringify(localStorage), JSON.stringify(sessionStorage)];
        for (const name of await caches.keys()) for (const r of await (await caches.open(name)).keys()) parts.push(r.url);
        parts.push(JSON.stringify((await indexedDB.databases()).map(d => d.name))); return parts.join(' '); }""")
    assert "طفح صرف صحي" in stored
    for secret in ("اسم سري", "123456", "/api/"):
        assert secret not in stored
    page.reload()                                             # the page opens without internet
    page.wait_for_selector("#offline:not([hidden])")
    assert page.input_value("#report-form [name=title]") == "طفح صرف صحي" and page.input_value("#report-form [name=citizen_id]") == ""
    page.context.set_offline(False)
    page.wait_for_selector("#offline", state="hidden")
    page.click("#next")
    page.click("#next")
    page.click("#send")
    assert "الاسم" in page.inner_text("#message")            # asks for the identity again instead of sending
    page.click("#fill-demo")
    page.click("#send")
    page.wait_for_selector("#receipt:not([hidden])")
    assert world.client("coord_a").get("/api/incidents").json()["total"] == 1


def test_staff_workflow(page, world):
    page.set_viewport_size({"width": 1280, "height": 900})
    send(world.client(), report(world.ids.a, title="<img src=x onerror=alert(1)> انسداد صرف"))
    login(page, "coord_a")
    page.click(".incident h2 button")
    page.click("#detail >> text=اعتماد وفتح للاستجابة")
    page.wait_for_selector("#detail .tags >> text=مفتوح للاستجابة")
    assert page.locator("#detail img").count() == 0
    page.click("#detail >> text=مراجعة التصنيف")
    page.select_option("#ask [name=level]", "High")
    page.fill("#ask textarea", "زيارة ميدانية")
    page.click("#ask .primary")
    page.wait_for_selector("#detail >> text=تصحيح بشري")
    page.click("#detail .dialog-head button")
    page.click("#logout")
    page.wait_for_selector("#login-form:not([hidden])")
    login(page, "ngo1")
    page.click(".incident >> text=سنعمل عليها")
    page.wait_for_selector(".incidents", state="detached")
    page.click("#tabs >> text=الوضع حسب المنطقة")
    page.wait_for_selector(".workers >> text=انسداد صرف")
    page.click("#tabs >> text=نعمل عليها")
    page.click(".incident >> text=التفاصيل")
    page.click("#detail >> text=بدء التنفيذ")
    page.wait_for_selector("#detail .tags >> text=بدأ التنفيذ")
    page.click("#detail >> text=تمت المعالجة")
    page.click("#ask .primary")
    page.wait_for_selector("#detail .tags >> text=تمت المعالجة")
    assert world.client("root").get("/api/admin/dashboard").json()["kpis"]["resolved"] == 1


def test_admin_pages(page, world):
    page.set_viewport_size({"width": 1280, "height": 900})
    login(page, "root")
    page.click("#tabs >> text=الإحصائيات")
    page.wait_for_selector(".kpis")
    for tab in ("المؤسسات", "الحسابات", "المخيمات", "الفئات", "سجل التدقيق"):
        page.click(f"#tabs >> text={tab}")
        page.wait_for_selector("table.data tbody tr")
    page.click("#tabs >> text=المخيمات")
    page.click("text=إضافة مخيم")
    page.fill("#ask [name=code]", "NEW-01")
    page.fill("#ask [name=name]", "مخيم جديد")
    page.fill("#ask [name=governorate]", "الوسطى")
    page.click("#ask .primary")
    page.wait_for_selector("text=NEW-01")


def test_institution_chooses_problems(page, world):
    login(page, "ngo2")
    page.click("text=تغيير ما نتابعه")
    page.click("#ask .tiles >> text=الأيتام والأطفال بلا أهل")
    page.click("#ask .primary")
    page.wait_for_selector(".interests >> text=الأيتام والأطفال بلا أهل")


def test_institution_registers_and_is_approved(page, world):
    page.click("#nav >> text=تسجيل مؤسسة")
    page.fill("#register-form [name=name]", "جمعية الأمل التجريبية")
    page.fill("#register-form [name=about]", "نعمل مع الأيتام والعائلات بلا مأوى")
    page.click("#register-categories >> text=الأيتام والأطفال بلا أهل")
    page.fill("#register-form [name=full_name]", "مسؤول تجريبي")
    page.fill("#register-form [name=username]", "hope_org")
    page.fill("#register-form [name=password]", PASSWORD)
    page.click("#register-form .primary")
    page.wait_for_selector("#register-done:not([hidden])")
    page.goto(world.url + "/#portal")
    page.fill("#login-form [name=username]", "hope_org")
    page.fill("#login-form [name=password]", PASSWORD)
    page.click("#login-form button")
    page.wait_for_selector("#message >> text=بانتظار موافقة المشرف")
    login(page, "root")
    page.click("text=قبول المؤسسة")
    page.click("#ask .primary")
    page.wait_for_selector("text=لا توجد طلبات تسجيل الآن")
    page.click("#logout")
    login(page, "hope_org")
    page.wait_for_selector(".interests >> text=الأيتام والأطفال بلا أهل")


def test_place_suggestions_are_light_and_work(page, world):
    from backend.database import SessionLocal
    from backend.models import Landmark
    with SessionLocal() as db:
        db.add_all(Landmark(camp_id=world.ids.a, neighborhood="حي الأمل", name=name) for name in ("نقطة المياه", "المدرسة"))
        db.commit()
    page.emulate_media(color_scheme="dark")
    page.reload()
    page.wait_for_selector("#camp option:nth-child(2)", state="attached")
    page.fill("#report-form [name=title]", "طفح صرف صحي")
    page.fill("#report-form [name=description]", "المجاري طافحة عند الخيم")
    page.click("#next")
    page.select_option("#camp", str(world.ids.a))
    page.click("#report-form [name=neighborhood]")
    assert page.evaluate("getComputedStyle(document.querySelector('#neighborhoods button')).backgroundColor") == "rgb(255, 255, 255)"
    page.click("#neighborhoods >> text=حي الأمل")
    page.click("#report-form [name=landmark]")
    page.click("#landmarks >> text=المدرسة")
    assert page.input_value("#report-form [name=landmark]") == "المدرسة"
    assert page.locator(".suggestions:visible").count() == 0


def test_detail_window_is_readable_when_the_device_forces_dark_mode(page, world):
    """A window without its own background was painted black, under dark blue text."""
    page.emulate_media(color_scheme="dark")
    send(world.client(), report(world.ids.a))
    login(page, "coord_a")
    page.evaluate("document.documentElement.style.setProperty('color-scheme', 'dark', 'important')")
    page.click(".incident h2 button")
    page.wait_for_selector("#detail .facts")
    colors = "(id => { const s = getComputedStyle(document.querySelector(id)); return [s.backgroundColor, s.color]; })"
    assert page.evaluate(colors + "('#detail')") == ["rgb(255, 255, 255)", "rgb(20, 43, 61)"]
    page.click("#detail >> text=مراجعة التصنيف")
    assert page.evaluate(colors + "('#ask')") == ["rgb(255, 255, 255)", "rgb(20, 43, 61)"]


def test_steps_keep_answers_and_send_the_chosen_picture(page, world):
    page.click("#category >> text=" + page.inner_text("#category .tile >> nth=0").strip())
    chosen = page.evaluate("document.querySelector('#report-form').elements.category.value")
    assert chosen
    fill(page, world.ids.a)
    page.click("#progress li:first-child button")
    page.fill("#report-form [name=title]", "")
    page.click("#progress li:last-child button")              # a later step does not open while an answer is missing
    assert page.is_visible("#report-form [name=title]") and "العنوان" in page.inner_text("#message")
    page.fill("#report-form [name=title]", "عنوان معدّل")
    page.click("#progress li:last-child button")
    assert "عنوان معدّل" in page.inner_text("#summary") and "مدرسة النور" in page.inner_text("#summary")
    page.click("#fill-demo")
    page.click("#send")
    page.wait_for_selector("#receipt:not([hidden])")
    assert world.client("coord_a").get("/api/incidents").json()["items"][0]["category"] == chosen


def test_area_map_opens_the_problems_of_one_area(page, world):
    page.set_viewport_size({"width": 1280, "height": 900})
    from backend.database import SessionLocal
    from backend.models import Camp
    with SessionLocal() as db:
        db.get(Camp, world.ids.a).name = "دير البلح"
        db.commit()
    page.reload()
    send(world.client(), report(world.ids.a, title="انسداد صرف"))
    login(page, "root")
    page.click("#tabs >> text=الوضع حسب المنطقة")
    page.focus(".map .spot")
    page.keyboard.press("Enter")
    page.wait_for_selector(".incident >> text=انسداد صرف")
