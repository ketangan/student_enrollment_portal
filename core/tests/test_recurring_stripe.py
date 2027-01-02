"""SDK contract checks. The only transport is the in-memory provider below."""
import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import product
from threading import Barrier
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
import stripe
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from stripe import StripeClient

from core.models import PaymentNotification, School, SchoolAdminMembership
from core.payments import recurring, recurring_links, recurring_stripe as adapter, service
from core.payments.models import LedgerEntry, PaymentAccount, RecurringAuthorization, RecurringReview, Refund
from scheduling.models import SchedulingProfile
from .test_payment_workspace import toggle
from .test_recurring_payments import data
from .test_standalone_payments import studio

pytestmark = pytest.mark.django_db(transaction=True)
SESSION = "cs_test_example"
NOW = datetime(2028, 1, 31, 13, 0, 0, 123000, tzinfo=UTC)
FEB = datetime(2028, 2, 29, 13, tzinfo=UTC)
MAR = datetime(2028, 3, 31, 13, tzinfo=UTC)


def page(*items, more=False):
    return {"object": "list", "data": list(items), "has_more": more, "url": "/v1/invoice_payments"}


class Provider:
    def __init__(self, agreement):
        self.agreement = agreement
        self.objects = {"account": {"object": "account", "id": "acct_synthetic"}}
        self.posts = []
        self.calls = []
        self.timeout = False
        self.clock = NOW

    def __call__(self, method, url, headers, post_data):
        assert headers["Stripe-Version"] == "2026-01-28.clover"
        assert "Stripe-Account" not in headers
        path = urlsplit(url).path.removeprefix("/v1/")
        self.calls.append((method, path))
        encoded = urlsplit(url).query if method == "delete" else post_data
        params = {k: v[0] for k, v in parse_qs(encoded or "").items()}
        if method == "get" and path in ("checkout/sessions", "events", "invoices"):
            query = parse_qs(urlsplit(url).query)
            assert query["limit"] == ["100"]
            if path == "invoices":
                assert query["subscription"] == ["sub_test"]
            else:
                assert "created[gte]" in query and "created[lte]" in query
                if path == "events":
                    assert query["type"] == ["checkout.session.completed"]
            items = [obj for key, obj in self.objects.items() if key.startswith(path + "/")]
            return json.dumps(page(*items)), 200, {}
        if method == "post":
            self.posts.append((path, headers["Idempotency-Key"], params))
        if method == "post" and path == "checkout/sessions":
            assert params["mode"] == "subscription" and "customer" not in params
            assert "customer_email" not in params and "customer_creation" not in params
            assert params["line_items[0][price_data][recurring][interval]"] == "month"
            assert params["line_items[0][price_data][unit_amount]"] == "5000"
            assert params["consent_collection[terms_of_service]"] == "required"
            assert params["custom_text[terms_of_service_acceptance][message]"] == self.agreement.terms
            keys = ("purpose", "agreement", "school", "setup")
            metadata = {k: params[f"metadata[{k}]"] for k in keys}
            assert metadata == {k: params[f"subscription_data[metadata][{k}]"] for k in keys}
            path += "/" + SESSION
            self.objects[path] = dict(object="checkout.session", id=SESSION, livemode=False,
                mode="subscription", metadata=metadata, client_reference_id=params["client_reference_id"],
                status="open", payment_status="unpaid", amount_total=5000, currency="usd",
                expires_at=int(params["expires_at"]), url="https://checkout.stripe.com/c/pay/example",
                consent_collection=dict(terms_of_service="required"),
                custom_text=dict(terms_of_service_acceptance=dict(message=self.agreement.terms)))
        elif path == "subscriptions/sub_test":
            if method == "post":
                assert params == {"cancel_at_period_end": "true"}
                self.objects[path].update(cancel_at_period_end=True, cancel_at=int(FEB.timestamp()))
            if method == "delete":
                assert params == {"invoice_now": "false", "prorate": "false"}
                self.objects[path].update(status="canceled", ended_at=int(self.clock.timestamp()))
        elif path == "invoice_payments":
            args = parse_qs(urlsplit(url).query)
            path += "/" + args["invoice"][0]
            if "starting_after" in args:
                path += "/" + args["starting_after"][0]
        elif path == "refunds" and method == "post":
            assert params["payment_intent"] == "pi_initial"
            self.objects[path] = dict(object="refund", id="re_first", status="succeeded",
                payment_intent=params["payment_intent"], currency="usd", amount=int(params["amount"]),
                metadata={key: params[f"metadata[{key}]"] for key in ("payment_refund", "payment_order")})
        elif path == "refunds":
            return json.dumps(page(self.objects["refunds"])), 200, {}
        if self.timeout and method in ("post", "delete"):
            self.timeout = False
            raise stripe.APIConnectionError("Synthetic timeout")
        return json.dumps(self.objects[path]), 200, {}

    def complete(self):
        session = self.objects["checkout/sessions/" + SESSION]
        session.update(status="complete", payment_status="paid", customer="cus_payer",
                       subscription="sub_test", consent=dict(terms_of_service="accepted"))
        self.objects["events/evt_completed"] = dict(object="event", id="evt_completed",
            type="checkout.session.completed", livemode=False, created=int(self.clock.timestamp()),
            data=dict(object=dict(id=SESSION)))
        self.objects["customers/cus_payer"] = dict(object="customer", id="cus_payer", livemode=False)
        self.objects["subscriptions/sub_test"] = dict(
            object="subscription", id="sub_test", livemode=False, metadata=session["metadata"].copy(),
            customer="cus_payer", status="active", cancel_at_period_end=False,
            collection_method="charge_automatically", start_date=int(NOW.timestamp()),
            items=page(dict(object="subscription_item", id="si_test", quantity=1,
                current_period_end=int(FEB.timestamp()), price=dict(object="price", unit_amount=5000,
                    currency="usd", recurring=dict(interval="month", interval_count=1, usage_type="licensed")))))

    def invoice(self, name="initial", start=NOW, end=FEB, paid=True):
        ref, intent = "in_" + name, "pi_" + name
        self.objects["invoices/" + ref] = dict(
            object="invoice", id=ref, livemode=False, customer="cus_payer", status="paid" if paid else "open",
            created=int(start.timestamp()), amount_paid=5000 if paid else 0, total=5000, amount_due=5000, amount_overpaid=0,
            currency="usd", attempt_count=1, status_transitions=dict(paid_at=int(start.timestamp()) if paid else None),
            parent=dict(type="subscription_details", subscription_details=dict(subscription="sub_test")),
            period_start=int((start - timedelta(days=30)).timestamp()), period_end=int(start.timestamp()),
            lines=page(dict(object="line_item", amount=5000, quantity=1, currency="usd",
                period=dict(start=int(start.timestamp()), end=int(end.timestamp())),
                parent=dict(type="subscription_item_details", subscription_item_details=dict(
                    subscription="sub_test", subscription_item="si_test", proration=False)))))
        self.objects["invoice_payments/" + ref] = page(dict(
            object="invoice_payment", id="inpay_" + name, invoice=ref, currency="usd", livemode=False,
            status="paid" if paid else "open", amount_paid=5000 if paid else None,
            payment=dict(type="payment_intent", payment_intent=intent)))
        self.objects["payment_intents/" + intent] = dict(
            object="payment_intent", id=intent, currency="usd", livemode=False, customer="cus_payer",
            status="succeeded", amount_received=5000)

    def send(self, kind="checkout.session.completed", reference=SESSION, *, secret=b"whsec_monthly", **overrides):
        message = dict(object="event", id="evt_" + uuid4().hex, type=kind, livemode=False,
                       created=int(self.clock.timestamp()), data=dict(object=dict(id=reference)))
        payload = json.dumps({**message, **overrides})
        stamp = int(time.time())
        digest = hmac.new(secret, f"{stamp}.{payload}".encode(), hashlib.sha256).hexdigest()
        return adapter.receive(payload, f"t={stamp},v1={digest}", respond=self)


