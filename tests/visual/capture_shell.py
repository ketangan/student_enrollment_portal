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
import yaml
from django.core.management import call_command
from django.db import connection
from django.test import Client

from fixture_capture import ROOT, capture_screens, regression_lock, selected_screens  # noqa: F401 (fixture)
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


def fixture_base_dir(root):
    """A BASE_DIR whose configs are the fixture's own; templates and static come from the repository."""
    root.mkdir(parents=True)
    for name in ("templates", "static"):
        (root / name).symlink_to(ROOT / name)
    (root / "configs/schools").mkdir(parents=True)
    (root / "configs/booking_demos").mkdir()
    (root / "configs/customer_terms").symlink_to(ROOT / "configs/customer_terms")
    for slug, config in CONFIGS.items():
        (root / f"configs/schools/{slug}.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    for slug, config in BOOKING_DEMOS.items():
        (root / f"configs/booking_demos/{slug}.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    return root


def messages_cookie():
    from django.contrib.messages.storage.base import Message
    from django.contrib.messages.storage.cookie import CookieStorage
    from django.test import RequestFactory

    storage = CookieStorage(RequestFactory().get("/"))
    return storage._encode([Message(level, text) for level, text in FLASH_MESSAGES])


def session_for(user, *, demo=False):
    """A signed-in session; demo adds the marker a demo-link visit leaves behind."""
    client = Client()
    client.force_login(user)
    key = client.cookies["sessionid"].value
    if demo:
        from django.contrib.sessions.backends.db import SessionStore
        from core.views_login import DEMO_SESSION_TOKEN_KEY
        session = SessionStore(session_key=key)
        session[DEMO_SESSION_TOKEN_KEY] = DEMO_TOKEN_ID
        session.save()
    return key


def test_capture_shell(regression_lock, live_server, settings, browser_endpoint, tmp_path):
    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    screens = selected_screens("shell")
    output.mkdir(parents=True, exist_ok=True)

    settings.DEBUG = True
    settings.BASE_DIR = fixture_base_dir(tmp_path / "base")
    settings.APP_BASE_URL = "https://app.pontora.test"
    settings.DEMO_BASE_URL = "https://demo.pontora.test"
    # Public lesson trials are a local preview gate; the hosted booking flow runs only
    # against the preview database, which the test database stands in for here.
    settings.BOOKINGS_LESSON_BOOKING_PREVIEW = True

    with mock.patch("django.utils.timezone.now", return_value=FIXED_NOW), \
            mock.patch("scheduling.experience_demo.config.local_database", return_value=True):
        assert connection.settings_dict["NAME"].startswith("test_")
        call_command("flush", interactive=False, verbosity=0)
        placeholders = seed()
        users = placeholders.pop("users")
        # Sessions are written before the browser starts: Django refuses database
        # calls inside Playwright's event loop.
        flash = messages_cookie()
        sessions, cookies = {}, {}
        for screen in screens:
            states = set(screen.get("fixtureState", []))
            cookies[screen["id"]] = []
            if screen.get("signedIn"):
                key = (screen["signedIn"], "demo-session" in states)
                if key not in sessions:
                    sessions[key] = session_for(users[key[0]], demo=key[1])
                cookies[screen["id"]].append(("sessionid", sessions[key]))
            if "messages" in states:
                cookies[screen["id"]].append(("messages", flash))

        capture_screens(screens=screens, live_server=live_server, browser_endpoint=browser_endpoint,
                        placeholders=placeholders, output=output, label=label, now=FIXED_NOW,
                        prepare=lambda screen: cookies[screen["id"]])
