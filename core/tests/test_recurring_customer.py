from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import product
from threading import Barrier
from urllib.parse import urlsplit

import pytest
from django.db import connections
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, PaymentNotification, School, SchoolAdminMembership
from core.payments import recurring, recurring_customer, recurring_links
from core.payments.models import LedgerEntry, RecurringAgreement, RecurringAuthorization, RecurringInvoice
from core.templatetags.school_shell import payment_readiness
from scheduling.models import SchedulingProfile
from testing import monthly_checkout
from .test_payment_workspace import toggle
from .test_recurring_payments import activate, charge, data, failed, setup
from .test_recurring_workspace import url
from .test_standalone_payments import studio

pytestmark = pytest.mark.django_db
YES = dict(action="authorize", consent="yes")


def offer(studio):
    actor, school, _ = studio
    item = recurring.offer(actor, school, **data())
    recurring_links.issue(actor, school, item.public_id, "")
    item.refresh_from_db()
    return item, urlsplit(recurring_links.authorization_url(item)).path


def authorize(client, link):
    assert client.post(link, {"action": "continue"}, follow=True).context["state"] == "checkout"
    received = client.post(link, dict(YES, challenge=client.session[recurring_customer.CHECKOUT]["challenge"])).url
    assert b"Payment received" in client.get(received).content
    return received.removesuffix("received/")


def control(item):
    return reverse("monthly_manage", args=[item.school.slug, item.public_id])


def test_simulated_checkout_cannot_report_unconfirmed_payment(studio, monkeypatch):
    actor, school, _ = studio
    item = setup(actor, school)
    with monkeypatch.context() as patch:
        patch.setattr(recurring, "confirm_setup", lambda *args, **kwargs: None)
        assert monthly_checkout.authorize(item, item.terms) is None
    assert not item.invoices.exists()
    monkeypatch.setattr(recurring, "record_invoice", lambda *args, **kwargs: None)
    with pytest.raises(ValueError, match="settlement was not confirmed"):
        monthly_checkout.authorize(item, item.terms)
    assert not LedgerEntry.objects.exists()


def test_staff_and_payer_dates_match_near_utc_midnight(studio, client, monkeypatch):
    actor, school, _ = studio
    instant = datetime(2027, 1, 2, 1, 20, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: instant)
    item, link = offer(studio)
    with timezone.override("America/Los_Angeles"):
        page = authorize(client, link)
        assert b"Jan 2, 2027 UTC" in client.get(page + "received/").content
        bill = item.invoices.get()
        staff = Client()
        staff.force_login(actor)
        assert b"Jan 2, 2027 UTC" in staff.get(url(school, "detail", item.public_id)).content
        assert b"Jan 2, 2027, 1:20 AM UTC" in staff.get(url(school, "invoice", item.public_id, bill.public_id)).content
        result = client.post(page, dict(action="cancel", mode="period_end", confirm="yes", boundary="2027-02-02"),
                             follow=True)
        assert b"Cancellation confirmed." in result.content
        assert b"Ending Feb 2, 2027 UTC" in staff.get(url(school)).content


def test_reversed_cancellation_never_promises_no_renewal(studio, client):
    actor, school, _ = studio
    item, link = offer(studio)
    page = authorize(client, link)
    boundary = client.get(page).context["boundary"].isoformat()
    result = client.post(page, dict(action="cancel", mode="period_end", confirm="yes", boundary=boundary),
                         follow=True)
    assert b"Cancellation confirmed." in result.content
    item.refresh_from_db()
    auth = item.authorization
    binding = recurring.Subscription(item.public_id, item.merchant_reference, auth.customer.provider_customer,
                                     auth.provider_subscription, False)
    review = recurring.confirm_cancellation(school, binding, status="active", effective_at=None)
    assert review.reason == "cancellation_reversed"
    for acknowledged in (False, True):
        if acknowledged:
            recurring.acknowledge(actor, school, review.pk)
        content = client.get(page).content
        assert b"Renewal status needs verification" in content
        assert b"Cancellation confirmed" not in content and b"<dt>Ends</dt>" not in content
        assert b"Download receipt" in content and b"Update payment method" not in content


