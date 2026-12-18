"""Capture the bookings workspace and customer flow listed in tests/visual/inventory.json ("fixture": "bookings").

Opt-in: run through `node scripts/visual_compare.cjs --fixture bookings --label <name>`.
Covers the staff screens of a Plushie-shaped school (dashboard, Studio prep, reservations,
parties, setup, materials, settings) and its customer pages, for the fictional Stitch &
Story Studio (tests/visual/bookings_fixture.py). Each screen signs in as its own user
("signedIn"), or not at all for customer pages.

Determinism: fixed seed and identifiers, Django and browser clocks frozen at FIXED_NOW,
fixture-owned configs in a temporary BASE_DIR, no outside hosts.
"""
import os
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import call_command
from django.db import connection

from bookings_fixture import BOOKING_DEMOS, CONFIGS, FIXED_NOW, SLUG, review_party, seed
from fixture_capture import (capture_screens, config_base_dir, frozen_clock, regression_lock,  # noqa: F401 (fixture)
                             selected_screens, session_for)

pytestmark = [
    pytest.mark.browser,
    pytest.mark.django_db(transaction=True, reset_sequences=True),
    pytest.mark.skipif(not os.environ.get("PONTORA_VISUAL_OUTPUT"),
                       reason="Run through scripts/visual_compare.cjs --fixture bookings"),
]


def test_capture_bookings(regression_lock, live_server, settings, browser_endpoint, tmp_path):
    output = Path(os.environ["PONTORA_VISUAL_OUTPUT"])
    label = os.environ["PONTORA_VISUAL_LABEL"]
    screens = selected_screens("bookings")
    empty_studio = [s for s in screens if s.get("fixtureState") == ["empty_studio"]]
    screens = [s for s in screens if s not in empty_studio]
    output.mkdir(parents=True, exist_ok=True)

    settings.DEBUG = True
    settings.BASE_DIR = config_base_dir(tmp_path / "base", CONFIGS, BOOKING_DEMOS)
    settings.APP_BASE_URL = "https://app.pontora.test"
    settings.DEMO_BASE_URL = "https://demo.pontora.test"

    with frozen_clock(FIXED_NOW), \
            mock.patch("scheduling.experience_demo.config.local_database", return_value=True):
        assert connection.settings_dict["NAME"].startswith("test_")
        call_command("flush", interactive=False, verbosity=0)
        placeholders = seed()
        users = placeholders.pop("users")
        # Sessions are written before the browser starts: Django refuses database
        # calls inside Playwright's event loop.
        sessions = {name: session_for(users[name]) for name in {s["signedIn"] for s in screens if s.get("signedIn")}}
        # Capture the original inquiries before reviewing one or switching the intake policy.
        payment_states = (["money"], ["unavailable"], ["pending"], ["unknown"], ["refunding"])
        states = ([], ["incoming"], ["reviewed"], ["packages"], ["branding"], *payment_states,
                  ["prep_note"], ["co_owner"])
        assert all(s.get("fixtureState", []) in states for s in screens), "Unknown bookings fixture state"
        for state in states:
            group = [s for s in screens if s.get("fixtureState", []) == state]
            if state == ["money"] and any(s.get("fixtureState") in payment_states for s in screens):
                from bookings_fixture import prepare_payments
                settings.BASE_DIR = tmp_path / "base"
                prepare_payments(placeholders, users["bookings_owner"])
            if not group:
                continue
            if state == ["co_owner"]:
                from scheduling.models import SchedulingMembership
                peer = users["bookings_scheduler"]
                peer.is_staff = False
                peer.save(update_fields=["is_staff"])
                SchedulingMembership.objects.filter(user=peer).update(role="owner")
            if state == ["prep_note"]:
                from scheduling.models import Reservation
                Reservation.objects.filter(public_id=placeholders["reservation_paid"]).update(
                    internal_notes="Use the window table for this family.")
            if state == ["unavailable"]:
                from core.payments.models import PaymentOrder
                PaymentOrder.objects.filter(pk=placeholders["unpaid_order"]).update(
                    review_only=True, import_source="wix", import_reference="fixture-import")
            if state in (["pending"], ["unknown"], ["refunding"]):
                from bookings_fixture import payment_in_progress
                payment_in_progress(placeholders, users["bookings_owner"], state[0])
            if state == ["reviewed"]:
                review_party(users["bookings_owner"], placeholders["party_pending"], placeholders["room"])
            if state == ["packages"]:
                from scheduling.models import PartyPackage
                PartyPackage.objects.filter(pk=placeholders["package"]).update(is_published=True)
                policy = {"packages_only": True, "allow_approval_packages": True}
                config = {SLUG: {**CONFIGS[SLUG], "scheduling": {"party_booking": policy}}}
                settings.BASE_DIR = config_base_dir(tmp_path / "packages", config, BOOKING_DEMOS)
            if state == ["branding"]:
                settings.BASE_DIR = tmp_path / "base"
                from bookings_fixture import prepare_communications
                prepare_communications(placeholders)
            if state == ["incoming"]:
                from scheduling.models import IncomingDelivery
                placeholders["delivery"] = IncomingDelivery.objects.create(
                    level_id=placeholders["stock"], quantity=10, received=2,
                    arrives_on=FIXED_NOW.date() + timedelta(days=4)).pk
            capture_screens(screens=group, live_server=live_server, browser_endpoint=browser_endpoint,
                            placeholders=placeholders, output=output, label=label, now=FIXED_NOW,
                            prepare=lambda s: [("sessionid", sessions[s["signedIn"]])] if s.get("signedIn") else [])

        # Use exactly the shell fixture's empty studio for paired dashboard comparisons.
        if empty_studio:
            import shell_fixture
            call_command("flush", interactive=False, verbosity=0)
            settings.BASE_DIR = config_base_dir(tmp_path / "empty", shell_fixture.CONFIGS, shell_fixture.BOOKING_DEMOS)
            settings.BOOKINGS_LESSON_BOOKING_PREVIEW = True
            empty = shell_fixture.seed()
            cookie = session_for(empty.pop("users")["bookings_owner"])
            capture_screens(screens=empty_studio, live_server=live_server, browser_endpoint=browser_endpoint,
                            placeholders=empty, output=output, label=label, now=FIXED_NOW,
                            prepare=lambda screen: [("sessionid", cookie)])
