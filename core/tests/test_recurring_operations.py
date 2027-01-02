"""Local end-to-end delivery and unattended servicing without provider credentials."""
import hashlib
import hmac
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from itertools import product
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command, CommandError
from django.db import connections, DatabaseError
from django.test import Client, RequestFactory
from django.urls import reverse

from core.models import PaymentNotification, SchoolAdminMembership
from core.payments import recurring, recurring_stripe as adapter, requests, service
from core.payments.models import (
    LedgerEntry, PaymentAccount, RecurringAgreement, RecurringAuthorization, RecurringEvent, Refund,
)
from core.services import ops_errors
from scheduling.models import SchedulingProfile
from .test_payment_workspace import toggle
from .test_recurring_stripe import FEB, MAR, NOW, SESSION, flow
from .test_standalone_payments import event, issue, recovery_studio, studio

pytestmark = pytest.mark.django_db(transaction=True)


def post(*, secret=b"whsec_monthly", **overrides):
    data = dict(object="event", id="evt_first", type="invoice.paid", livemode=False,
                created=int(NOW.timestamp()), data={"object": {"id": "in_initial", "private": "omit-this"}})
    payload = json.dumps({**data, **overrides})
    stamp = int(time.time())
    signature = hmac.new(secret, f"{stamp}.{payload}".encode(), hashlib.sha256).hexdigest()
    return Client(enforce_csrf_checks=True).post(
        reverse("recurring_stripe_webhook"), data=payload, content_type="application/json",
        HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}").status_code


def worker(*args):
    output = StringIO()
    call_command("reconcile_customer_payments", *args, stdout=output)
    return output.getvalue()


@pytest.fixture
def ready(flow, settings):
    provider, args = flow
    settings.PAYMENTS_SANDBOX_TRANSPORT = provider
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.invoice()
    return flow


def test_fail_closed_before_storage(flow, settings, monkeypatch):
    provider, _ = flow
    assert post() == 404
    with pytest.raises(CommandError):
        worker()
    settings.PAYMENTS_SANDBOX_TRANSPORT = provider
    for invalid in (dict(livemode=True), dict(account="acct_other"), dict(secret=b"whsec_synthetic"),
                    dict(created=int(MAR.timestamp())), dict(data={}), dict(type=None),
                    dict(data={"object": {"id": "not-an-invoice"}})):
        assert post(**invalid) == 400
    assert post(type="customer.created") == 204
    assert post(type="checkout.session.completed", data={"object": {"id": SESSION, "mode": "payment"}}) == 204
    settings.APP_FEE_WEBHOOK_SECRETS = {"other": "whsec_monthly"}
    assert post() == 400
    settings.APP_FEE_WEBHOOK_SECRETS = {}
    assert not RecurringEvent.objects.exists() and not provider.calls

    def unavailable(**kwargs):
        raise DatabaseError

    monkeypatch.setattr(RecurringEvent.objects, "get_or_create", unavailable)
    assert post() == 503
    settings.PORTAL_DEPLOYMENT_ENV = "production"
    assert post() == 404
    with pytest.raises(CommandError):
        worker("--status")


def test_signed_delivery_is_durable_and_deduplicated_under_contention(ready, settings):
    provider, args = ready
    before = len(provider.calls)
    barrier = Barrier(2)

    def deliver(_):
        try:
            barrier.wait(timeout=5)
            return post()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(deliver, range(2))) == [204, 204]
    row = RecurringEvent.objects.get()
    assert not row.processed_at and "omit-this" not in str(vars(row))
    assert post(type="invoice.payment_failed") == 400
    assert not LedgerEntry.objects.exists() and len(provider.calls) == before
    assert "events: total=1" in worker("--status")
    assert len(provider.calls) == before
    settings.PAYMENT_REQUEST_FIXTURES = {}
    SchoolAdminMembership.objects.filter(school=args[1]).update(is_active=False)
    PaymentAccount.objects.update(enabled=False)
    assert "events: checked=1 verified=1" in worker()
    assert post() == 204
    assert post(id="evt_late", type="checkout.session.completed", data={"object": {"id": SESSION}}) == 204
    assert "events: checked=1 verified=1" in worker()
    assert not RecurringEvent.objects.filter(processed_at=None).exists()
    assert RecurringAuthorization.objects.count() == LedgerEntry.objects.count() == 1
    assert len(provider.posts) == 1
    with pytest.raises(PermissionDenied):
        recurring.history(*args)


def test_merchant_and_school_mismatch_back_off_then_reconcile(ready, settings):
    provider, args = ready
    assert post() == 204
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = "acct_other"
    before = len(provider.calls)
    with pytest.raises(CommandError):
        worker()
    assert provider.calls[before:] == [("get", "account")]
    assert RecurringEvent.objects.get().checked_at is None
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = "acct_synthetic"
    metadata = provider.objects["subscriptions/sub_test"]["metadata"]
    metadata["school"] = "99999999"
    provider.clock += timedelta(minutes=20)
    assert "events: total=1 oldest_minutes=20 overdue=1" in worker("--status")
    worker()
    assert not LedgerEntry.objects.exists() and not RecurringAuthorization.objects.exists()
    assert "events: checked=0" in worker()
    metadata["school"] = str(args[1].pk)
    provider.clock += timedelta(minutes=10)
    assert "events: total=0" in worker()
    assert LedgerEntry.objects.count() == 1