@pytest.fixture
def flow(studio, monkeypatch, settings):
    settings.RECURRING_STRIPE_TEST_WEBHOOK_SECRET = "whsec_monthly"
    actor, school, _ = studio
    monkeypatch.setattr(stripe, "StripeClient", StripeClient)
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    provider = Provider(recurring.offer(actor, school, **data()))
    monkeypatch.setattr(timezone, "now", lambda: provider.clock)
    return provider, (actor, school, provider.agreement.public_id)


def test_timeout_replay_and_paid_monthly_recovery(flow, settings, mailoutbox):
    provider, args = flow
    provider.timeout = True
    with pytest.raises(stripe.APIConnectionError):
        adapter.start(*args, respond=provider)
    for _ in range(2):
        assert adapter.start(*args, respond=provider).startswith("https://checkout.stripe.com/")
    assert len(provider.posts) == 2 and provider.posts[0] == provider.posts[1]
    provider.complete()
    provider.invoice()
    initial = provider.send("invoice.paid", "in_initial")
    assert provider.send() == provider.send()
    assert initial.period_start == NOW.date() and initial.status == "paid"
    assert provider.send("invoice.paid", "in_initial") == initial
    settings.PAYMENT_REQUEST_FIXTURES = {args[1].pk: False}
    provider.clock = FEB
    provider.invoice("renewal", FEB, MAR, False)
    assert provider.send("invoice.payment_failed", "in_renewal").status == "failed"
    provider.invoice("renewal", FEB, MAR)
    provider.clock = FEB + timedelta(hours=1)
    provider.objects["invoices/in_renewal"]["status_transitions"]["paid_at"] = int(provider.clock.timestamp())
    invoice = provider.send("invoice.paid", "in_renewal")
    assert invoice.period_start == FEB.date() and invoice.status == "paid"
    assert provider.send("invoice.payment_failed", "in_renewal").status == "paid"
    assert LedgerEntry.objects.count() == 2 and not PaymentNotification.objects.exists() and not mailoutbox
    assert not RecurringReview.objects.exists()


