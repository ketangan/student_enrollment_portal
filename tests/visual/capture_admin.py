"""Capture the school admin screens listed in tests/visual/inventory.json ("fixture": "admin").

Opt-in: run through `node scripts/visual_compare.cjs --fixture admin --label <name>`.
Covers the enrollment admin of a school with a working pipeline (dashboard, submissions,
leads, programs, email templates, reports, broadcasts, settings) for the fictional Cedar
Music School, plus plan gating on Birch Art Studio (tests/visual/admin_fixture.py). Each
staff screen signs in as its own user ("signedIn"); enrollment confirmations are anonymous.

Determinism: fixed seed and identifiers, Django and browser clocks frozen at FIXED_NOW,
fixture-owned configs in a temporary BASE_DIR, no outside hosts.
"""
import os
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client

from admin_fixture import BOOKING_DEMOS, CONFIGS, CEDAR, FIXED_NOW, broadcast_draft, seed
from fixture_capture import (capture_screens, config_base_dir, frozen_clock, regression_lock,  # noqa: F401 (fixture)
                             selected_screens, session_for)

pytestmark = [
    pytest.mark.browser,
    pytest.mark.django_db(transaction=True, reset_sequences=True),
    pytest.mark.skipif(not os.environ.get("PONTORA_VISUAL_OUTPUT"),
                       reason="Run through scripts/visual_compare.cjs --fixture admin"),
]


def test_capture_admin(regression_lock, live_server, settings, browser_endpoint, tmp_path):
    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    screens = selected_screens("admin")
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
        sessions = {key(s): session_for(users[s["signedIn"]], extra=session_state(s))
                    for s in screens if s.get("signedIn")}
        # The success page consumes the anonymous notice once, so give each
        # viewport its own synthetic session.
        captures = []
        for screen in screens:
            if screen.get("fixtureState") != ["waitlisted"]:
                captures.append(screen)
                continue
            for viewport in screen["viewports"]:
                session = Client().session
                session[f"apply_receipt:{CEDAR}"] = {"waitlisted": True}
                session.save()
                captures.append({**screen, "viewports": [viewport], "notice_session": session.session_key})

        def cookies(screen):
            if screen.get("signedIn"):
                return [("sessionid", sessions[key(screen)])]
            return [("sessionid", screen["notice_session"])] if "notice_session" in screen else []

        capture_screens(screens=captures, live_server=live_server, browser_endpoint=browser_endpoint,
                        placeholders=placeholders, output=output, label=label, now=FIXED_NOW,
                        prepare=cookies)


def key(screen):
    return screen["signedIn"], tuple(screen.get("fixtureState", []))


def session_state(screen):
    """Session data a screen's fixtureState puts in place before the page loads."""
    states = set(screen.get("fixtureState", []))
    return {"broadcast_draft": broadcast_draft(CEDAR)} if "broadcast-draft" in states else {}