def test_missed_renewal_without_webhook_across_all_toggles(ready, settings, mailoutbox):
    provider, (actor, school, _) = ready
    profile = SchedulingProfile.objects.create(school=school)
    worker()
    assert LedgerEntry.objects.count() == 1
    provider.clock = FEB + timedelta(days=1)
    assert "missing_latest_invoice=1" in worker("--status")
    provider.invoice("renewal", FEB, MAR, False)
    settings.PAYMENT_REQUEST_FIXTURES = {}
    worker()
    assert provider.agreement.invoices.get(period_start=FEB.date()).status == "open"
    provider.invoice("renewal", FEB, MAR)
    for leads, scheduling, inventory, email in product([False, True], repeat=4):
        toggle(school, profile, leads, scheduling, inventory)
        school.feature_flags["email_notifications_enabled"] = email
        school.save(update_fields=["feature_flags"])
        assert school.features.email_notifications_enabled is email
        for enabled in (False, True):
            settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
            provider.clock += timedelta(hours=2)
            assert "agreements: checked=1 verified=1" in worker()
            assert LedgerEntry.objects.count() == 2
    assert "missing_latest_invoice=0" in worker("--status")
    assert len(provider.posts) == 1 and not PaymentNotification.objects.exists() and not mailoutbox


def test_stop_preempts_in_flight_hourly_read(ready, monkeypatch):
    provider, args = ready
    worker()
    provider.clock += timedelta(hours=2)
    recover = adapter.recover

    def interrupt(*params, **kwargs):
        result = recover(*params, **kwargs)
        recurring.request_cancel(*args)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(adapter, "recover", interrupt)
        worker()
    assert RecurringAgreement.objects.get().next_check_at is None
    assert "stops: checked=1 verified=1" in worker()
    assert RecurringAgreement.objects.get().cancel_at == FEB


def test_stale_setup_and_missing_intermediate_invoice(ready):
    provider, _ = ready
    provider.clock += timedelta(hours=3)
    assert "stale_setups=1" in worker("--status")
    worker()
    provider.clock = MAR
    provider.invoice("third", MAR, MAR + timedelta(days=30))
    assert "earlier_gaps=1" in worker()
    provider.invoice("second", FEB, MAR)
    assert post(id="evt_second", data={"object": {"id": "in_second"}}) == 204
    assert "earlier_gaps=0" in worker()
    assert LedgerEntry.objects.count() == 3


def test_stop_never_exhausts_retries_and_refund_does_not_resubmit(ready, settings):
    provider, args = ready
    worker()
    invoice = provider.agreement.invoices.get()
    refund = recurring.approve_refund(*args, invoice_id=invoice.public_id, key=uuid4(),
                                      amount_cents=5000, expected_net_cents=5000)
    provider.timeout = True
    worker()
    assert Refund.objects.get(pk=refund.pk).state == "unknown"
    recurring.request_cancel(*args)
    settings.PAYMENT_REQUEST_FIXTURES = {}
    subscription = provider.objects.pop("subscriptions/sub_test")
    returned = provider.objects.pop("refunds")
    for _ in range(7):
        provider.clock += timedelta(minutes=16)
        assert "stops: checked=1 verified=0" in worker()
    assert RecurringAgreement.objects.get().recovery_failures == 6
    assert "stops: checked=0" in worker()
    provider.objects["subscriptions/sub_test"] = subscription
    provider.objects["refunds"] = returned
    provider.clock += timedelta(minutes=16)
    assert "stops: checked=1 verified=1" in worker()
    assert RecurringAgreement.objects.get().cancel_at == FEB
    assert [path for path, *_ in provider.posts] == ["checkout/sessions", "refunds", "subscriptions/sub_test"]
    assert service.totals(invoice.order)["net_cents"] == 5000
    assert "repeated_failures=1" in worker("--status")
    provider.clock += timedelta(hours=1)
    worker()
    assert service.totals(invoice.order)["net_cents"] == 0
    assert len(provider.posts) == 3


def test_slow_refund_cannot_submit_after_lease_replaced(ready):
    provider, args = ready
    worker()
    invoice = provider.agreement.invoices.get()
    refund = recurring.approve_refund(*args, invoice_id=invoice.public_id, key=uuid4(),
                                      amount_cents=1250, expected_net_cents=5000)

    def delayed_account(*params):
        provider.clock += timedelta(minutes=6)
        assert adapter.process_refund(refund.public_id, respond=provider)
        return provider(*params)

    assert not adapter.process_refund(refund.public_id, respond=delayed_account)
    assert Refund.objects.get().state == "succeeded"
    assert service.totals(invoice.order)["net_cents"] == 3750
    assert [path for path, *_ in provider.posts] == ["checkout/sessions", "refunds"]