@pytest.mark.parametrize("mode", ["period_end", "immediate"])
def test_provider_confirmation_not_local_cancel(flow, settings, mode):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    settings.PAYMENT_REQUEST_FIXTURES = {args[1].pk: False}
    provider.send()
    assert recurring.reviews(*args[:2]).get().reason == "activation_during_pause"
    with pytest.raises(PermissionDenied):
        adapter.start(*args, respond=provider)
    provider.timeout = True
    with pytest.raises(stripe.APIConnectionError):
        adapter.cancel(*args, mode=mode, respond=provider)
    assert recurring.renewal_counts(*args[:2])["confirmed"] == 1
    for _ in range(2):
        updated = adapter.cancel(*args, mode=mode, respond=provider)
        assert updated.status == ("ending" if mode == "period_end" else "ended")
    assert sum(path == "subscriptions/sub_test" and method != "get" for method, path in provider.calls) == 1
    if mode == "period_end":
        provider.clock = FEB
        provider.objects["subscriptions/sub_test"].update(status="canceled", ended_at=int(FEB.timestamp()))
    assert provider.send("customer.subscription.deleted", "sub_test").status == "ended"
    assert provider.send("customer.subscription.updated", "sub_test").status == "ended"
    assert not LedgerEntry.objects.exists()


@pytest.mark.parametrize("timeout, live", [(False, False), (True, False), (True, True)])
def test_refund_succeeds_without_duplicate_submission(flow, settings, timeout, live):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.send()
    provider.invoice()
    invoice = provider.send("invoice.paid", "in_initial")
    settings.PAYMENT_REQUEST_FIXTURES = {args[1].pk: False}
    refund = recurring.approve_refund(*args, invoice_id=invoice.public_id, key=uuid4(),
                                      amount_cents=1250, expected_net_cents=5000)
    if timeout:
        provider.timeout = True
        assert not adapter.process_refund(refund.public_id, respond=provider)
        assert Refund.objects.get().state == "unknown"
        assert service.totals(invoice.order)["net_cents"] == 5000
        provider.clock += timedelta(minutes=6)
    if live:
        provider.objects["refunds"]["livemode"] = True
        assert not adapter.process_refund(refund.public_id, respond=provider)
        assert LedgerEntry.objects.count() == 1
        assert Refund.objects.get().state == "unknown"
        return
    assert adapter.process_refund(refund.public_id, respond=provider)
    assert service.totals(invoice.order)["net_cents"] == 3750
    assert len([post for post in provider.posts if post[0] == "refunds"]) == 1
    assert not adapter.process_refund(refund.public_id, respond=provider)
    assert LedgerEntry.objects.count() == 2


def test_wrong_school_account_consent_and_scope(flow, settings):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    session = provider.objects["checkout/sessions/" + SESSION]
    sub = provider.objects["subscriptions/sub_test"]
    item = sub["items"]["data"][0]
    for obj, key, bad in (
        (session["metadata"], "school", "999"), (session, "mode", "payment"),
        (session["consent"], "terms_of_service", None), (session, "livemode", True),
        (session["custom_text"]["terms_of_service_acceptance"], "message", "Other terms"),
        (sub["metadata"], "setup", "wrong"), (sub, "customer", "cus_other"),
        (item["price"], "unit_amount", 4999), (item["price"]["recurring"], "interval", "day"),
        (provider.objects["customers/cus_payer"], "id", "cus_other"), (provider.objects["account"], "id", "acct_other"),
    ):
        old, obj[key] = obj[key], bad
        with pytest.raises(ValidationError):
            provider.send()
        obj[key] = old
    before = len(provider.calls)
    for bad in (dict(livemode=True), dict(account="acct_other"), dict(created=int(MAR.timestamp()))):
        with pytest.raises(ValidationError):
            provider.send(**bad)
    settings.RECURRING_STRIPE_TEST_WEBHOOK_SECRET = "whsec_wrong"
    with pytest.raises(ValidationError):
        provider.send()
    assert not RecurringAuthorization.objects.exists() and len(provider.calls) == before


