"""Exercise demo deployment boundaries using the real SDK and memory-only Stripe responses."""
from datetime import timedelta
from io import StringIO
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
import stripe
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command, CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from stripe import StripeClient

from core.models import AdminAuditLog, School, PaymentNotification
from core.payments import accounts, customer, recurring, recurring_links, requests, service
from core.payments.models import LedgerEntry, PaymentAccount, PaymentAttempt, RecurringEvent
from core.services import billing_stripe
from scheduling.models import SchedulingProfile
from scheduling.reservations import booking_account
from scheduling.tests.test_checkout import post_event
from .payment_simulator import session_response, decline
from .test_payment_workspace import toggle
from .test_recurring_operations import post, worker
from .test_recurring_payments import data
from .test_recurring_stripe import Provider, NOW, FEB
from .test_standalone_payments import studio, issue, event, result

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def hosted(studio, settings):
    actor, school, api = studio
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    settings.APP_BASE_URL = settings.DEMO_BASE_URL = "https://demo.example.test"
    settings.CUSTOMER_PAYMENTS_TEST_SECRET_KEY = "sk_test_dedicated"
    settings.CUSTOMER_PAYMENTS_TEST_ACCOUNT_ID = "acct_dedicated"
    settings.CUSTOMER_PAYMENTS_TEST_WEBHOOK_SECRET = "whsec_dedicated"
    settings.RECURRING_SIMULATOR = ""
    api.accounts.retrieve_current.return_value = dict(id="acct_dedicated", object="account")
    api.checkout.sessions.create.side_effect = session_response
    account = PaymentAccount.objects.create(school=school, provider="stripe", scope="customer_demo",
                                             reference="acct_dedicated", enabled=True)
    return actor, school, api, account


def test_provision_pause_and_recheck(hosted, settings, client):
    actor, school, api, account = hosted
    account.delete()

    def configure(*args, target=school):
        return call_command("demo_customer_payments", target.slug, *args, stdout=StringIO())

    assert "no changes" in configure()
    assert accounts.request_sandbox(school) is None
    other = School.objects.create(slug="other-demo", is_demo=True)
    with pytest.raises(CommandError, match="billing access"):
        configure("--enable", target=other)
    assert accounts.request_sandbox(other) is None
    configure("--enable")
    configure("--enable")
    assert requests.can_collect(actor, school)
    with pytest.raises(CommandError, match="already in use"):
        configure("--enable", target=other)
    settings.CUSTOMER_PAYMENTS_TEST_WEBHOOK_SECRET = ""
    assert post(secret=b"whsec_dedicated") == 404
    assert not requests.can_collect(actor, school)
    worker()
    settings.CUSTOMER_PAYMENTS_TEST_SECRET_KEY = ""
    configure("--pause")
    assert accounts.request_sandbox(school) is False
    with pytest.raises(CommandError):
        configure("--enable")
    assert AdminAuditLog.objects.filter(extra__name="demo_customer_collection").count() == 2
    settings.PORTAL_DEPLOYMENT_ENV = "production"
    with pytest.raises(CommandError):
        configure("--pause")


def open_link(client, link):
    parts = urlsplit(link)
    assert parts.scheme == "https" and parts.fragment and not parts.query
    assert client.get(parts.path).status_code == 200
    response = client.post(parts.path, {"link": parts.fragment})
    assert response.status_code == 302
    assert parts.fragment not in response.url
    assert Client().get(response.url).status_code == 404
    assert client.get(response.url).status_code == 200
    return response.url


def test_two_merchants_and_no_booking_cross_credit(hosted, settings, client, mailoutbox):
    actor, school, api, account = hosted
    profile = SchedulingProfile.objects.create(school=school, enabled=True, payment_provider="stripe")
    original = booking_account(profile, True)
    assert original.scope == "platform_demo" and original != account
    other = School.objects.create(slug="not-enabled", is_demo=True)
    settings.PAYMENT_REQUEST_FIXTURES = {other.pk: True}
    assert accounts.request_sandbox(other) is None
    bill = issue(actor, school)
    assert bill.order.account_id == account.pk
    with pytest.raises(ValidationError):
        service.create_order(school=school, purpose="booking", source_key="bad", total_cents=5000,
                             deposit_cents=0, description="Bad", account=account)
    url = open_link(client, customer.payment_url(bill))
    assert client.post(url).url.startswith("https://checkout.stripe.com/")
    attempt = PaymentAttempt.objects.get()
    assert attempt.success_url == settings.DEMO_BASE_URL + url
    assert stripe.StripeClient.call_args.args[0] == "sk_test_dedicated"
    paid = dict(event(attempt), object="event", created=int(timezone.now().timestamp()))
    failed = dict(decline(attempt), object="event", id="evt_declined")
    assert post_event(client, settings, paid).status_code == 400
    assert post_event(client, settings, failed).status_code == 400
    assert post(secret=b"whsec_synthetic", **paid) == 400
    assert not LedgerEntry.objects.exists()
    assert post(secret=b"whsec_dedicated", **failed) == 204
    assert requests.history(actor, school, bill.order.public_id)["status"] == "failed"
    account.enabled = False
    account.save(update_fields=["enabled"])
    for _ in range(2):
        assert post(secret=b"whsec_dedicated", **paid) == 204
    assert LedgerEntry.objects.count() == 1
    refund = requests.approve_refund(actor, school, bill.order.public_id, attempt_id=attempt.public_id,
        key=uuid4(), amount_cents=5000)
    api.refunds.create.return_value = result(refund)
    worker()
    worker()
    api.refunds.create.assert_called_once()
    assert service.totals(bill.order)["net_cents"] == 0
    assert booking_account(profile, True) == original
    assert not PaymentNotification.objects.exists() and not mailoutbox


