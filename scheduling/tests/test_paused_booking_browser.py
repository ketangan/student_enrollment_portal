"""Exercise an issued customer link without starting checkout during an intake pause."""
import os

import pytest
from playwright.sync_api import expect

from scheduling.tests.test_customer_edits import (
    browser, demo, direct_party, local, package, party_booking, party_offering,
    policy, route, stripe_demo, workshop_booking,
)
from scheduling.tests.test_incoming_stock_browser import capture
from testing.browser import assert_fits, db_call

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser release stage")]


@pytest.fixture(params=["party", "workshop"])
def paused_hold(request):
    if request.param == "party":
        request.getfixturevalue("policy")
        item, _ = party_booking(request.getfixturevalue("client"), request.getfixturevalue("direct_party"))
    else:
        item, _ = workshop_booking(request.getfixturevalue("browser"), request.getfixturevalue("stripe_demo"))
    item.profile.native_reservations_enabled = False
    item.profile.save(update_fields=["native_reservations_enabled"])
    return item, route(item, "customer_payment")


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844), (768, 1024), (1024, 768)])
def test_edit_held_booking_during_pause(paused_hold, live_server, browser_page, width, height):
    item, path = paused_hold
    deadline = item.hold_until
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    page.goto(live_server.url + path)
    expect(page.get_by_text("Online payment is paused", exact=False)).to_be_visible()
    expect(page.locator('[data-booking-step="3"]')).not_to_contain_text("pay")
    expect(page.get_by_role("button", name="Continue to payment")).to_have_count(0)
    page.get_by_role("link", name="Edit details").click()
    if item.party_request_id:
        page.get_by_role("button", name="Your group").click()
        page.locator('[name="organizer_name"]').fill("Revised name")
        page.get_by_role("button", name="Review changes").click()
        for box in page.locator('.party-acknowledgments input[type=checkbox]:visible').all():
            box.check()
    else:
        page.locator('[name="purchaser_name"]').fill("Revised name")
        page.get_by_role("button", name="Review booking").click()
    save = page.get_by_role("button", name="Save changes")
    expect(save).to_be_visible()
    assert_fits(page)
    save.click()
    expect(page).to_have_url(live_server.url + path)
    expect(page.get_by_text("Revised name", exact=False).first).to_be_visible()
    assert_fits(page)
    capture(page, "paused-party" if item.party_request_id else "paused-workshop")
    db_call(item.refresh_from_db)
    assert item.hold_until == deadline and item.state == "held"
    assert item.snapshot["name"] == "Revised name"
    assert not db_call(lambda: item.order.attempts.exists())