def test_verified_payment_scope_and_pagination(flow):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.send()
    provider.invoice()
    receipt = provider.objects["invoice_payments/in_initial"]["data"][0]
    intent = provider.objects["payment_intents/pi_initial"]
    for obj, key, bad in ((receipt, "invoice", "in_other"), (receipt, "livemode", True),
                          (intent, "customer", "cus_wrong"), (intent, "amount_received", 4500),
                          (intent, "status", "processing")):
        old, obj[key] = obj[key], bad
        with pytest.raises(ValidationError):
            provider.send("invoice.paid", "in_initial")
        obj[key] = old
    assert not LedgerEntry.objects.exists()
    provider.objects["invoice_payments/in_initial"] = page(dict(receipt, status="canceled", id="inpay_old"), more=True)
    provider.objects["invoice_payments/in_initial/inpay_old"] = page(receipt)
    assert provider.send("invoice.paid", "in_initial").status == "paid"


def test_expired_session_and_stale_attempt_never_restart(flow):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.clock = FEB
    with pytest.raises(ValidationError):
        adapter.start(*args, respond=provider)
    provider.objects["checkout/sessions/" + SESSION]["status"] = "expired"
    assert provider.send("checkout.session.expired").status == "ended"
    assert len(provider.posts) == 1 and not LedgerEntry.objects.exists()


def test_no_setup_when_future_or_unavailable(flow, settings):
    provider, args = flow
    future = recurring.offer(*args[:2], **dict(data(), first_charge=FEB.date()))
    with pytest.raises(ValidationError):
        adapter.start(*args[:2], future.public_id, respond=provider)
    future.refresh_from_db()
    assert future.setup_key is None
    for env, fixtures in [("shared", {}), ("shared", {args[1].pk: False}), ("demo", {args[1].pk: True}),
                          ("production", {args[1].pk: True})]:
        settings.PORTAL_DEPLOYMENT_ENV = env
        settings.PAYMENT_REQUEST_FIXTURES = fixtures
        with pytest.raises((PermissionDenied, ValidationError)):
            adapter.start(*args, respond=provider)
    assert not provider.calls


@pytest.mark.parametrize("problem", ["custom", "date", "price", "quantity"])
def test_unexpected_provider_cancellation_needs_review(flow, problem):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.send()
    sub = provider.objects["subscriptions/sub_test"]
    sub.update(cancel_at_period_end=problem != "custom", cancel_at=int(FEB.timestamp()))
    if problem == "date":
        sub["cancel_at"] += 3600
    if problem == "price":
        sub["items"]["data"][0]["price"]["unit_amount"] += 500
    if problem == "quantity":
        sub["items"]["data"][0]["quantity"] = 2
    assert provider.send("customer.subscription.updated", "sub_test").reason == "changed_cancellation"
    assert recurring.renewal_counts(*args[:2]) == {"confirmed": 0, "uncertain": 1}
    assert not LedgerEntry.objects.exists()


@pytest.mark.parametrize("case", ["void", "uncollectible", "overpaid", "split", "credit",
                                   "charge", "payment_record", "wrong_item", "proration"])
def test_unexpected_invoice_money_retained_not_posted(flow, case):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.send()
    provider.invoice()
    invoice = provider.objects["invoices/in_initial"]
    payments = provider.objects["invoice_payments/in_initial"]["data"]
    if case in ("void", "uncollectible"):
        invoice.update(status=case, amount_paid=0)
        payments.clear()
    if case == "overpaid":
        invoice.update(amount_paid=6000, amount_overpaid=1000)
        payments[0]["amount_paid"] = 6000
        provider.objects["payment_intents/pi_initial"]["amount_received"] = 6000
    if case == "credit":
        invoice.update(amount_due=0, amount_paid=0)
        payments.clear()
    if case == "split":
        payments[0]["amount_paid"] = 3000
        payments.append(dict(payments[0], id="inpay_second", amount_paid=2000,
                             payment=dict(type="payment_intent", payment_intent="pi_second")))
        first = provider.objects["payment_intents/pi_initial"]
        first["amount_received"] = 3000
        provider.objects["payment_intents/pi_second"] = dict(first, id="pi_second", amount_received=2000)
    if case in ("charge", "payment_record"):
        payments[0]["payment"]["type"] = case
    if case in ("wrong_item", "proration"):
        details = invoice["lines"]["data"][0]["parent"]["subscription_item_details"]
        if case == "wrong_item":
            details["subscription_item"] = "si_other"
        else:
            details["proration"] = True
    for _ in range(2):
        review = provider.send("invoice.paid", "in_initial")
        assert isinstance(review, RecurringReview)
    assert not LedgerEntry.objects.exists()
    if case == "split":
        assert set(RecurringReview.objects.values_list("intent", "reported_cents")) == {
            ("pi_initial", 3000), ("pi_second", 2000)}
    else:
        assert review.reported_cents == invoice["amount_paid"] and RecurringReview.objects.count() == 1


