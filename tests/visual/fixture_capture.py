"""Shared machinery for fixed-data visual captures (capture_<fixture>.py).

Each fixture module provides its seed, its stubs and how a screen is signed in; this
module opens one isolated browser context per screen and viewport, runs the screen's
actions, and records the screenshot, DOM inspection and axe-core results. A capture that
fails is recorded as failed, never as a match.
"""
import fcntl
import functools
import json
import os
import re
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

import pytest
from testing.browser import inspect_design

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = json.loads((ROOT / "tests/visual/inventory.json").read_text())
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]


@pytest.fixture
def regression_lock():
    """Captures flush the shared test database, so they never overlap a regression run."""
    path = ROOT / "test-results/regression.lock"
    path.parent.mkdir(exist_ok=True)
    with path.open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pytest.fail("A regression run is using the test database. Capture after it finishes.")
        yield


@contextmanager
def frozen_clock(now):
    """Server time fixed at the fixture's moment, including the timesince filter, which reads the wall clock."""
    from django.template import defaultfilters
    timesince = defaultfilters.timesince
    with mock.patch("django.utils.timezone.now", return_value=now), \
            mock.patch.object(defaultfilters, "timesince", lambda d, other=None, *args, **kwargs:
                              timesince(d, other or now, *args, **kwargs)):
        yield


