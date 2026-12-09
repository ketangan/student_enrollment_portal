"""Capture every Ops screen and state in tests/visual/inventory.json from fixed data.

Opt-in: run through `node scripts/visual_compare.cjs --fixture ops --label <name>`.
The file name keeps it out of normal pytest discovery. It uses the same disposable
test database as the browser suite, so it refuses to start while a regression run
holds test-results/regression.lock.

Determinism: fixed seed (ops_fixture), Django clock frozen at FIXED_NOW, browser clock
frozen at the same instant, fixed sequences, fake public hosts in rendered URLs, and
stubbed GitHub, Google Sheets and local report sources. Nothing leaves the machine.
"""
import fcntl
import json
import os
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client

from ops_fixture import FIXED_NOW, seed
from testing.browser import drain_server_requests

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = json.loads((ROOT / "tests/visual/inventory.json").read_text())
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]
MOCK_SOURCE = '''"""Fixture copy of the mock page generator."""


def render_mock(school):
    return f"<h1>{school.name}</h1>"
'''
CLICK_RECORDS = [
    {"timestamp": "2026-11-10T16:42:00Z", "school_name": "Harbor Arts Academy", "website": "https://harbor-arts-academy.example.test",
     "path": "/mocks/harbor-arts/bold-studio/", "gesture_type": "click", "lead_id": "L-1042", "utm_source": "email",
     "utm_medium": "outreach", "utm_campaign": "website_mock", "tracking_kind": "mock", "referer": ""},
    {"timestamp": "2026-11-09T21:05:00Z", "school_name": "Cedar Music School", "website": "https://cedar-music-school.example.test",
     "path": "/mocks/cedar-music/classic/", "gesture_type": "scroll", "lead_id": "L-1043", "utm_source": "email",
     "utm_medium": "outreach", "utm_campaign": "website_mock", "tracking_kind": "mock", "referer": "https://mail.example.test/"},
    {"timestamp": "2026-11-07T15:30:00Z", "school_name": "Willow Swim Club", "website": "https://willow-swim-club.example.test",
     "path": "/demo/", "gesture_type": "click", "lead_id": "L-1044", "utm_source": "linkedin",
     "utm_medium": "social", "utm_campaign": "fall_outreach", "tracking_kind": "demo", "referer": ""},
]

pytestmark = [
    pytest.mark.browser,
    pytest.mark.django_db(transaction=True, reset_sequences=True),
    pytest.mark.skipif(not os.environ.get("PONTORA_VISUAL_OUTPUT"),
                       reason="Run through scripts/visual_compare.cjs --fixture ops"),
]


@pytest.fixture
def regression_lock():
    path = ROOT / "test-results/regression.lock"
    path.parent.mkdir(exist_ok=True)
    with path.open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pytest.fail("A regression run is using the test database. Capture after it finishes.")
        yield


def sample_report(folder):
    """A minimal saved comparison so the UI Baselines page shows its populated state."""
    run = folder / "fixture-run"
    run.mkdir(parents=True)
    (run / "report.json").write_text(json.dumps({
        "title": "Fixture comparison", "generatedAt": "2026-11-10T17:30:00.000Z",
        "summary": {"unchanged": 3}, "rows": []}))
    (run / "index.html").write_text(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Fixture comparison</title></head>"
        "<body style='font:14px system-ui;margin:24px'><h1>Fixture comparison</h1><p>3 unchanged</p></body></html>")