def test_three_hour_outage_consumes_no_retries_then_recovers(ready, settings):
    provider, args = ready
    worker()
    invoice = provider.agreement.invoices.get()
    recurring.approve_refund(*args, invoice_id=invoice.public_id, key=uuid4(),
                             amount_cents=1250, expected_net_cents=5000)
    provider.timeout = True
    worker()
    assert Refund.objects.get().state == "unknown"
    settings.PAYMENT_REQUEST_FIXTURES = {}
    provider.clock = FEB
    provider.invoice("renewal", FEB, MAR)
    assert post(data={"object": {"id": "in_renewal"}}, created=int(FEB.timestamp())) == 204
    merchant = provider.objects.pop("account")
    for _ in range(12):
        out = StringIO()
        with pytest.raises(CommandError, match="No payments checked"):
            call_command("reconcile_customer_payments", stdout=out)
        assert "events: total=1" in out.getvalue()
        provider.clock += timedelta(minutes=15)
    assert RecurringEvent.objects.get().checked_at is None
    assert not RecurringAgreement.objects.get().recovery_failures
    assert Refund.objects.get().recovery_failures == 1
    provider.objects["account"] = merchant
    worker()
    assert Refund.objects.get().state == "succeeded"
    assert service.totals(invoice.order)["net_cents"] == 3750
    assert provider.agreement.invoices.get(period_start=FEB.date()).status == "paid"
    assert RecurringEvent.objects.get().processed_at
    assert [path for path, *_ in provider.posts] == ["checkout/sessions", "refunds"]


def test_failed_events_cannot_starve_new_work_or_silently_stop(ready):
    provider, _ = ready
    for i in range(3):
        assert post(id=f"evt_{i}", data={"object": {"id": f"in_bad{i}"}}) == 204
    for _ in range(7):
        worker()
        provider.clock += timedelta(hours=1)
    assert RecurringEvent.objects.filter(recovery_failures=6).count() == 3
    assert post() == 204
    assert "events: checked=1 verified=1" in worker("--limit", "1")
    assert RecurringEvent.objects.get(event_id="evt_first").processed_at
    assert "events: checked=1 verified=0" in worker("--limit", "1")
    assert LedgerEntry.objects.count() == 1


def test_one_time_in_flight_after_access_removed(recovery_studio, settings):
    actor, school, api = recovery_studio
    order = issue(actor, school).order
    attempt = requests.prepare(actor, school, order.public_id)
    attempt.submitted_at = NOW
    attempt.save(update_fields=["submitted_at"])
    api.checkout.sessions.list.return_value = {"data": [event(attempt)["data"]["object"]]}
    settings.PAYMENT_REQUEST_FIXTURES = {}
    assert "attempts: checked=1 verified=1" in worker()
    assert service.totals(order)["net_cents"] == 5000
    api.checkout.sessions.create.assert_not_called()
    with pytest.raises(PermissionDenied):
        requests.prepare(actor, school, order.public_id)


def test_private_links_not_in_access_or_exception_output():
    path = "/pay/studio/monthly/DO-NOT-LOG/"
    for name in ("django.server", "django.request"):
        logger = logging.getLogger(name)
        line = logger.makeRecord(name, logging.ERROR, __file__, 1, "GET %s", (path,), None)
        assert logger.filter(line)
        assert "DO-NOT-LOG" not in logging.Formatter().format(line)
    line.request = RequestFactory().get(path)
    event = {"request": {"url": path}, "message": path, "breadcrumbs": {"values": [{"message": path}]},
             "exception": {"values": [{"value": path, "stacktrace": {"frames": [{"vars": {"path": path}}]}}]}}
    assert "DO-NOT-LOG" not in str(ops_errors.tag_sentry_event(event, {"log_record": line}))


def test_private_link_failure_in_django_sentry_transport(rf, monkeypatch, settings):
    from django.core.handlers.wsgi import WSGIHandler
    from sentry_sdk.integrations.django import DjangoIntegration
    from core.payments import recurring_customer
    from .test_ops_school_credentials import _capture_events

    settings.DEBUG = False
    sentinel = "private-" + uuid4().hex
    request = rf.get(reverse("monthly_review", args=["studio", sentinel]))

    def fail(request, school_slug, token, transport):
        raise RuntimeError("Cannot resolve " + token)

    monkeypatch.setattr(recurring_customer, "_review", fail)
    statuses = []
    with _capture_events(DjangoIntegration()) as events:
        response = WSGIHandler()(request.environ, lambda status, headers: statuses.append(status))
        try:
            assert sentinel not in b"".join(response).decode()
        finally:
            response.close()
    assert statuses == ["500 Internal Server Error"]
    assert len(events) == 1 and events[0]["transaction"] == "monthly_review"
    assert sentinel not in str(events) and "request" not in events[0]