def config_base_dir(root, configs, booking_demos=None):
    """A BASE_DIR whose school configs are the fixture's own; templates and static come from the repository."""
    import yaml
    root.mkdir(parents=True)
    for name in ("templates", "static"):
        (root / name).symlink_to(ROOT / name)
    (root / "configs/schools").mkdir(parents=True)
    (root / "configs/booking_demos").mkdir()
    (root / "configs/customer_terms").symlink_to(ROOT / "configs/customer_terms")
    for slug, config in configs.items():
        (root / f"configs/schools/{slug}.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    for slug, config in (booking_demos or {}).items():
        (root / f"configs/booking_demos/{slug}.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    return root


def messages_cookie(messages):
    """A signed messages cookie: flash messages without a write on the server."""
    from django.contrib.messages.storage.base import Message
    from django.contrib.messages.storage.cookie import CookieStorage
    from django.test import RequestFactory

    storage = CookieStorage(RequestFactory().get("/"))
    return storage._encode([Message(level, text) for level, text in messages])


def session_for(user, *, demo_token=None, extra=None):
    """A signed-in session key; demo_token adds the marker a demo-link visit leaves behind, extra adds data."""
    from django.test import Client
    client = Client()
    client.force_login(user)
    key = client.cookies["sessionid"].value
    if demo_token is not None or extra:
        from django.contrib.sessions.backends.db import SessionStore
        from core.views_login import DEMO_SESSION_TOKEN_KEY
        session = SessionStore(session_key=key)
        if demo_token is not None:
            session[DEMO_SESSION_TOKEN_KEY] = demo_token
        session.update(extra or {})
        session.save()
    return key


def selected_screens(fixture):
    wanted = {name for name in os.environ.get("PONTORA_VISUAL_SCREENS", "").split(",") if name}
    screens = [screen for screen in INVENTORY["screens"] if screen.get("fixture") == fixture
               and (not wanted or screen["id"] in wanted)]
    if os.environ.get("PONTORA_DESIGN_GATE"):
        assert not wanted, "Do not narrow the required design gate"
        screens = [s for s in screens if s.get("designGate")]
    assert screens, f"No {fixture} fixture screens selected"
    return screens


def run_actions(page, actions, expected_invalid=None):
    for action in actions:
        if "click" in action:
            target = page.locator(action["click"]).first
            # Click actions only reveal UI (menus, dialogs, row details); they never submit or navigate.
            if target.evaluate("el => el.tagName === 'A' || el.type === 'submit' || !!el.closest('a')"):
                raise ValueError(f"Refusing to click a link or submit button: {action['click']}")
            if target.get_attribute("data-column-menu"):
                # Scrolling closes column filters. Settle horizontal table scrolling before clicking.
                target.scroll_into_view_if_needed()
                page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
            target.click()
            # Dialogs that fetch their content show a loading state first; wait for the loaded part
            # (networkidle alone can pass before the fetch starts).
            if action.get("waitFor"):
                page.locator(action["waitFor"]).first.wait_for()
        elif "openInline" in action:
            target = page.locator(action["openInline"]).first
            # Inline editors are links that a script turns into an in-page GET of the same form;
            # only those may be followed, and the page itself must not navigate.
            if not target.evaluate("el => el.matches('[data-inline-edit]')"):
                raise ValueError(f"openInline needs a [data-inline-edit] element: {action['openInline']}")
            before = page.url
            target.click()
            page.locator("[data-inline-editor]").first.wait_for()
            if page.url != before:
                raise ValueError(f"Inline editor navigated away from {before}")
        elif action.get("customNotice") is True:
            page.locator("[data-staff-notification] select[name=notification_template]").select_option("custom")
            page.locator("[data-customer-note] textarea").wait_for()
        elif "clearRequired" in action:
            field = page.locator(action["clearRequired"])
            if expected_invalid is None or not field.evaluate("""el =>
                el.matches('input[type=text]:required:enabled:not([readonly])') &&
                el.form && el.form.method === 'post' && el.form.action === location.href &&
                el.form.querySelectorAll('button[type=submit]').length === 1 &&
                !el.form.querySelector('[formaction],[formmethod]')"""):
                raise ValueError("Expected a required text field in a same-page POST editor")
            field.fill("")
            if not field.evaluate("el => el.validity.valueMissing"):
                raise ValueError("Field did not become invalid")
            field.evaluate("el => el.form.noValidate = true")
            with page.expect_navigation(wait_until="networkidle") as navigation:
                field.locator("xpath=ancestor::form").locator("button[type=submit]").click()
            response = navigation.value
            if (not response or response.status != 400 or response.request.method != "POST"
                    or response.request.redirected_from or not field.is_visible()
                    or field.get_attribute("aria-invalid") != "true"
                    or not field.locator("..").locator(".errorlist").is_visible()):
                raise ValueError("Expected a rejected edit with a visible field error")
            expected_invalid.append(response)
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
    if not any('data-notification-preview' in a.get('waitFor', '') or
               'data-message-target' in a.get('waitFor', '') for a in actions):
        page.wait_for_load_state("networkidle")


def wait_for_render(page):
    # A mounted composer schedules a debounced request even when collapsed.
    # Network idle alone can precede the request in a dynamically loaded editor.
    for module in page.locator("[data-staff-notification]:visible").all():
        if module.locator("input[type=checkbox]").first.is_checked() and module.locator("[data-preview-recipient]").input_value():
            module.locator('iframe[srcdoc]:not([srcdoc=""]):not([data-updating])').wait_for(state="attached")
    page.evaluate("document.fonts.ready")
    # Read control styles only after finite transitions, including hover, settle.
    page.wait_for_function("""() => !document.getAnimations().some(animation =>
        animation.playState === 'running' && Number.isFinite(animation.effect?.getComputedTiming().endTime)
    )""", polling=50)


def wait_for_email(page):
    # Chromium can leave sandboxed srcdoc frames below the fold unpainted
    # even in full-page screenshots. Wait for real email content and paint.
    preview = page.locator('iframe[data-preview-frame][srcdoc]:not([srcdoc=""]):visible')
    for frame in preview.all():
        frame.scroll_into_view_if_needed()
        body = frame.content_frame.locator("body")
        body.filter(has_text=re.compile(r"\S")).wait_for()
        body.evaluate("el => el.ownerDocument.fonts.ready.then(() => true)")
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")


def load_script(page, path):
    """Run an auditing script in the page through DevTools, not as a <script> element: a page's
    Content-Security-Policy would block an injected element, and bypassing CSP for the whole page
    could let its own blocked scripts run and change what is captured."""
    page.evaluate(Path(path).read_text() + "\n;undefined")


@functools.cache
def css_audit_selectors():
    """Selectors of every stylesheet the design-system audit counts as page CSS."""
    from core.design_system import audit
    sheets = [path for path in audit._files("static", ".css")
              if not audit.exempt(audit._rel(path)) and audit.counts_legacy_css(audit._rel(path))]
    return sorted({selector for path in sheets for selector in audit.css_selectors(audit._read(path))})


def write_css_audit(page, path, screen):
    """PONTORA_CSS_AUDIT=1: record which page-CSS selectors match this state, and every element's
    computed style, for the dead-rule proof in docs/design-system.md. Read-only."""
    load_script(page, ROOT / "scripts/visual/css-audit.cjs")
    coverage = page.evaluate("selectors => cssCoverage(selectors)", css_audit_selectors())
    styles = page.evaluate("styleSnapshot()")
    if screen["id"].startswith(("shell-bookings-", "bk-dashboard")) and screen["path"] == "/bookings/{bookings}/":
        # Keep the full audit. Also isolate every element outside the dashboard for review.
        outside = page.evaluate("""[...document.querySelectorAll('body *')].map(el => !el.closest('#content'))""")
        coverage["frameStyles"] = [style for style, keep in zip(styles, outside, strict=True) if keep]
        for selector in (".pt-appbar", "#booking-nav", "#user-menu-dropdown"):
            region = page.locator(selector)
            if region.is_visible():
                region.screenshot(path=path.with_suffix(f".{selector[1:]}.png"), animations="disabled")
    if screen["fixture"] == "school" and page.locator("section.booking-calendar").is_visible():
        outside = page.evaluate("""[...document.querySelectorAll('body *')].map(el => !el.closest('section.booking-calendar'))""")
        coverage["frameStyles"] = [style for style, keep in zip(styles, outside, strict=True) if keep]
        top = page.locator("section.booking-calendar").evaluate("el => el.getBoundingClientRect().top + scrollY")
        page.screenshot(path=path.with_suffix(".frame.png"), full_page=True, animations="disabled",
                        clip={"x": 0, "y": 0, "width": page.viewport_size["width"], "height": int(top)})
    path.write_text(json.dumps({**coverage, "styles": styles}))


def accessibility(page):
    load_script(page, ROOT / "node_modules/axe-core/axe.min.js")
    return page.evaluate("""async tags => {
        const result = await axe.run(document, {runOnly: {type: 'tag', values: tags}});
        return result.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,
            nodes: v.nodes.length, targets: v.nodes.slice(0, 5).map(n => n.target.join(' '))}));
    }""", AXE_TAGS)


def capture(browser, live_server, screen, viewport_name, placeholders, output, label, *, now, cookies=()):
    """One screen at one viewport in a fresh context. cookies: name/value pairs for the server's origin."""
    touch = viewport_name != "desktop"
    viewport = INVENTORY["viewports"][viewport_name]
    stem = f"{screen['id']}-{viewport_name}-{label}"
    context = browser.new_context(
        viewport=viewport, device_scale_factor=1, is_mobile=touch, has_touch=touch,
        color_scheme="light", locale="en-US", timezone_id="America/Los_Angeles", reduced_motion="reduce")
    origin = urlsplit(live_server.url).netloc
    blocked, errors = set(), []

    def guard(route):
        if urlsplit(route.request.url).netloc == origin:
            return route.continue_()
        blocked.add(urlsplit(route.request.url).netloc)
        return route.abort()

    context.route("**/*", guard)
    if cookies:
        context.add_cookies([{"name": name, "value": value, "url": live_server.url} for name, value in cookies])
    # Capture the initial terminal state, before its first status poll can
    # mutate the shared attempt for subsequent viewports. Date alone isn't enough.
    initial_payment = screen["id"] in {"bk-money-pending", "bk-money-unknown", "bk-money-refund-pending"}
    if initial_payment:
        context.clock.install(time=now - timedelta(seconds=1))
        context.clock.pause_at(now)
    else:
        context.clock.set_fixed_time(now)
    page = context.new_page()
    if screen.get("media") == "print":
        page.emulate_media(media="print")
    if initial_payment:
        page.on("request", lambda request: errors.append(f"Unexpected payment write: {request.method}")
                if request.method not in {"GET", "HEAD", "OPTIONS"} else None)
    page.set_default_timeout(15000)
    page.on("pageerror", lambda error: errors.append(f"JavaScript error: {error}"))
    # axe-core re-fetches stylesheets and resolves @import against the page URL, so
    # its requests are kept apart from the page's own (auditor, not application).
    phase = {"requests": errors}
    invalid, failures = [], []
    page.on("response", lambda response: failures.append((phase["requests"], response,
        f"HTTP {response.status} {urlsplit(response.url).path}"
        f" (from {urlsplit(response.request.headers.get('referer', '')).path or 'unknown'})"))
        if response.status >= 400 and urlsplit(response.url).netloc == origin else None)
    record = {"environment": label, "screen": screen["id"], "viewportName": viewport_name,
              "role": screen["role"], "roleVerified": True, "fixture": screen["fixture"]}
    try:
        response = page.goto(live_server.url + screen["path"].format(**placeholders), wait_until="networkidle")
        run_actions(page, screen.get("actions", []), invalid)
        if screen["id"] == "payments-resume":
            assert page.get_by_role("button", name="Resume checkout").is_visible()
        wait_for_render(page)
        if screen["id"].startswith(("bk-notice-", "bk-email-", "bk-guest-", "bk-calendar-cancel")):
            wait_for_email(page)
        load_script(page, ROOT / "scripts/visual/capture.cjs")
        data = page.evaluate("inspectDOM()")
        data["styleLeaks"] = page.evaluate("shellStyleLeaks()")
        data["design"] = inspect_design(page, screen.get("designGate", []),
                                        payments=screen["id"].startswith("payments-"))
        # Mobile emulation widens the layout viewport to fit wide content, so
        # innerWidth cannot reveal overflow; measure against the requested width.
        data["documentWidth"] = page.evaluate("document.documentElement.scrollWidth")
        data["overflow"] = data["documentWidth"] > viewport["width"]
        # Full-page emulation can resize the viewport and dismiss fixed column menus.
        column_menu = page.locator("[data-column-menu][aria-expanded=true]").count() > 0
        page.screenshot(path=str(output / f"{stem}.jpg"), type="jpeg", quality=85, full_page=not column_menu,
                        animations="disabled", caret="hide")
        if os.environ.get("PONTORA_CSS_AUDIT"):
            # A subfolder: the report reads every .json beside the images as a capture record.
            (output / "css-audit").mkdir(exist_ok=True)
            write_css_audit(page, output / "css-audit" / f"{stem}.json", screen)
        phase["requests"] = auditor = []
        if initial_payment:
            # axe uses browser timers. Keep the write guard active throughout.
            context.clock.resume()
        if touch and screen["id"] == "sch-instructor-edit":
            # Inspect the hours at their usable scroll position. A full-page capture
            # paints the sticky footer across the middle of a long phone form.
            handles = page.locator(".teacher-range input:visible")
            assert handles.count() >= 2, "Missing weekly hours"
            handles.last.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
            page.screenshot(path=str(output / f"{stem}-hours.jpg"), animations="disabled")
        violations = accessibility(page)
        if touch and screen["id"] == "bk-reservations":
            grid = page.locator(".reservation-table .pt-table-scroll")
            action = grid.locator("td.is-actions a").first
            assert grid.evaluate("el => getComputedStyle(el).overflowX") in ("auto", "scroll")
            grid.evaluate("el => el.scrollLeft = el.scrollWidth")
            box = action.bounding_box()
            assert box and 0 <= box["x"] <= viewport["width"] - box["width"], box
            assert min(box["width"], box["height"]) >= 44, box
            action.tap(trial=True, timeout=3000)
            grid.evaluate("el => el.scrollLeft = 0")
        if touch and screen["id"] == "sch-instructor-edit":
            # Verify every thumb, not just the shared track. Never submit the form.
            for handle in handles.all():
                point = handle.evaluate("""el => {
                    el.scrollIntoView({block: 'center', behavior: 'instant'});
                    const box = el.getBoundingClientRect();
                    const y = box.y + box.height / 2;
                    const hits = [];
                    for (let x = box.left; x < box.right; x++)
                        if (document.elementFromPoint(x, y) === el) hits.push(x);
                    return hits.length >= 24 ? [hits[Math.floor(hits.length / 2)], y] : null;
                }""")
                assert point, "Instructor time handle obscured or too small after scrolling"
                handle.evaluate("""el => el.addEventListener('pointerdown', event => {
                    el.touched = event.isTrusted && event.pointerType === 'touch';
                }, {once: true})""")
                page.touchscreen.tap(*point)
                assert handle.evaluate("el => el.touched"), "Tap missed the instructor time handle"
        # Determine if a sticky action bar obscures a flagged control even after scrolling.
        # Run only after recording the unmodified screenshot and accessibility results.
        for violation in violations:
            if violation["id"] == "target-size":
                violation["reachableAfterScroll"] = page.evaluate("""targets => targets.map(selector => {
                    const el = document.querySelector(selector);
                    if (!el) return null;
                    el.scrollIntoView({block: 'center', behavior: 'instant'});
                    const box = el.getBoundingClientRect();
                    // A range input may share its track with a second thumb.
                    // Probe across the track, not just its (often inactive) centre.
                    const y = box.y + box.height/2;
                    if (el.matches('input[type=range]')) {
                        for (let x = box.left; x < box.right; x += 4)
                            if (document.elementFromPoint(x, y) === el) return true;
                        return false;
                    }
                    return el.contains(document.elementFromPoint(box.x + box.width/2, y));
                })""", violation["targets"])
        # A screen that expects the sign-in page (role "public" on /login/) is captured, not inaccessible.
        for destination, failed, message in failures:
            if failed not in invalid:
                destination.append(message)
        health = ("failed" if response.status >= 400 or data["errorPage"] or errors
                  else "inaccessible" if data["login"] and not screen.get("signInPage") else "captured")
        record.update(data, health=health, errors=errors, httpStatus=response.status, image=f"{stem}.jpg",
                      url=screen["path"] if screen["path"].startswith("/pay/") else
                          urlsplit(page.url).path + ("?" + urlsplit(page.url).query if urlsplit(page.url).query else ""),
                      accessibility=violations, auditorRequests=auditor, blockedHosts=sorted(blocked))
    except Exception as error:  # Recorded as a failed capture; never an invented match.
        record.update(health="failed", controls=[], reason=f"{type(error).__name__}: {error}"[:500], errors=errors)
    finally:
        context.close()
    (output / f"{stem}.json").write_text(json.dumps(record, indent=2))
    return record


def capture_screens(*, screens, live_server, browser_endpoint, placeholders, output, label, now,
                    prepare=lambda screen: (), finish=lambda screen: None):
    """Capture every screen at each of its viewports.

    prepare(screen) runs before a screen and returns its cookies (session, messages);
    finish(screen) runs after it. Both let a fixture switch stubs or sign-in per screen.
    """
    from playwright.sync_api import sync_playwright
    from testing.browser import drain_server_requests

    results = []
    with drain_server_requests(live_server.url), sync_playwright() as playwright:
        browser = playwright.chromium.connect(browser_endpoint)
        try:
            for screen in screens:
                cookies = prepare(screen)
                try:
                    for viewport_name in screen.get("viewports", ["desktop", "phone"]):
                        results.append(capture(browser, live_server, screen, viewport_name, placeholders,
                                               output, label, now=now, cookies=cookies))
                finally:
                    finish(screen)
        finally:
            browser.close()
    failed = [f"{r['screen']}/{r['viewportName']}: {r.get('reason') or r.get('errors') or r['health']}"
              for r in results if r["health"] != "captured"]
    assert not failed, failed
    expected = {(s["id"], vp) for s in screens for vp in s.get("viewports", ["desktop", "phone"])}
    assert expected == {(r["screen"], r["viewportName"]) for r in results}
    problems = []
    for record in results:
        issues = list(record["design"]["issues"])
        if record["overflow"]:
            issues.append("horizontal overflow")
        if record["styleLeaks"]:
            issues.append("frame style leak")
        if record["accessibility"]:
            issues.extend("accessibility: " + v["id"] for v in record["accessibility"])
        if issues:
            problems.append(f"{record['screen']}/{record['viewportName']}: {', '.join(issues)}")
    assert not problems, "\n" + "\n".join(problems)
    return results
