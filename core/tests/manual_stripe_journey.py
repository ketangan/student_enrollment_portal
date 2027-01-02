"""Manual opt-in pytest journeys. Open the printed loopback entry, never log signed links."""
from importlib import import_module
import hashlib
import hmac
import json
import os
from time import monotonic, sleep, time
from uuid import uuid4

import pytest
from django.shortcuts import redirect
from django.urls import clear_url_caches, path, reverse
from stripe import APIConnectionError, StripeClient

from core.payments import checkout, customer, recurring, recurring_links, recurring_stripe, refunds, requests, service
from core.payments.models import LedgerEntry, PaymentAccount, RecurringAuthorization, RecurringReview
from core.tests.test_recurring_payments import data
from core.tests.test_standalone_payments import issue, studio
from testing.stripe_transport import Sandbox

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(not os.environ.get("PONTORA_SANDBOX_ACCOUNT") or bool(os.environ.get("CI")),
                       reason="Requires dedicated test account and manual checkout"),
]


@pytest.fixture
def connected(studio, settings, monkeypatch, live_server, mailoutbox):
    actor, school, _ = studio
    sandbox = Sandbox(os.environ["PONTORA_SANDBOX_ACCOUNT"])
    methods = sandbox.read("payment_method_configurations")
    config, = [row for row in methods["data"] if row["is_default"] and row["active"] and row["card"]["available"]]
    settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = config["id"]
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = sandbox.account
    PaymentAccount.objects.filter(school=school).update(reference=sandbox.account)
    monkeypatch.setattr("stripe.StripeClient", StripeClient)
    settings.PAYMENTS_SANDBOX_TRANSPORT = sandbox
    settings.APP_BASE_URL = settings.DEMO_BASE_URL = live_server.url
    settings.DEBUG = False
    try:
        yield actor, school, sandbox
    finally:
        for value in sorted(sandbox.subscriptions | sandbox.payments):
            print("Synthetic reference digest", hashlib.sha256(value.encode()).hexdigest()[:16], flush=True)
        for ref in sandbox.sessions:
            session = sandbox.read("checkout/sessions/" + ref)
            if session["status"] == "open":
                sandbox.request("post", "checkout/sessions/" + ref + "/expire", [])
            elif session.get("subscription"):
                sub = sandbox.read("subscriptions/" + session["subscription"])
                if sub["status"] != "canceled" and not sub["cancel_at_period_end"]:
                    sandbox.request("delete", "subscriptions/" + sub["id"],
                                    [("invoice_now", "false"), ("prorate", "false")])
                    print("Cleanup: stopped remaining synthetic subscription.", flush=True)
        assert not mailoutbox


def wait_until(check, seconds=420):
    end = monotonic() + seconds
    while monotonic() < end:
        if result := check():
            return result
        sleep(2)
    raise AssertionError("Timed out waiting for manual sandbox step")


def entry(live_server, settings, monkeypatch, link):
    # Expose the synthetic offer only on the temporary loopback test server.
    routes = import_module(settings.ROOT_URLCONF)
    root = "sandbox-" + uuid4().hex + "/"
    monkeypatch.setattr(routes, "urlpatterns", [path(root, lambda request: redirect(link)), *routes.urlpatterns])
    clear_url_caches()
    print("Open", live_server.url + "/" + root, flush=True)


def test_once(connected, live_server, settings, monkeypatch):
    actor, school, sandbox = connected
    bill = issue(actor, school)
    entry(live_server, settings, monkeypatch, customer.payment_url(bill))
    attempt = wait_until(lambda: bill.order.attempts.filter(state="open").first())
    print("One-time Checkout opened", flush=True)
    session = wait_until(lambda: paid_session(sandbox, attempt.provider_session))
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    assert requests.recover_attempt(attempt)
    checkout.apply_snapshot(attempt, session)
    assert service.totals(bill.order)["net_cents"] == 5000
    assert LedgerEntry.objects.count() == 1
    print("Verified payment during pause and duplicate reconciliation", flush=True)
    refund = requests.approve_refund(actor, school, bill.order.public_id, attempt_id=attempt.public_id,
                                     key=uuid4(), amount_cents=1250, expected_net_cents=5000)
    assert refunds.process(refund)
    assert not refunds.process(refund)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    assert service.totals(bill.order)["net_cents"] == 3750 and LedgerEntry.objects.count() == 2
    print("One-time partial refund confirmed. Recheck receipt.", flush=True)
    sleep(25)