@pytest.mark.parametrize("kind,code,error", [
    ("idempotency_error", "idempotency_key_in_use", stripe.IdempotencyError),
    ("invalid_request_error", "resource_missing", stripe.InvalidRequestError),
    ("invalid_request_error", "parameter_invalid_empty", stripe.InvalidRequestError),
])
def test_provider_rejection_never_grants_access(flow, kind, code, error):
    provider, args = flow

    def reject(method, url, headers, post_data):
        if method == "post":
            return json.dumps(dict(error=dict(type=kind, code=code, message="Simulated rejection"))), 400, {}
        return provider(method, url, headers, post_data)

    with pytest.raises(error):
        adapter.start(*args, respond=reject)
    provider.agreement.refresh_from_db()
    assert provider.agreement.status == "pending" and not provider.agreement.checkout_session
    assert not LedgerEntry.objects.exists()


def test_clock_and_day_boundary(flow):
    provider, args = flow
    provider.clock = NOW.replace(hour=23, minute=15)
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.objects["subscriptions/sub_test"]["start_date"] = int(provider.clock.timestamp())
    provider.send(created=int(provider.clock.timestamp()) + 3)
    provider.invoice(start=provider.clock)
    provider.clock += timedelta(hours=1)
    provider.objects["invoices/in_initial"]["status_transitions"]["paid_at"] = int(provider.clock.timestamp())
    invoice = provider.send("invoice.paid", "in_initial")
    assert invoice.period_start == NOW.date() and invoice.paid_at.date() == provider.clock.date()


def test_repeated_module_and_collection_changes_do_not_create_payments(flow, settings, mailoutbox):
    provider, args = flow
    actor, school, public_id = args
    profile = SchedulingProfile.objects.create(school=school, enabled=False)
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.send()
    provider.invoice()
    for flags in product([False, True], repeat=3):
        toggle(school, profile, *flags)
        for enabled in (False, True):
            settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
            with pytest.raises((ValidationError, PermissionDenied)):
                adapter.start(*args, respond=provider)
            assert provider.send("invoice.paid", "in_initial", id="evt_replay").status == "paid"
            assert recurring.history(actor, school, public_id).count() == 1
    assert LedgerEntry.objects.count() == 1 and len(provider.posts) == 1
    assert not PaymentNotification.objects.exists() and not mailoutbox


def test_pause_in_flight_withholds_url_and_retains_authorization(flow, settings):
    provider, args = flow

    def pause(method, url, headers, post_data):
        response = provider(method, url, headers, post_data)
        if method == "post":
            settings.PAYMENT_REQUEST_FIXTURES = {args[1].pk: False}
        return response

    with pytest.raises(PermissionDenied):
        adapter.start(*args, respond=pause)
    provider.agreement.refresh_from_db()
    assert provider.agreement.checkout_session == SESSION
    provider.complete()
    provider.send()
    assert recurring.reviews(*args[:2]).get().reason == "activation_during_pause"
    assert len(provider.posts) == 1


def test_timeout_then_provider_expiry_can_release_the_correct_offer(flow):
    provider, args = flow
    provider.timeout = True
    with pytest.raises(stripe.APIConnectionError):
        adapter.start(*args, respond=provider)
    provider.agreement.refresh_from_db()
    assert not provider.agreement.checkout_session
    provider.objects["checkout/sessions/" + SESSION].update(status="expired")
    provider.clock += timedelta(hours=2)
    assert provider.send("checkout.session.expired").status == "ended"
    assert len(provider.posts) == 1


