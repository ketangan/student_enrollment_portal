"""Exercise real staff forms; only the synthetic gateway emits payment evidence."""
import os
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from core.payments import customer, refunds
from .test_hosted_customer_payments import hosted
from core.payments.models import Refund, PaymentRequest
from scheduling.models import SchedulingProfile
from testing.browser import assert_accessible, assert_design, assert_fits, db_call, sign_in
from .payment_simulator import simulator
from .test_payment_workspace import activity, paid, toggle
from .test_standalone_payments import issue, result, studio

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


@pytest.mark.parametrize("browser_page", [False, True], indirect=True)
def test_demo_private_link(hosted, browser_page, live_server, settings):
    # browser_page serves over loopback; generated public links still require HTTPS.
    settings.DEMO_BASE_URL = "https://demo.example.test"
    actor, school, _, _ = hosted
    parts = urlsplit(db_call(lambda: customer.payment_url(issue(actor, school))))
    page = browser_page
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.goto(live_server.url + parts.path + "#" + parts.fragment)
    expect(page.get_by_text("Belt test", exact=True)).to_be_visible()
    assert parts.fragment and all(parts.fragment not in url for url in requests)
    assert "#" not in page.url
    assert page.reload().ok
    other = page.context.browser.new_page()
    try:
        assert other.goto(page.url).status == 404
    finally:
        other.close()


@pytest.mark.parametrize(("width", "height", "browser_page"), [
    (1280, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=["browser_page"])
def test_payment_journey(studio, live_server, browser_page, width, height, settings, mailoutbox):
    actor, school, api = studio
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, actor)
    page.goto(live_server.url + activity(school))
    expect(page.get_by_text("No bills found.")).to_be_visible()
    assert_design(page, "card heading", "button", payments=True)
    assert_fits(page)
    assert_accessible(page)
    page.get_by_role("button", name="Request payment").click()
    dialog = page.locator("dialog[open]")
    for label, value in [("Student", "Taylor"), ("Payer name", "Jordan"), ("Payer email", "example@example.test"),
                         ("Description", "Sheet music"), ("Amount, USD", "28.45")]:
        dialog.get_by_label(label).fill(value)
    assert_design(page, "dialog", "field", payments=True)
    assert_accessible(page, "dialog[open]")
    dialog.get_by_text("Create request").click()
    expect(page.get_by_role("heading", name="Sheet music")).to_be_visible()
    assert_design(page, "detail value", payments=True)
    assert_fits(page)
    assert_accessible(page)
    assert db_call(lambda: PaymentRequest.objects.get().order.total_cents) == 2845
    db_call(lambda: paid(actor, school))
    profile = db_call(lambda: SchedulingProfile.objects.create(school=school, enabled=True))
    for enabled in [True, False, True, False]:
        db_call(lambda: toggle(school, profile, enabled, enabled, not enabled))
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
        page.reload()
        expect(page.get_by_text("Awaiting payment")).to_be_visible()
    page.get_by_role("button", name="Cancel payment request").click()
    dialog.get_by_text("Keep request").click()
    page.get_by_role("button", name="Cancel payment request").click()
    dialog.get_by_text("Cancel payment request", exact=True).click()
    expect(page.locator(".pt-badge", has_text="Canceled")).to_be_visible()
    page.get_by_role("link", name="Activity").click()
    expect(page.get_by_role("button", name="Request payment")).to_have_count(0)
    page.get_by_label("Status").select_option("paid")
    page.get_by_role("button", name="Search", exact=True).click()
    page.get_by_role("link", name="View details", exact=False).click()
    page.get_by_role("button", name="Refund", exact=True).click()
    assert_design(page, "dialog", "field", payments=True)
    dialog.get_by_label("Amount, USD").fill("51.00")
    dialog.get_by_text("Refund $51.00").click()
    expect(dialog.get_by_text("Refund exceeds", exact=False)).to_be_visible()
    dialog.get_by_label("Amount, USD").fill("12.50")
    dialog.get_by_text("Refund $12.50").click()
    expect(page.locator(".pt-badge", has_text="Refund pending")).to_be_visible()
    expect(page.get_by_role("cell", name="Refund pending")).to_be_visible()

    def settle():
        refund = Refund.objects.get()
        assert refund.amount_cents == 1250
        refunds.apply_snapshot(refund, result(refund))
    db_call(settle)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    page.reload()
    expect(page.get_by_text("Partially refunded")).to_be_visible()
    assert_design(page, "detail value", payments=True)
    assert_fits(page)
    assert not api.mock_calls and not mailoutbox


@pytest.mark.parametrize(("width", "height", "browser_page"), [
    (1280, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=["browser_page"])
def test_staff_to_anonymous_checkout(simulator, live_server, browser_page, width, height, mailoutbox):
    actor, school, api = simulator
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=live_server.url)
    sign_in(page, live_server, actor)
    page.goto(live_server.url + activity(school))
    page.get_by_role("button", name="Request payment").click()
    dialog = page.locator("dialog[open]")
    for label, value in [("Student", "Private"), ("Payer name", "Sam Family"), ("Payer email", "sam@example.test"),
                         ("Description", "Recital fee"), ("Amount, USD", "42.25")]:
        dialog.get_by_label(label).fill(value)
    dialog.get_by_text("Create request").click()
    expect(page.get_by_role("heading", name="Recital fee")).to_be_visible()
    staff_url = page.url
    page.get_by_role("button", name="Copy payment link").click()
    expect(page.get_by_role("button", name="Copied")).to_be_visible()
    url = page.evaluate("navigator.clipboard.readText()")
    assert url.startswith(live_server.url + "/pay/studio/")
    page.context.clear_cookies()
    page.goto(url)
    expect(page.get_by_text("Sam", exact=True)).to_be_visible()
    expect(page.get_by_text("Private")).to_have_count(0)
    assert_accessible(page)
    assert_accessible(page, "footer")
    assert_design(page, "summary", "total", "button", payments=True)
    assert_fits(page)
    pay = page.get_by_role("button", name="Continue to secure checkout")
    pay.click()
    page.get_by_text("Leave checkout").click()
    page.get_by_role("button", name="Resume checkout").click()
    page.get_by_text("Simulate decline").click()
    expect(page.get_by_role("heading", name="Payment failed")).to_be_visible()
    assert_design(page, "summary", "button", payments=True)
    assert_fits(page)
    pay.click()
    checkout_url = page.url
    page.get_by_text("Return before confirmation").click()
    page.get_by_text("Refresh status").click()
    expect(page.get_by_role("heading", name="Payment processing")).to_be_visible()
    expect(pay).to_have_count(0)
    page.goto(checkout_url)
    page.get_by_text("Simulate payment").click()
    expect(page.get_by_role("heading", name="Payment received")).to_be_visible()
    page.goto(url)
    expect(pay).to_have_count(0)
    assert_design(page, "summary", "total", payments=True)
    assert_fits(page)
    sign_in(page, live_server, actor)
    page.goto(staff_url)
    expect(page.locator(".pt-badge", has_text="Paid")).to_be_visible()
    expect(page.get_by_text("Payment failed")).to_be_visible()
    expect(page.get_by_text("Payment verified")).to_be_visible()
    assert_design(page, "detail value", payments=True)
    assert_fits(page)
    assert db_call(lambda: PaymentRequest.objects.get().order.entries.get().amount_cents) == 4225
    api.checkout.sessions.create.assert_called_once()
    assert not mailoutbox
