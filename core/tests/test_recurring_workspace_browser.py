"""Real staff navigation against synthetic, provider-confirmed fixtures."""
import os
import re

import pytest
from django.test import Client
from django.utils import timezone
from playwright.sync_api import expect

from core.payments import recurring, recurring_customer
from core.payments.models import RecurringAgreement, Refund
from testing.browser import assert_accessible, assert_design, assert_fits, db_call, sign_in
from .test_payment_workspace import activity
from .test_recurring_customer import control
from .test_recurring_payments import activate, charge, data, failed
from .test_standalone_payments import studio

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]

@pytest.mark.parametrize(("width", "height", "browser_page"), [
    (1280, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=["browser_page"])
def test_monthly_payer(studio, live_server, browser_page, width, height, settings, mailoutbox, tmp_path):
    actor, school, api = studio
    settings.DEMO_BASE_URL = settings.APP_BASE_URL = live_server.url
    item = db_call(lambda: recurring.offer(actor, school, **data()))
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=live_server.url)
    sign_in(page, live_server, actor)
    page.goto(live_server.url + activity(school))
    page.get_by_role("link", name="Recurring billing").click()
    page.get_by_role("link", name="View details").click()
    expect(page.get_by_role("button", name="Create authorization link")).to_be_visible()
    assert_design(page, "detail label", "detail value", payments=True)
    page.get_by_role("button", name="Create authorization link").click()
    replace = page.get_by_role("button", name="Replace authorization link")
    original = db_call(lambda: RecurringAgreement.objects.get(pk=item.pk).link_key)
    replace.click()
    assert_design(page, "dialog", payments=True)
    page.get_by_role("button", name="Keep current link").click()
    assert db_call(lambda: RecurringAgreement.objects.get(pk=item.pk).link_key) == original
    replace.click()
    with page.expect_navigation():
        page.get_by_role("button", name="Replace link", exact=True).evaluate(
            "button => { button.click(); if (!button.disabled) throw Error('Replace still enabled'); button.click(); }"
        )
    expect(replace).to_be_visible()
    assert db_call(lambda: RecurringAgreement.objects.get(pk=item.pk).link_key) != original
    page.get_by_role("button", name="Copy authorization link").click()
    expect(page.get_by_role("button", name="Copied")).to_be_visible()
    link = page.evaluate("navigator.clipboard.readText()")
    assert link.startswith(live_server.url + "/pay/studio/monthly/")
    page.context.clear_cookies()
    page.goto(link)
    assert_design(page, "summary", "total", payments=True)
    assert_fits(page)
    assert_accessible(page)
    if width == 390:
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        page.reload()
        expect(page.get_by_text("Payments are unavailable")).to_be_visible()
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        page.reload()
        page.get_by_text("Continue to secure checkout").click()
        page.reload()
        page.get_by_text("Go back").click()
    page.get_by_text("Continue to secure checkout").click()
    expect(page.get_by_role("heading", name="Authorize monthly payments")).to_be_visible()
    assert_design(page, "summary", "button", payments=True)
    assert_fits(page)
    assert_accessible(page)
    authorize = page.get_by_role("button", name="Authorize monthly payment", exact=True)
    if width == 1280:
        other = page.context.new_page()
        other.goto(link)
        other.get_by_text("Continue to secure checkout").click()
        expect(other.get_by_label("I authorize")).to_be_visible()
        other.close()
        page.get_by_label("I authorize").check()
        authorize.click()
        expect(page.get_by_text("Please review the current terms", exact=False)).to_be_visible()
        page.get_by_text("Continue to secure checkout").click()
        page.get_by_label("I authorize").press("Space")
        authorize.press("Enter")
    else:
        page.get_by_label("I authorize").check()
        authorize.dblclick()
    expect(page.get_by_role("heading", name="Payment received")).to_be_visible()
    assert_design(page, "summary", "total", payments=True)
    expect(page.locator(".pt-summary__total dt")).to_have_text("Total paid")
    if width == 390:
        page.go_back()
        expect(page.get_by_role("heading", name="Payment received")).to_be_visible()
    assert_fits(page)
    assert_accessible(page)
    with page.expect_download() as download:
        page.get_by_text("Download receipt").click()
    download.value.save_as(tmp_path / "receipt.txt")
    receipt = (tmp_path / "receipt.txt").read_text()
    assert "Paid USD 50.00" in receipt
    assert not re.search(r"\b(test|testing|sandbox|simulated)\b", receipt, re.I)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    page.get_by_text("Manage billing", exact=True).click()
    page.get_by_text("Update payment method").click()
    expect(page.get_by_text("Payment method updated.", exact=False)).to_be_visible()
    assert_design(page, "summary", payments=True)
    page.get_by_text("Cancel recurring payments", exact=True).click()
    assert_fits(page)
    assert_accessible(page)
    immediate = width == 1280
    if immediate:
        page.get_by_label("Immediately").check()
    page.get_by_label("Stop recurring payments").check()
    page.get_by_text("Confirm cancellation").click()
    expect(page.get_by_text("Ended" if immediate else "Ends", exact=True)).to_be_visible()
    expect(page.get_by_text("Cancellation confirmed.", exact=False)).to_be_visible()
    assert db_call(lambda: RecurringAgreement.objects.get(pk=item.pk).status) == ("ended" if immediate else "ending")
    assert db_call(lambda: item.invoices.filter(paid_at__isnull=False).count()) == 1
    billing_url = page.url
    page.context.clear_cookies()
    page.goto(link)
    expect(page.get_by_text("This link has already been used")).to_be_visible()
    assert page.goto(billing_url).status == 403
    expect(page.get_by_text("Contact the school to verify", exact=False)).to_be_visible()
    assert not api.mock_calls and not mailoutbox


def test_payer_recovery_during_pause(studio, live_server, browser_page, settings):
    actor, school, api = studio

    def setup_failed_bill():
        bill = recurring.record_invoice(school, failed(charge(activate(actor, school))))
        payer = Client()
        session = payer.session
        session[recurring_customer.GRANT] = dict(scope=recurring_customer._scope(bill.agreement),
                                                 expires=timezone.now().timestamp() + 600)
        session.save()
        return control(bill.agreement), session.session_key, bill

    path, key, bill = db_call(setup_failed_bill)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    page = browser_page
    page.context.add_cookies([{"name": "sessionid", "value": key, "url": live_server.url}])
    page.goto(live_server.url + path)
    assert_design(page, "summary", "button", payments=True)
    page.get_by_text("Pay $50.00").dblclick()
    expect(page.get_by_text("Payment received: $50.00")).to_be_visible()
    assert db_call(lambda: bill.order.attempts.count()) == 1
    assert not api.mock_calls


@pytest.mark.parametrize(("width", "height", "browser_page"), [
    (1280, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=["browser_page"])
def test_recurring_staff_journey(studio, live_server, browser_page, width, height, settings, mailoutbox):
    actor, school, api = studio
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, actor)
    page.goto(live_server.url + activity(school))
    page.get_by_role("link", name="Recurring billing").click()
    expect(page.get_by_text("No agreements found.")).to_be_visible()
    assert_design(page, "card heading", "field", payments=True)
    assert_fits(page)
    assert_accessible(page)
    page.get_by_role("link", name="Set up recurring payment").click()
    for label, value in [("Student name", "Theo"), ("Payer name", "Reese"), ("Payer email", "payer@example.test"),
                         ("Service name", "Cello lessons"), ("Monthly amount, USD", "95.25")]:
        page.get_by_label(label).fill(value)
    expect(page.locator('[data-review="amount"]')).to_have_text("$95.25")
    assert page.get_by_text("On authorization", exact=True).bounding_box()["height"] < 30
    assert_design(page, "field", "total", payments=True)
    assert_fits(page)
    assert_accessible(page)
    page.get_by_role("button", name="Save draft").click()
    expect(page.locator(".pt-badge")).to_have_text("Draft")
    assert db_call(lambda: RecurringAgreement.objects.get().amount_cents) == 9525
    page.get_by_role("button", name="Cancel draft").click()
    dialog = page.locator("dialog[open]")
    assert_design(page, "dialog", payments=True)
    dialog.get_by_role("button", name="Cancel draft").click()
    expect(page.locator(".pt-badge")).to_have_text("Ended")

    def settle():
        return recurring.record_invoice(school, charge(activate(actor, school)))

    db_call(settle)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    page.get_by_role("link", name="Recurring billing").click()
    expect(page.get_by_role("link", name="Set up recurring payment")).to_have_count(0)
    page.get_by_label("Status").select_option("active")
    page.get_by_role("button", name="Search", exact=True).click()
    page.get_by_role("link", name="View details").click()
    expect(page.get_by_role("button", name="Cancel recurring payments")).to_be_visible()
    assert_design(page, "detail value", "table", payments=True)
    assert_fits(page)
    assert_accessible(page)
    page.get_by_role("button", name="Cancel recurring payments").click()
    expect(dialog.get_by_text("Paid through", exact=False)).to_be_visible()
    expect(dialog.get_by_role("radio").first).to_be_checked()
    assert_design(page, "dialog", payments=True)
    assert_accessible(page, "dialog[open]")
    dialog.get_by_role("button", name="Keep payments").click()
    page.get_by_role("button", name="Cancel recurring payments").click()
    dialog.get_by_role("button", name="Cancel recurring payments").click()
    expect(page.get_by_text("Cancellation pending", exact=True)).to_be_visible()
    page.get_by_role("link", name="View details").click()
    expect(page.get_by_role("button", name="Refund", exact=True)).to_be_visible()
    assert_design(page, "detail value", payments=True)
    assert_fits(page)
    assert_accessible(page)
    page.get_by_role("button", name="Refund", exact=True).click()
    assert_design(page, "dialog", "field", payments=True)
    dialog.get_by_label("Amount, USD").fill("51.00")
    dialog.get_by_text("Refund $51.00").click()
    expect(dialog.get_by_text("Refund exceeds", exact=False)).to_be_visible()
    dialog.get_by_label("Amount, USD").fill("15.75")
    dialog.get_by_text("Refund $15.75").click()
    expect(page.get_by_text("Refund pending", exact=True)).to_be_visible()
    page.goto(live_server.url + activity(school))
    expect(page.get_by_text("Recurring, period starts", exact=False)).to_be_visible()
    assert_design(page, "table cell", payments=True)
    link = page.get_by_role("link", name="Monthly lessons Recurring", exact=False)
    assert link.bounding_box()["height"] >= 44
    link.click()
    expect(page.get_by_text("Refund pending", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Refund", exact=True)).to_have_count(0)
    assert db_call(lambda: Refund.objects.get().amount_cents) == 1575
    assert not api.mock_calls and not mailoutbox