def test_payment_readiness_and_blocked_intake(studio, settings, client):
    actor, school, api = studio
    item, link = offer(studio)
    assert payment_readiness(actor, school) == {"once": "Available", "monthly": "Available"}
    with override_settings(RECURRING_SIMULATOR=None):
        assert payment_readiness(actor, school) == {"once": "Available", "monthly": "Setup incomplete"}
        assert client.get(link).status_code == 404
    settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = ""
    assert payment_readiness(actor, school) == {"once": "Setup incomplete", "monthly": "Setup incomplete"}
    assert client.get(link).context["state"] == "paused"
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    assert payment_readiness(actor, school) == {"once": "Collection paused", "monthly": "Collection paused"}
    settings.PAYMENT_REQUEST_FIXTURES = {}
    assert payment_readiness(actor, school) == ""
    assert client.get(link).status_code == 404
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    school.is_active = False
    school.save(update_fields=["is_active"])
    assert payment_readiness(actor, school) == ""
    assert client.post(link, YES).status_code == 404
    assert not item.invoices.exists() and not api.mock_calls


def test_offer_scope_expiry_revocation_and_access(studio, client, settings):
    actor, school, _ = studio
    item, link = offer(studio)
    staff = Client()
    staff.force_login(actor)
    path = url(school, "detail", item.public_id)
    assert staff.post(link, YES).status_code == 403
    assert Client(enforce_csrf_checks=True).post(link, YES).status_code == 403
    assert client.post(link, YES).status_code == 409
    client.post(link, {"action": "continue"})
    assert client.post(link, {"action": "back"}).status_code == 302
    assert client.post(link, YES).status_code == 409
    assert not RecurringAuthorization.objects.exists()
    other = School.objects.create(slug="other", is_demo=True)
    settings.PAYMENT_REQUEST_FIXTURES[other.pk] = True
    for bad in [link[:-1] + "x/", link.replace("/studio/", "/other/")]:
        assert client.get(bad).status_code == 404
    assert staff.post(path, {"action": "issue", "previous": ""}).status_code == 403
    assert staff.post(path, {"action": "issue", "previous": str(item.link_key)}).status_code == 302
    assert client.get(link).status_code == 404
    item.refresh_from_db()
    link = urlsplit(recurring_links.authorization_url(item)).path
    RecurringAgreement.objects.filter(pk=item.pk).update(link_issued_at=timezone.now() - timedelta(days=8))
    assert client.get(link).status_code == 410
    assert b"Link expired" in staff.get(path).content
    assert not staff.get(path).context["authorization_url"]
    SchoolAdminMembership.objects.filter(user=actor).update(is_active=False)
    assert staff.post(path, {"action": "issue", "previous": str(item.link_key)}).status_code in (403, 404)
    assert not RecurringAuthorization.objects.exists()


def test_current_terms_only_and_receipt_scope(studio, client, settings, monkeypatch):
    actor, school, _ = studio
    item, link = offer(studio)
    client.post(link, {"action": "continue"})
    previous = dict(YES, challenge=client.session[recurring_customer.CHECKOUT]["challenge"])
    assert client.post(link, {"action": "authorize"}).status_code == 409
    now = timezone.now() + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: now)
    assert client.post(link, previous).status_code == 409
    client.post(link, {"action": "continue"})
    assert client.post(link, previous).status_code == 409
    page = authorize(client, link)
    item.refresh_from_db()
    assert item.first_charge == now.date() and item.authorization.terms == item.terms
    assert now.date().isoformat() in item.terms
    assert "Cancel in Manage billing" in item.authorization.terms
    assert client.get(link).url == client.post(link, YES).url == page + "received/"
    assert b"already been used" in Client().get(link).content
    bill = item.invoices.get()
    receipt = reverse("monthly_receipt", args=[school.slug, item.public_id, bill.public_id])
    assert b"Paid USD 50.00" in client.get(receipt).content
    assert b"not proof of payment" in client.get(receipt).content
    assert "no-store" in client.get(receipt)["Cache-Control"]
    assert Client().get(receipt).status_code == 403
    assert Client().get(page).status_code == 403
    assert Client().post(page, dict(action="method")).status_code == 403
    item2, link2 = offer(studio)
    page2 = authorize(Client(), link2)
    assert client.get(page2).status_code == 403
    assert client.get(receipt.replace(str(bill.public_id), str(item2.invoices.get().public_id))).status_code == 404
    settings.PAYMENT_REQUEST_FIXTURES = {}
    assert client.get(receipt).status_code == client.get(page).status_code == 404
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(minutes=31))
    assert client.get(page).status_code == client.get(receipt).status_code == 403