def test_lost_checkout_response_only_recovers_unique_match(flow):
    provider, args = flow
    provider.timeout = True
    with pytest.raises(stripe.APIConnectionError):
        adapter.start(*args, respond=provider)
    session = provider.objects.pop("checkout/sessions/" + SESSION)
    for count in (0, 2):
        for index in range(count):
            provider.objects[f"checkout/sessions/cs_test_{index}"] = dict(session, id=f"cs_test_{index}")
        with pytest.raises(ValidationError):
            adapter.recover(*args[1:], respond=provider)
        provider.agreement.refresh_from_db()
        assert provider.agreement.checkout_session is None
    del provider.objects["checkout/sessions/cs_test_1"]
    assert adapter.recover(*args[1:], respond=provider).checkout_session == "cs_test_0"
    provider.objects["checkout/sessions/cs_test_0"]["status"] = "expired"
    provider.clock += timedelta(hours=2)
    assert adapter.recover(*args[1:], respond=provider).status == "ended"
    assert len(provider.posts) == 1 and not LedgerEntry.objects.exists()


def test_missed_setup_invoice_and_cancellation_are_recoverable_during_pause(flow, settings, mailoutbox):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.invoice()
    settings.PAYMENT_REQUEST_FIXTURES = {args[1].pk: False}
    provider.clock += timedelta(hours=4)
    provider.calls.clear()
    adapter.recover(*args[1:], respond=provider)
    assert RecurringReview.objects.get().reason == "activation_during_pause"
    auth = RecurringAuthorization.objects.get()
    assert auth.accepted_at == NOW.replace(microsecond=0)
    assert provider.send(created=int(NOW.timestamp())) == auth
    provider.objects["subscriptions/sub_test"].update(status="canceled", ended_at=int(provider.clock.timestamp()))
    assert adapter.recover(*args[1:], respond=provider).status == "ended"
    assert LedgerEntry.objects.count() == 1
    assert all(method == "get" for method, _ in provider.calls)
    assert not PaymentNotification.objects.exists() and not mailoutbox


def test_subscription_first_requires_original_completion_and_matching_consent(flow):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    sub = provider.objects["subscriptions/sub_test"]
    sub["metadata"]["extra"] = "unrelated"
    session = provider.objects["checkout/sessions/" + SESSION]
    session["metadata"]["note"] = "another extra"
    event = provider.objects.pop("events/evt_completed")
    with pytest.raises(ValidationError):
        provider.send("customer.subscription.updated", "sub_test")
    provider.objects["events/evt_completed"] = event
    provider.objects["events/unrelated"] = dict(object="event", data=None)
    session["consent"] = {}
    with pytest.raises(ValidationError):
        provider.send("customer.subscription.updated", "sub_test")
    assert not RecurringAuthorization.objects.exists()
    session["consent"]["terms_of_service"] = "accepted"
    assert provider.send("customer.subscription.updated", "sub_test").status == "active"
    assert provider.send() == RecurringAuthorization.objects.get()


def test_no_cross_school_routing_from_event_or_changed_provider_metadata(flow, settings):
    provider, args = flow
    actor, school, _ = args
    other = School.objects.create(slug="other", display_name="Other", is_demo=True)
    SchoolAdminMembership.objects.create(user=actor, school=other, role="owner")
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True, other.pk: True}
    PaymentAccount.objects.create(school=other, reference="acct_synthetic", scope="platform_demo", enabled=True)
    second = recurring.offer(actor, other, **data())
    second = recurring.prepare_setup(actor, other, second.public_id)
    adapter.start(*args, respond=provider)
    provider.complete()
    session = provider.objects["checkout/sessions/" + SESSION]
    original = session["metadata"]
    foreign = adapter._metadata(second)
    for changed in (foreign, dict(original, setup=foreign["setup"]), dict(original, purpose="booking"), {}):
        session["metadata"] = changed
        with pytest.raises(ValidationError):
            provider.send()
    session["metadata"] = original
    result = provider.send(data={"object": {"id": SESSION, "metadata": foreign}})
    assert result.agreement.school_id == school.pk
    second.refresh_from_db()
    assert second.checkout_session is None and not hasattr(second, "authorization")
    provider.invoice()
    provider.objects["subscriptions/sub_test"]["metadata"] = foreign
    with pytest.raises(ValidationError):
        provider.send("invoice.paid", "in_initial")
    assert not LedgerEntry.objects.exists()


def test_separate_signature_and_environment_before_provider_access(flow, settings):
    provider, _ = flow
    with pytest.raises(ValidationError):
        provider.send(secret=b"whsec_synthetic")
    settings.STRIPE_WEBHOOK_SECRET = "whsec_platform_fixture"
    for secret in ("", settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET, settings.STRIPE_WEBHOOK_SECRET):
        settings.RECURRING_STRIPE_TEST_WEBHOOK_SECRET = secret
        with pytest.raises(ValidationError):
            provider.send(secret=secret.encode())
    settings.RECURRING_STRIPE_TEST_WEBHOOK_SECRET = "whsec_monthly"
    for env in ("demo", "production"):
        settings.PORTAL_DEPLOYMENT_ENV = env
        with pytest.raises(ValidationError):
            provider.send()
    assert not provider.calls