@pytest.mark.parametrize("environment", ["production", "shared"])
def test_production_and_unconfigured_host_refuse_demo_credentials(hosted, settings, environment, monkeypatch):
    actor, school, api, _ = hosted
    settings.PORTAL_DEPLOYMENT_ENV = environment
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings")
    assert not requests.can_manage(actor, school)
    assert not billing_stripe.customer_test_key()
    assert post(secret=b"whsec_dedicated") == 404
    with pytest.raises(CommandError):
        worker()
    assert not api.mock_calls


@pytest.mark.parametrize("setting,wrong", [
    ("CUSTOMER_PAYMENTS_TEST_ACCOUNT_ID", "acct_synthetic"),
    ("CUSTOMER_PAYMENTS_TEST_SECRET_KEY", "sk_live_not_allowed"),
    ("CUSTOMER_PAYMENTS_TEST_SECRET_KEY", "sk_test_synthetic"),
    ("CUSTOMER_PAYMENTS_TEST_WEBHOOK_SECRET", "whsec_synthetic"),
    ("CUSTOMER_PAYMENTS_TEST_WEBHOOK_SECRET", ""),
    ("DEMO_BASE_URL", "http://demo.example.test"),
])
def test_missing_or_reused_configuration_cannot_collect(hosted, settings, setting, wrong):
    actor, school, api, _ = hosted
    setattr(settings, setting, wrong)
    assert not requests.can_collect(actor, school)
    with pytest.raises((PermissionDenied, ValidationError)):
        issue(actor, school)
    assert not api.mock_calls


def test_wrong_provider_account_no_submission(hosted, client):
    actor, school, api, _ = hosted
    api.accounts.retrieve_current.return_value = dict(id="acct_another", object="account")
    path = open_link(client, customer.payment_url(issue(actor, school)))
    assert "unavailable" in client.post(path).url
    api.checkout.sessions.create.assert_not_called()
    with pytest.raises(CommandError):
        worker()


def test_monthly_demo_roundtrip_while_paused(hosted, settings, monkeypatch, client, mailoutbox):
    actor, school, _, account = hosted
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    item = recurring.offer(actor, school, **data())
    provider = Provider(item)
    provider.objects["account"]["id"] = account.reference
    monkeypatch.setattr(timezone, "now", lambda: provider.clock)

    def dedicated(key, **options):
        assert key == settings.CUSTOMER_PAYMENTS_TEST_SECRET_KEY
        class FakeHTTP(stripe.HTTPClient):
            name = "memory"
            def request(self, method, url, headers, post_data=None):
                return provider(method, url, headers, post_data)
        return StripeClient(key, **{**options, "http_client": FakeHTTP()})

    monkeypatch.setattr(stripe, "StripeClient", dedicated)
    recurring_links.issue(actor, school, item.public_id, previous="")
    item.refresh_from_db()
    path = open_link(client, recurring_links.authorization_url(item))
    assert client.post(path, {"action": "continue"}).url.startswith("https://checkout.stripe.com/")
    target = provider.posts[0][2]["success_url"]
    assert target.startswith(settings.DEMO_BASE_URL) and target.endswith("?returned=1")
    provider.complete()
    provider.invoice()
    account.enabled = False
    account.save(update_fields=["enabled"])
    assert post(secret=b"whsec_dedicated") == 204
    assert not LedgerEntry.objects.exists()
    worker()
    assert RecurringEvent.objects.get().processed_at
    received = reverse("monthly_received", args=[school.slug, item.public_id])
    callback = received + "?returned=1"
    other = Client()
    before = len(provider.calls)
    for path in (callback, callback.replace(str(item.public_id), str(uuid4()))):
        missing = other.get(path)
        assert missing.status_code == 200 and b"don't pay again" in missing.content
        assert b"Monthly lessons" not in missing.content and b"<form" not in missing.content
        assert "no-store" in missing["Cache-Control"]
    assert other.get(received).status_code == 403
    assert len(provider.calls) == before
    assert client.get(callback).url == received
    before = len(provider.calls)
    assert client.get(callback).url == received
    assert len(provider.calls) == before
    assert client.get(received).status_code == 200
    invoice = item.invoices.get()
    receipt = reverse("monthly_receipt", args=[school.slug, item.public_id, invoice.public_id])
    assert client.get(receipt).status_code == 200 and Client().get(receipt).status_code == 403
    assert not requests.can_collect(actor, school)
    manage = reverse("monthly_manage", args=[school.slug, item.public_id])
    assert client.post(manage, {"action": "cancel", "confirm": "yes", "mode": "period_end",
                                "boundary": FEB.date().isoformat()}).status_code == 302
    item.refresh_from_db()
    assert item.cancel_at == FEB
    profile = SchedulingProfile.objects.create(school=school)
    for i in range(16):
        toggle(school, profile, bool(i & 1), bool(i & 2), bool(i & 4))
        school.feature_flags["email_notifications_enabled"] = bool(i & 8)
        school.save(update_fields=["feature_flags"])
        for value in (True, False):
            account.enabled = value
            account.save(update_fields=["enabled"])
            assert requests.can_collect(actor, school) == value
            provider.clock += timedelta(hours=1)
            assert "agreements: checked=1 verified=1" in worker()
    assert len(provider.posts) == 2 and LedgerEntry.objects.count() == 1
    assert not mailoutbox and not PaymentNotification.objects.exists()
