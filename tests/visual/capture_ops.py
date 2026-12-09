"""Capture every Ops screen and state in tests/visual/inventory.json from fixed data.

Opt-in: run through `node scripts/visual_compare.cjs --fixture ops --label <name>`.
The file name keeps it out of normal pytest discovery. It uses the same disposable
test database as the browser suite, so it refuses to start while a regression run
holds test-results/regression.lock.

Determinism: fixed seed (ops_fixture), Django clock frozen at FIXED_NOW, browser clock
frozen at the same instant, fixed sequences, fake public hosts in rendered URLs, and
stubbed GitHub, Google Sheets and local report sources. Nothing leaves the machine.
"""
import json
import os
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client

from fixture_capture import capture_screens, regression_lock, selected_screens  # noqa: F401 (fixture)
from ops_fixture import FIXED_NOW, seed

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


def test_capture_ops(regression_lock, live_server, settings, browser_endpoint, tmp_path):
    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    screens = selected_screens("ops")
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
        session = [("sessionid", client.cookies["sessionid"].value)]

        def prepare(screen):
            state.clear()
            state.update({key: True for key in screen.get("fixtureState", [])})
            return session

        capture_screens(screens=screens, live_server=live_server, browser_endpoint=browser_endpoint,
                        placeholders=placeholders, output=output, label=label, now=FIXED_NOW, prepare=prepare)
    finally:
        for patch in reversed(patches):
            patch.stop()
