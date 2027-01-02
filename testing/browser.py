"""Real browser fixture sharing pytest-django's disposable database and live server."""
import os
import json
import selectors
import subprocess
from contextlib import contextmanager
from threading import Condition, get_ident
from importlib.metadata import version
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.test import Client
from django.core.signals import request_started, request_finished


@contextmanager
def drain_server_requests(server_url, timeout=15):
    """Finish live-server work before pytest flushes its transactional database."""
    port = str(urlsplit(server_url).port)
    condition, active = Condition(), {}

    def started(sender, environ, **kwargs):
        if str(environ.get('SERVER_PORT')) == port:
            with condition:
                active[get_ident()] = environ.get('PATH_INFO', 'unknown request')

    def finished(sender, **kwargs):
        with condition:
            active.pop(get_ident(), None)
            condition.notify_all()

    request_started.connect(started, weak=False)
    request_finished.connect(finished, weak=False)
    try:
        yield
    finally:
        try:
            with condition:
                if not condition.wait_for(lambda: not active, timeout=timeout):
                    raise RuntimeError(f'Live-server requests did not finish before cleanup: {list(active.values())}')
        finally:
            request_started.disconnect(started)
            request_finished.disconnect(finished)


@pytest.fixture(scope="session")
def browser_endpoint():
    """Keep Playwright's async loop out of Django's synchronous fixture thread."""
    server = subprocess.Popen(
        ["node", str(Path(__file__).with_name("browser_server.cjs"))],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        with selectors.DefaultSelector() as ready:
            ready.register(server.stdout, selectors.EVENT_READ)
            if not ready.select(timeout=30):
                raise RuntimeError("Timed out starting the test browser")
            details = json.loads(server.stdout.readline())
        if details["version"].split(".")[:2] != version("playwright").split(".")[:2]:
            raise RuntimeError("Python and Node Playwright major/minor versions must match")
        yield details["endpoint"]
    finally:
        server.stdin.close()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        server.stdout.close()


@pytest.fixture
def browser_page(live_server, settings, request, browser_endpoint):
    from playwright.sync_api import sync_playwright
    settings.DEBUG = True
    settings.APP_BASE_URL = live_server.url
    settings.DEMO_BASE_URL = live_server.url
    output = Path(os.environ.get("PONTORA_BROWSER_OUTPUT", "test-results/browser"))
    output.mkdir(parents=True, exist_ok=True)
    name = request.node.name.replace("/", "_")
    errors = []
    # Closing a browser cancels its requests, not Django's in-flight handlers.
    with drain_server_requests(live_server.url), sync_playwright() as playwright:
        browser = playwright.chromium.connect(browser_endpoint)
        context = browser.new_context(viewport={"width": 1440, "height": 900},
                                      has_touch=getattr(request, 'param', True),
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
            try:
                page.screenshot(path=str(output / (name + ".png")), full_page=True)
                context.tracing.stop(path=str(output / (name + ".zip")))
            finally:
                try:
                    context.close()
                finally:
                    browser.close()


@pytest.fixture
def quiet_browser_page(browser_page, mailoutbox):
    """For access journeys that expect no mail and intentionally visit denied URLs."""
    errors = []
    denied_documents = {}

    def record_response(response):
        if response.status in (403, 404) and response.request.resource_type == "document":
            denied_documents[response.url] = response.status

    def record_console(message):
        if message.type != "error":
            return
        url = message.location.get("url", "")
        # The loopback-only browser guard aborts the optional font stylesheets.
        if (url.partition("?")[0] in {"https://fonts.googleapis.com/css", "https://fonts.googleapis.com/css2"}
                and message.text == "Failed to load resource: net::ERR_FAILED"):
            return
        status = denied_documents.get(url)
        if status and message.text.startswith(f"Failed to load resource: the server responded with a status of {status} "):
            return
        errors.append(message.text)

    browser_page.on("response", record_response)
    browser_page.on("console", record_console)
    yield browser_page
    assert not errors, errors
    assert not mailoutbox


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


def inspect_design(page, required=(), *, payments=False):
    """One rendered contract for browser journeys and fixed-data screenshots."""
    script = Path(__file__).resolve().parents[1] / "scripts/visual/design.js"
    return page.evaluate(script.read_text(), {"required": list(required), "payments": payments})


def assert_design(page, *required, payments=False):
    page.wait_for_load_state("load")
    page.evaluate("document.fonts.ready")
    result = inspect_design(page, required, payments=payments)
    assert not result["issues"], result["issues"]


def assert_fits(page):
    # A POST navigation can expose its HTML before imported styles finish loading.
    page.wait_for_load_state('load')
    page.evaluate('document.fonts.ready')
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