def test_switches_and_servicing(studio, client, settings, mailoutbox):
    actor, school, api = studio
    profile = SchedulingProfile.objects.create(school=school)
    staff = Client()
    staff.force_login(actor)
    for count, switches in enumerate(product((True, False), repeat=4), 1):
        toggle(school, profile, *switches[:3])
        school.feature_flags["email_notifications_enabled"] = switches[3]
        school.save(update_fields=["feature_flags"])
        school.refresh_from_db()
        assert school.features.email_notifications_enabled is switches[3]
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        item, link = offer(studio)
        assert client.get(link).context["state"] == "review"
        assert client.post(link, dict(action="continue")).status_code == 302
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        assert client.post(link, YES).context["state"] == "paused"
        path = url(school, "detail", item.public_id)
        assert staff.post(path, dict(action="issue", previous=str(item.link_key))).status_code == 403
        assert not item.invoices.exists()
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        page = authorize(client, link)
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        assert client.post(page, dict(action="method")).status_code == 302
        assert b"method updated" in client.get(page).content
        when = client.get(page).context["boundary"].isoformat()
        cancel = dict(action="cancel", boundary=when, mode="immediate" if switches[3] else "period_end")
        assert client.post(page, cancel).status_code == 403
        assert b"billing period changed" in client.post(page, dict(cancel, confirm="yes", boundary="old")).content
        item.refresh_from_db()
        assert item.status == "active"
        assert client.post(page, dict(cancel, confirm="yes")).status_code == 302
        assert client.post(page, dict(cancel, confirm="yes")).status_code == 302
        item.refresh_from_db()
        assert item.status == ("ended" if switches[3] else "ending")
        response = client.get(page)
        assert response.status_code == 200
        end = item.ended_at or item.cancel_at
        assert end.strftime("%b %-d, %Y UTC") in response.content.decode()
        assert LedgerEntry.objects.count() == RecurringAuthorization.objects.count() == count
    assert AdminAuditLog.objects.filter(actor_type="customer", extra__name="recurring_method_updated").count() == 16
    assert not api.mock_calls and not mailoutbox and not PaymentNotification.objects.exists()


def test_recovery_uses_existing_unpaid_bill_once(studio, client, settings):
    actor, school, _ = studio
    binding = activate(actor, school)
    bill = recurring.record_invoice(school, failed(charge(binding)))
    item = bill.agreement
    page = control(item)
    session = client.session
    session[recurring_customer.GRANT] = dict(scope=recurring_customer._scope(item),
                                             expires=timezone.now().timestamp() + 60)
    session.save()
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    assert b"Payment failed" in client.get(page).content
    assert client.post(page, dict(action="method")).status_code == 302
    assert not LedgerEntry.objects.exists()
    assert client.post(page, dict(action="recover", invoice="other")).status_code == 403
    payload = dict(action="recover", invoice=str(bill.public_id))
    assert client.post(page, payload).status_code == 302
    assert client.post(page, payload).status_code == 302
    assert LedgerEntry.objects.count() == RecurringInvoice.objects.count() == 1
    assert b"Payment received" in client.get(page).content


def test_simulated_method_change_is_scoped_and_never_charges(studio, client):
    first, link = offer(studio)
    page = authorize(client, link)
    second, other_link = offer(studio)
    authorize(Client(), other_link)
    first.refresh_from_db()
    second.refresh_from_db()
    before = monthly_checkout.method(first)
    assert client.post(page, {"action": "method"}).status_code == 302
    assert monthly_checkout.method(first) != before
    assert monthly_checkout.method(second) == "original"
    assert LedgerEntry.objects.count() == RecurringInvoice.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_two_payers_only_confirm_once(studio):
    item, link = offer(studio)
    barrier = Barrier(2)

    def submit(_):
        try:
            browser = Client()
            browser.post(link, {"action": "continue"})
            barrier.wait(timeout=10)
            consent = dict(YES, challenge=browser.session[recurring_customer.CHECKOUT]["challenge"])
            status = browser.post(link, consent).status_code
            return status, browser.get(control(item)).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(submit, range(2))) == [(200, 403), (302, 200)]
    assert RecurringAuthorization.objects.count() == RecurringInvoice.objects.count() == LedgerEntry.objects.count() == 1