def test_concurrent_invoice_webhook_and_recovery_record_once(flow):
    assert connection.vendor == "postgresql"
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.invoice()
    barrier = Barrier(2)

    def run(operation):
        try:
            barrier.wait(timeout=10)
            operation()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(run, lambda: adapter.recover(*args[1:], respond=provider))
        b = pool.submit(run, lambda: provider.send("invoice.paid", "in_initial"))
        a.result(timeout=15)
        b.result(timeout=15)
    assert RecurringAuthorization.objects.count() == LedgerEntry.objects.count() == 1
    assert provider.agreement.invoices.get().status == "paid"
    assert len(provider.posts) == 1 and not RecurringReview.objects.exists()


def test_unexpected_activation_keeps_renewals_in_review(flow):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.objects["subscriptions/sub_test"]["status"] = "past_due"
    assert provider.send().reason == "unexpected_activation"
    provider.clock = FEB
    provider.invoice("next", FEB, MAR)
    assert adapter.recover(*args[1:], respond=provider).reason == "unexpected_activation"
    assert RecurringReview.objects.get(reason="unconfirmed_invoice").reference == "in_next"
    assert provider.send("invoice.paid", "in_next").reason == "unconfirmed_invoice"
    assert RecurringReview.objects.count() == 2
    assert not LedgerEntry.objects.exists() and not RecurringAuthorization.objects.exists()


@pytest.mark.parametrize("mode, expected", [("immediate", "ended"), ("period_end", "ending")])
def test_authorized_stop_survives_metadata_change_but_not_identity_change(flow, mode, expected):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    provider.send()
    sub = provider.objects["subscriptions/sub_test"]
    sub["metadata"] = {}
    provider.calls.clear()
    for obj, field, other in (
        (provider.objects["account"], "id", "acct_other"),
        (sub, "id", "sub_other"),
        (sub, "customer", "cus_other"),
    ):
        original, obj[field] = obj[field], other
        with pytest.raises(ValidationError):
            adapter.cancel(*args, mode=mode, respond=provider)
        obj[field] = original
    assert all(method == "get" for method, _ in provider.calls)
    assert not RecurringReview.objects.exists()
    provider.invoice()
    with pytest.raises(ValidationError):
        provider.send("invoice.paid", "in_initial")
    for _ in range(2):
        assert adapter.cancel(*args, mode=mode, respond=provider).status == expected
    assert [method for method, _ in provider.calls if method != "get"] == [
        "delete" if mode == "immediate" else "post"]
    assert RecurringReview.objects.get().reason == "changed_subscription_metadata"
    assert recurring.renewal_counts(*args[:2]) == {"confirmed": 0, "uncertain": 1}
    assert not LedgerEntry.objects.exists()


def test_partial_or_conflicting_consent_history_never_authorizes(flow):
    provider, args = flow
    adapter.start(*args, respond=provider)
    provider.complete()
    completed = provider.objects["events/evt_completed"]
    provider.objects["events/conflict"] = dict(completed, id="evt_conflict", created=completed["created"] + 1)
    with pytest.raises(ValidationError):
        adapter.recover(*args[1:], respond=provider)

    def truncated(method, url, headers, post_data):
        if urlsplit(url).path == "/v1/events":
            return json.dumps(page(completed, more=True)), 200, {}
        return provider(method, url, headers, post_data)

    with pytest.raises(ValidationError, match="lookup limit"):
        adapter.recover(*args[1:], respond=truncated)
    assert not RecurringAuthorization.objects.exists() and not LedgerEntry.objects.exists()