def paid_session(sandbox, ref):
    row = sandbox.read("checkout/sessions/" + ref)
    return row if row["payment_status"] == "paid" else None


def replay_invoice(settings, sandbox, invoice):
    """Exercise the app with Stripe's actual event shape, not a hosted delivery."""
    page = sandbox.read("events", type="invoice.paid", limit="10")
    event, = [obj for obj in page["data"] if obj["data"]["object"]["id"] == invoice.provider_invoice]
    assert event["livemode"] is False and invoice.provider_invoice in sandbox.invoices
    settings.RECURRING_STRIPE_TEST_WEBHOOK_SECRET = secret = "whsec_" + uuid4().hex
    payload, stamp = json.dumps(event), int(time())
    digest = hmac.new(secret.encode(), f"{stamp}.{payload}".encode(), hashlib.sha256).hexdigest()
    for _ in range(2):
        recurring_stripe.receive(payload, f"t={stamp},v1={digest}", respond=sandbox)
    print("Replayed the sandbox invoice event twice with a local signature.", flush=True)


@pytest.mark.parametrize("interrupt", [False, True], ids=["normal", "interrupted"])
def test_monthly(connected, live_server, settings, monkeypatch, client, interrupt):
    actor, school, sandbox = connected
    if interrupt:
        def lose_first_response(method, url, headers, post_data):
            first = method == "post" and not sandbox.sessions
            result = sandbox(method, url, headers, post_data)
            if first and sandbox.sessions:
                print("Checkout created. Dropped response; reopen the same offer.", flush=True)
                raise APIConnectionError("Simulated lost response")
            return result

        settings.PAYMENTS_SANDBOX_TRANSPORT = lose_first_response
    item = recurring.offer(actor, school, **data())
    args = actor, school, item.public_id
    recurring_links.issue(*args, previous="")
    item.refresh_from_db()
    entry(live_server, settings, monkeypatch, recurring_links.authorization_url(item))
    wait_until(lambda: RecurringAuthorization.objects.filter(agreement=item).exists())
    wait_until(lambda: item.invoices.filter(paid_at__isnull=False).exists(), seconds=60)
    item.refresh_from_db()
    assert sandbox.sessions == {item.checkout_session} and len(sandbox.subscriptions) == 1
    if interrupt:
        received = reverse("monthly_received", args=[school.slug, item.public_id])
        assert client.get(received, {"session": item.checkout_session}).context["state"] == "reviewing"
        assert client.get(received).status_code == 403
        print("Separate session reconciled without billing access.", flush=True)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    recurring_stripe.recover(school, item.public_id, respond=sandbox)
    assert not RecurringReview.objects.exists()
    invoice = item.invoices.get()
    replay_invoice(settings, sandbox, invoice)
    assert LedgerEntry.objects.count() == 1 and service.totals(invoice.order)["net_cents"] == 5000
    print("Monthly receipt and duplicate reconciliation confirmed. Cancel from Manage billing.", flush=True)

    def stopped():
        item.refresh_from_db()
        return item.status in ("ended", "ending")

    wait_until(stopped)
    recurring_stripe.recover(school, item.public_id, respond=sandbox)
    assert not RecurringReview.objects.exists()
    print("Verified cancellation:", item.status, flush=True)
    refund = recurring.approve_refund(*args, invoice_id=invoice.public_id, key=uuid4(),
                                      amount_cents=1250, expected_net_cents=5000)
    assert recurring_stripe.process_refund(refund.public_id, respond=sandbox)
    assert not recurring_stripe.process_refund(refund.public_id, respond=sandbox)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    assert service.totals(invoice.order)["net_cents"] == 3750 and LedgerEntry.objects.count() == 2
    print("Monthly partial refund confirmed. Recheck receipt.", flush=True)
    sleep(25)