def fixture_patches(state, baselines):
    from core.services import outreach_clicks

    def fetch_source(source):
        if state.get("mock-source-error"):
            from core.services.mock_template_sources import MockTemplateSourceError
            raise MockTemplateSourceError("GitHub returned 503 while loading the source file.")
        return {"content": MOCK_SOURCE, "sha": "0000000"}

    def click_records(tab_name=outreach_clicks.CLICK_LOG_VIEW_TAB):
        if state.get("click-log-error"):
            raise outreach_clicks.OutreachClickLogLoadError(
                f"Could not read {tab_name} from the outreach Google Sheet: 503 Service Unavailable")
        return [dict(record) for record in CLICK_RECORDS]

    def raw_click_records():
        return [(index + 2, dict(record)) for index, record in enumerate(CLICK_RECORDS)]

    def baseline_root():
        return baselines / ("empty" if state.get("baselines-empty") else "saved")

    return [
        mock.patch("django.utils.timezone.now", return_value=FIXED_NOW),
        mock.patch("core.views_ops.fetch_mock_template_source", side_effect=fetch_source),
        mock.patch.object(outreach_clicks, "_read_click_log_records", side_effect=click_records),
        mock.patch.object(outreach_clicks, "_read_raw_click_log_records", side_effect=raw_click_records),
        mock.patch("core.views_visual_baselines.root", side_effect=baseline_root),
    ]


def run_actions(page, actions):
    for action in actions:
        if "click" in action:
            target = page.locator(action["click"]).first
            # Click actions only reveal UI (menus, dialogs, details); they never submit or navigate.
            if target.evaluate("el => el.tagName === 'A' || el.type === 'submit' || !!el.closest('a')"):
                raise ValueError(f"Refusing to click a link or submit button: {action['click']}")
            target.click()
        elif "submitInvalid" in action:
            button = page.locator(action["submitInvalid"]).first
            # Error states only: submit the page's own form without filling it in.
            target = button.evaluate("b => b.form && new URL(b.form.action, location.href).pathname")
            if target != urlsplit(page.url).path:
                raise ValueError(f"Refusing to submit a form that posts elsewhere: {target}")
            # Skip browser validation so the server-side error state renders.
            page.evaluate("document.querySelectorAll('form').forEach(form => form.noValidate = true)")
            with page.expect_navigation(wait_until="networkidle"):
                button.click()
        else:
            raise ValueError(f"Unknown capture action: {action}")
    page.wait_for_load_state("networkidle")


def accessibility(page):
    page.add_script_tag(path=str(ROOT / "node_modules/axe-core/axe.min.js"))
    return page.evaluate("""async tags => {
        const result = await axe.run(document, {runOnly: {type: 'tag', values: tags}});
        return result.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,
            nodes: v.nodes.length, targets: v.nodes.slice(0, 5).map(n => n.target.join(' '))}));
    }""", AXE_TAGS)


def capture(browser, live_server, session, screen, viewport_name, placeholders, output, label):
    phone = viewport_name == "phone"
    viewport = INVENTORY["viewports"][viewport_name]
    stem = f"{screen['id']}-{viewport_name}-{label}"
    context = browser.new_context(
        viewport=viewport, device_scale_factor=1, is_mobile=phone, has_touch=phone,
        color_scheme="light", locale="en-US", timezone_id="America/Los_Angeles", reduced_motion="reduce")
    origin = urlsplit(live_server.url).netloc
    blocked, errors = set(), []

    def guard(route):
        if urlsplit(route.request.url).netloc == origin:
            return route.continue_()
        blocked.add(urlsplit(route.request.url).netloc)
        return route.abort()

    context.route("**/*", guard)
    context.add_cookies([{"name": "sessionid", "value": session, "url": live_server.url}])
    context.clock.set_fixed_time(FIXED_NOW)
    page = context.new_page()
    page.set_default_timeout(15000)
    page.on("pageerror", lambda error: errors.append(f"JavaScript error: {error}"))
    # axe-core re-fetches stylesheets and resolves @import against the page URL, so
    # its requests are kept apart from the page's own (auditor, not application).
    phase = {"requests": errors}
    page.on("response", lambda response: phase["requests"].append(
        f"HTTP {response.status} {urlsplit(response.url).path}"
        f" (from {urlsplit(response.request.headers.get('referer', '')).path or 'unknown'})")
        if response.status >= 400 and urlsplit(response.url).netloc == origin else None)
    record = {"environment": label, "screen": screen["id"], "viewportName": viewport_name,
              "role": screen["role"], "roleVerified": True, "fixture": screen["fixture"]}
    try:
        response = page.goto(live_server.url + screen["path"].format(**placeholders), wait_until="networkidle")
        run_actions(page, screen.get("actions", []))
        page.evaluate("document.fonts.ready")
        page.add_script_tag(path=str(ROOT / "scripts/visual/capture.cjs"))
        data = page.evaluate("inspectDOM()")
        # Mobile emulation widens the layout viewport to fit wide content, so
        # innerWidth cannot reveal overflow; measure against the requested width.
        data["documentWidth"] = page.evaluate("document.documentElement.scrollWidth")
        data["overflow"] = data["documentWidth"] > viewport["width"]
        page.screenshot(path=str(output / f"{stem}.jpg"), type="jpeg", quality=85, full_page=True,
                        animations="disabled", caret="hide")
        phase["requests"] = auditor = []
        violations = accessibility(page)
        health = ("failed" if response.status >= 400 or data["errorPage"] or errors
                  else "inaccessible" if data["login"] else "captured")
        record.update(data, health=health, errors=errors, httpStatus=response.status, image=f"{stem}.jpg",
                      url=urlsplit(page.url).path + ("?" + urlsplit(page.url).query if urlsplit(page.url).query else ""),
                      accessibility=violations, auditorRequests=auditor, blockedHosts=sorted(blocked))
    except Exception as error:  # Recorded as a failed capture; never an invented match.
        record.update(health="failed", controls=[], reason=f"{type(error).__name__}: {error}"[:500], errors=errors)
    finally:
        context.close()
    (output / f"{stem}.json").write_text(json.dumps(record, indent=2))
    return record