@pytest.mark.parametrize("mode", ["immediate", "period_end"])
def test_hosted_checkout_requires_initiating_browser_and_provider_evidence(flow, settings, client, mode, mailoutbox):
    provider, args = flow
    actor, school, public_id = args
    settings.PAYMENTS_SANDBOX_TRANSPORT = provider
    recurring_links.issue(*args, previous="")
    provider.agreement.refresh_from_db()
    path = urlsplit(recurring_links.authorization_url(provider.agreement)).path
    received = reverse("monthly_received", args=[school.slug, public_id])
    callback = received + "?session=" + SESSION
    for switch in (None, False, None, False):
        settings.PAYMENT_REQUEST_FIXTURES = {} if switch is None else {school.pk: switch}
        response = client.post(path, {"action": "continue"})
        assert response.status_code == (404 if switch is None else 200)
        assert not provider.calls
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    assert client.post(path, {"action": "authorize", "consent": "yes"}).status_code == 403
    assert client.post(path, {"action": "continue"}).url.startswith("https://checkout.stripe.com/")
    assert client.get(received + "?cancel=1").url == path
    assert Client().post(path, {"action": "continue"}).status_code == 404
    assert client.post(path, {"action": "continue"}).url.startswith("https://checkout.stripe.com/")
    assert client.get(received + "?session=cs_test_wrong").status_code == 403
    assert client.get(callback).context["state"] == "reviewing"
    assert not LedgerEntry.objects.exists() and len(provider.posts) == 1
    provider.complete()
    provider.invoice()
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    other = Client()
    assert other.get(callback).context["state"] == "reviewing"
    assert LedgerEntry.objects.count() == 1 and other.get(received).status_code == 403
    provider.clock += timedelta(minutes=45)
    assert client.get(callback).url == received
    assert b"Payment received" in client.get(received).content
    assert Client().get(received).status_code == 403
    manage = reverse("monthly_manage", args=[school.slug, public_id])
    assert client.post(manage, {"action": "method"}).status_code == 302
    response = client.post(manage, {"action": "cancel", "confirm": "yes", "mode": mode,
                                    "boundary": FEB.date().isoformat()}, follow=True)
    assert b"Cancellation confirmed" in response.content
    assert LedgerEntry.objects.count() == 1 and not mailoutbox


@pytest.mark.parametrize("off", ["removed", "expired_browser", "inactive"])
def test_return_records_money_but_cannot_grant_billing_access(flow, settings, client, off):
    provider, args = flow
    _, school, public_id = args
    settings.PAYMENTS_SANDBOX_TRANSPORT = provider
    recurring_links.issue(*args, previous="")
    provider.agreement.refresh_from_db()
    path = urlsplit(recurring_links.authorization_url(provider.agreement)).path
    assert client.post(path, {"action": "continue"}).status_code == 302
    provider.complete()
    provider.invoice()
    if off == "removed":
        settings.PAYMENT_REQUEST_FIXTURES = {}
    elif off == "inactive":
        school.is_active = False
        school.save(update_fields=["is_active"])
    else:
        provider.clock += timedelta(hours=2)
    received = reverse("monthly_received", args=[school.slug, public_id])
    response = client.get(received + "?session=" + SESSION)
    assert response.status_code == 200 and response.context["state"] == "reviewing"
    assert LedgerEntry.objects.count() == RecurringAuthorization.objects.count() == 1
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    school.is_active = True
    school.save(update_fields=["is_active"])
    assert client.get(received).status_code == 403


def test_hosted_timeout_reuses_setup_and_retries_pending_stop(flow, settings, client):
    provider, args = flow
    _, school, public_id = args
    settings.PAYMENTS_SANDBOX_TRANSPORT = provider
    recurring_links.issue(*args, previous="")
    provider.agreement.refresh_from_db()
    path = urlsplit(recurring_links.authorization_url(provider.agreement)).path
    provider.timeout = True
    assert client.post(path, {"action": "continue"}).context["state"] == "reviewing"
    assert Client().post(path, {"action": "continue"}).status_code == 404
    assert client.post(path, {"action": "continue"}).status_code == 302
    assert provider.posts[0] == provider.posts[1]
    provider.complete()
    provider.invoice()
    received = reverse("monthly_received", args=[school.slug, public_id])
    assert client.get(received + "?session=" + SESSION).url == received
    manage = reverse("monthly_manage", args=[school.slug, public_id])

    def offline(*args):
        raise stripe.APIConnectionError("Synthetic outage")

    settings.PAYMENTS_SANDBOX_TRANSPORT = offline
    response = client.post(manage, {"action": "cancel", "confirm": "yes", "mode": "immediate",
                                    "boundary": FEB.date().isoformat()}, follow=True)
    assert b"Cancellation pending" in response.content
    provider.clock = FEB
    provider.invoice("next", FEB, MAR)

    def stop_unavailable(method, *args):
        return offline() if method == "delete" else provider(method, *args)

    with pytest.raises(stripe.APIConnectionError):
        adapter.recover(school, public_id, respond=stop_unavailable)
    assert LedgerEntry.objects.count() == 2
    assert adapter.recover(school, public_id, respond=provider).status == "ended"
    assert adapter.recover(school, public_id, respond=provider).status == "ended"
    assert provider.calls.count(("delete", "subscriptions/sub_test")) == 1
