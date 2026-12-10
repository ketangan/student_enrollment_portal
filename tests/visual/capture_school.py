"""Capture the simplified school layout screens in tests/visual/inventory.json ("fixture": "school").

Opt-in: run through `node scripts/visual_compare.cjs --fixture school --label <name>`.
Covers scheduling inside a school's admin (schedule, instructors, rooms, session editors,
lessons, trials, group classes, teacher workspace, public class pages) and that school's
enrollment admin, for three fictional schools shaped as the configurations that use the
layout (tests/visual/school_fixture.py). Each screen signs in as its own user ("signedIn").

Determinism: fixed seed and identifiers, Django and browser clocks frozen at FIXED_NOW,
fixture-owned configs in a temporary BASE_DIR, no outside hosts.
"""
import os
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection

from school_fixture import BOOKING_DEMOS, CONFIGS, FIXED_NOW, seed
from fixture_capture import (capture_screens, config_base_dir, frozen_clock, regression_lock,  # noqa: F401 (fixture)
                             selected_screens, session_for)

pytestmark = [
    pytest.mark.browser,
    pytest.mark.django_db(transaction=True, reset_sequences=True),
    pytest.mark.skipif(not os.environ.get("PONTORA_VISUAL_OUTPUT"),
                       reason="Run through scripts/visual_compare.cjs --fixture school"),
]


def test_capture_school(regression_lock, live_server, settings, browser_endpoint, tmp_path):
    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    screens = selected_screens("school")
    output.mkdir(parents=True, exist_ok=True)

    settings.DEBUG = True
    settings.BASE_DIR = config_base_dir(tmp_path / "base", CONFIGS, BOOKING_DEMOS)
    settings.APP_BASE_URL = "https://app.pontora.test"
    settings.DEMO_BASE_URL = "https://demo.pontora.test"

    with frozen_clock(FIXED_NOW):
        assert connection.settings_dict["NAME"].startswith("test_")
        call_command("flush", interactive=False, verbosity=0)
        placeholders = seed()
        users = placeholders.pop("users")
        # Sessions are written before the browser starts: Django refuses database
        # calls inside Playwright's event loop.
        sessions = {name: session_for(users[name]) for name in {s["signedIn"] for s in screens if s.get("signedIn")}}
        capture_screens(screens=screens, live_server=live_server, browser_endpoint=browser_endpoint,
                        placeholders=placeholders, output=output, label=label, now=FIXED_NOW,
                        prepare=lambda screen: [("sessionid", sessions[screen["signedIn"]])] if screen.get("signedIn") else [])