def test_capture_ops(regression_lock, live_server, settings, browser_endpoint, tmp_path):
    from playwright.sync_api import sync_playwright

    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    wanted = {name for name in os.environ.get("PONTORA_VISUAL_SCREENS", "").split(",") if name}
    screens = [screen for screen in INVENTORY["screens"] if screen.get("fixture") == "ops"
               and (not wanted or screen["id"] in wanted)]
    assert screens, "No Ops fixture screens selected"
    output.mkdir(parents=True, exist_ok=True)

    settings.DEBUG = True
    # Different fake hosts: rendered links stay stable and Ops shows both environments.
    settings.APP_BASE_URL = "https://app.pontora.test"
    settings.DEMO_BASE_URL = "https://demo.pontora.test"
    settings.MOCKS_PORTAL_URL = "https://mocks.pontora.test/"
    settings.MOCK_TEMPLATE_SHEET_URL = "https://sheets.example.test/mock-templates"
    settings.ANTHROPIC_API_KEY = settings.RENDER_API_KEY = settings.RENDER_SERVICE_ID = ""
    baselines = tmp_path / "baselines"
    (baselines / "empty").mkdir(parents=True)
    sample_report(baselines / "saved")

    state = {}
    patches = fixture_patches(state, baselines)
    for patch in patches:
        patch.start()
    try:
        # Rows seeded by data migrations survive in a reused test database; start
        # empty so identifiers shown on screen (audit #, incident #) are stable.
        assert connection.settings_dict["NAME"].startswith("test_")
        call_command("flush", interactive=False, verbosity=0)
        placeholders = seed()
        client = Client()
        client.force_login(placeholders.pop("signed_in"))
        session = client.cookies["sessionid"].value
        results = []
        with drain_server_requests(live_server.url), sync_playwright() as playwright:
            browser = playwright.chromium.connect(browser_endpoint)
            try:
                for screen in screens:
                    state.clear()
                    state.update({key: True for key in screen.get("fixtureState", [])})
                    for viewport_name in screen.get("viewports", ["desktop", "phone"]):
                        results.append(capture(browser, live_server, session, screen, viewport_name,
                                               placeholders, output, label))
            finally:
                browser.close()
    finally:
        for patch in reversed(patches):
            patch.stop()
    failed = [f"{r['screen']}/{r['viewportName']}: {r.get('reason') or r.get('errors')}"
              for r in results if r["health"] != "captured"]
    assert not failed, failed
