"""Real browser fixture sharing pytest-django's disposable database and live server."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.test import Client


@pytest.fixture
def browser_page(live_server, settings, request):
    from playwright.sync_api import sync_playwright
    settings.DEBUG = True
    settings.APP_BASE_URL = live_server.url
    settings.DEMO_BASE_URL = live_server.url
    output = Path(os.environ.get("PONTORA_BROWSER_OUTPUT", "test-results/browser"))
    output.mkdir(parents=True, exist_ok=True)
    name = request.node.name.replace("/", "_")
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900}, has_touch=True,
                                      reduced_motion="reduce")
        # Browser traffic is outside Python's socket guard. Permit only this test server.
        origin = urlsplit(live_server.url).netloc
        context.route("**/*", lambda route: route.continue_()
                      if urlsplit(route.request.url).netloc == origin else route.abort())
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            yield page
            assert not errors, errors
        finally:
            page.screenshot(path=str(output / (name + ".png")), full_page=True)
            context.tracing.stop(path=str(output / (name + ".zip")))
            browser.close()


def sign_in(page, live_server, user):
    """Use Django's real session store; login UI has a separate browser assertion."""
    def session():
        client = Client()
        client.force_login(user)
        return client.cookies['sessionid'].value
    page.context.add_cookies([{"name": "sessionid", "value": db_call(session),
                              "url": live_server.url}])


def db_call(operation):
    from django.db import connections
    def execute():
        try:
            return operation()
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(execute).result()


def assert_fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal page overflow"


def assert_accessible(page, selector='main'):
    page.add_script_tag(path=str(Path('node_modules/axe-core/axe.min.js').resolve()))
    violations = page.evaluate("""async selector => {
        const result = await axe.run(document.querySelector(selector), {
            runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa']}
        });
        return result.violations.map(v => ({id:v.id, impact:v.impact,
            targets:v.nodes.map(n => n.target)}));
    }""", selector)
    assert not violations, violations


def assert_separate(first, second):
    a, b = first.bounding_box(), second.bounding_box()
    assert a and b, "Expected both controls to be visible"
    assert (a["x"] + a["width"] <= b["x"] + 1 or b["x"] + b["width"] <= a["x"] + 1
            or a["y"] + a["height"] <= b["y"] + 1 or b["y"] + b["height"] <= a["y"] + 1), (a, b)
