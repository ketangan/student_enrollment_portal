"""Capture the shared page shells listed in tests/visual/inventory.json ("fixture": "shell").

Opt-in: run through `node scripts/visual_compare.cjs --fixture shell --label <name>`.
Covers the staff shells (enrollment admin, bookings admin, teacher), the public shells
and the sign-in pages, for fictional schools that mirror each real configuration shape
(tests/visual/shell_fixture.py). Each screen signs in as its own user ("signedIn"), or
not at all for public pages.

Determinism: fixed seed, Django and browser clocks frozen at FIXED_NOW, fixture-owned
school configs in a temporary BASE_DIR (templates and static files are linked from the
repository), flash messages from a signed cookie rather than a write, no outside hosts.
"""
import os
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import call_command
from django.db import connection

from fixture_capture import (capture_screens, config_base_dir, frozen_clock, messages_cookie,  # noqa: F401 (fixture)
                             regression_lock, selected_screens, session_for)
from shell_fixture import BOOKING_DEMOS, CONFIGS, DEMO_TOKEN_ID, FIXED_NOW, seed

pytestmark = [
    pytest.mark.browser,
    pytest.mark.django_db(transaction=True, reset_sequences=True),
    pytest.mark.skipif(not os.environ.get("PONTORA_VISUAL_OUTPUT"),
                       reason="Run through scripts/visual_compare.cjs --fixture shell"),
]

# One of each level, as a page shows them after an action.
FLASH_MESSAGES = [
    (25, "Settings saved."),
    (20, "Invitations are sent from your school's address."),
    (30, "Two submissions are missing a parent email."),
    (40, "The calendar could not be updated. Try again."),
]


def test_capture_shell(regression_lock, live_server, settings, browser_endpoint, tmp_path, monkeypatch):
    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    screens = selected_screens("shell")
    output.mkdir(parents=True, exist_ok=True)

    settings.DEBUG = True
    settings.BASE_DIR = config_base_dir(tmp_path / "base", CONFIGS, BOOKING_DEMOS)
    settings.APP_BASE_URL = "https://app.pontora.test"
    settings.DEMO_BASE_URL = "https://demo.pontora.test"
    # Public lesson trials are a local preview gate; the hosted booking flow runs only
    # against the preview database, which the test database stands in for here.
    settings.BOOKINGS_LESSON_BOOKING_PREVIEW = True

    with frozen_clock(FIXED_NOW), \
            mock.patch("scheduling.experience_demo.config.local_database", return_value=True):
        assert connection.settings_dict["NAME"].startswith("test_")
        call_command("flush", interactive=False, verbosity=0)
        placeholders = seed()
        users = placeholders.pop("users")
        if any(screen["id"].startswith("payments-") for screen in screens):
            from shell_fixture import payment_bills
            placeholders.update(payment_bills(settings, users, monkeypatch))
        # Sessions are written before the browser starts: Django refuses database
        # calls inside Playwright's event loop.
        flash = messages_cookie(FLASH_MESSAGES)
        sessions, cookies = {}, {}
        for screen in screens:
            states = set(screen.get("fixtureState", []))
            cookies[screen["id"]] = []
            if screen["id"] == "payments-monthly-missing-session":
                continue
            if screen["id"] == "payments-monthly-checkout" or screen["path"].startswith("/pay/{school}/billing/"):
                from django.urls import resolve
                from django.test import Client
                from core.payments import recurring_customer
                from core.payments.models import RecurringAgreement
                payer = Client()
                if screen["id"] == "payments-monthly-checkout":
                    response = payer.post(screen["path"].split("?")[0].format(**placeholders), {"action": "continue"})
                    assert response.status_code == 302
                else:
                    match = resolve(screen["path"].format(**placeholders))
                    item = RecurringAgreement.objects.get(public_id=match.kwargs["public_id"])
                    session = payer.session
                    session[recurring_customer.GRANT] = dict(scope=recurring_customer._scope(item),
                                                              expires=(FIXED_NOW + recurring_customer.SESSION_LIFETIME).timestamp())
                    session.save()
                cookies[screen["id"]].append(("sessionid", payer.cookies["sessionid"].value))
            if screen.get("signedIn"):
                key = (screen["signedIn"], "demo-session" in states)
                if key not in sessions:
                    sessions[key] = session_for(users[key[0]], demo_token=DEMO_TOKEN_ID if key[1] else None)
                cookies[screen["id"]].append(("sessionid", sessions[key]))
            if "messages" in states:
                cookies[screen["id"]].append(("messages", flash))

        def prepare(screen):
            if screen["id"].startswith("payments-"):
                enabled = screen["id"] not in {"payments-recurring-paused", "payments-monthly-paused", "payments-settings-paused"}
                settings.PAYMENT_REQUEST_FIXTURES = dict.fromkeys(settings.PAYMENT_REQUEST_FIXTURES, enabled)
            return cookies[screen["id"]]

        capture_screens(screens=screens, live_server=live_server, browser_endpoint=browser_endpoint,
                        placeholders=placeholders, output=output, label=label, now=FIXED_NOW,
                        prepare=prepare)
