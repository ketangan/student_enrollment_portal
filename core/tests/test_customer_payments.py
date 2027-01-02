"""A payer can see one bill and start at most one checkout, without a staff login."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import product
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from django.db import connections
from django.test import Client
from django.utils import timezone

from core.models import PaymentNotification, School
from core.payments import customer, refunds, requests
from core.payments.models import LedgerEntry, PaymentAttempt, PaymentOrder
from scheduling.models import SchedulingProfile
from scheduling.tests.test_checkout import post_event, session_for
from .payment_simulator import decline, request_session, session_response
from .test_payment_workspace import detail, toggle
from .test_standalone_payments import event, issue, result, studio

pytestmark = pytest.mark.django_db(transaction=True)


def path(bill):
    return urlsplit(customer.payment_url(bill)).path


def state(client, url, expected, *, payable=False, status=200):
    response = client.get(url)
    assert response.status_code == status
    assert response.context["state"] == expected
    assert (b"Continue to secure checkout" in response.content) is payable
    assert b"payer@example.test" not in response.content
    assert "no-store" in response["Cache-Control"]
    assert response["Referrer-Policy"] == "strict-origin"
    return response.content


def test_reads_and_invalid_links_never_start_collection(studio, client, settings):
    actor, school, api = studio
    bill = issue(actor, school, payer_name="Sam Private", student_name="Child Private")
    issue(actor, school, description="Hidden bill")
    url = path(bill)
    body = state(client, url, "outstanding", payable=True)
    assert school.display_name.encode() in body
    assert b"Sam" in body and b"$50.00" in body and b"Belt test" in body
    assert b"Private" not in body and b"Hidden bill" not in body
    assert Client(enforce_csrf_checks=True).post(url).status_code == 403
    other = School.objects.create(slug="other", is_demo=True)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True, other.pk: True}
    with patch("django.core.signing.time.time", return_value=1):
        old = path(bill)
    for invalid in (url[:-1] + "x/", url.replace("/studio/", "/other/"), old):
        body = state(client, invalid, "expired" if invalid == old else "invalid",
                     status=410 if invalid == old else 404)
        assert b"Belt test" not in body
        assert client.post(invalid).status_code == 302
    PaymentOrder.objects.filter(pk=bill.order_id).update(total_cents=7600)
    state(client, url, "invalid", status=404)
    client.post(url)
    settings.PAYMENT_REQUEST_FIXTURES = {}
    assert client.get(url).status_code == client.post(url).status_code == 404
    assert not PaymentAttempt.objects.exists() and not api.mock_calls


def test_canceled_and_paused_links(studio, settings, client):
    actor, school, api = studio
    bill = issue(actor, school)
    url = path(bill)
    for enabled in (False, True, False, True):
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
        state(client, url, "outstanding" if enabled else "paused", payable=enabled)
        if not enabled:
            client.post(url)
    requests.cancel(actor, school, bill.order.public_id)
    assert b"Belt test" not in state(client, url, "canceled", status=410)
    client.post(url)
    assert not PaymentAttempt.objects.exists() and not api.mock_calls


def test_concurrent_anonymous_checkout_and_confirmed_refunds(studio, client, settings, mailoutbox):
    actor, school, api = studio
    bill = issue(actor, school)
    url = path(bill)
    api.checkout.sessions.create.side_effect = session_response
    ready = Barrier(3, timeout=10)

    def submit(_):
        try:
            ready.wait()
            return Client().post(url, {"amount": "1", "account": "other"}).url
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=3) as pool:
        destinations = list(pool.map(submit, range(3)))
    assert sum(u.startswith("https://checkout.stripe.com/") for u in destinations) == 1
    attempt = PaymentAttempt.objects.get()
    assert attempt.amount_cents == 5000
    assert api.checkout.sessions.create.call_args.kwargs["params"]["line_items"][0]["price_data"]["unit_amount"] == 5000
    for suffix in ("", "?paid=true"):
        state(client, url + suffix, "processing")
        client.post(url + suffix)
    assert not LedgerEntry.objects.exists()
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    evidence = event(attempt)
    for _ in range(2):
        assert post_event(client, settings, evidence).status_code == 200
    assert b"Total paid" in state(client, url, "paid")
    assert LedgerEntry.objects.count() == 1
    for cents, expected in ((1250, "partially_refunded"), (3750, "refunded")):
        refund = requests.approve_refund(actor, school, bill.order.public_id, attempt_id=attempt.public_id,
                                         key=uuid4(), amount_cents=cents)
        body = state(client, url, "refund_pending")
        assert f"A refund of ${cents / 100:.2f} is pending.".encode() in body
        assert b"pay again" not in body
        refunds.apply_snapshot(refund, result(refund))
        state(client, url, expected)
        client.post(url)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    state(client, url, "refunded")
    client.post(url)
    assert PaymentAttempt.objects.count() == 1
    api.checkout.sessions.create.assert_called_once()
    assert not mailoutbox and not PaymentNotification.objects.exists()


def test_decline_retry_seen_in_every_tab_and_staff_history(studio, client, settings):
    actor, school, api = studio
    bill = issue(actor, school)
    url = path(bill)
    api.checkout.sessions.create.side_effect = session_response
    checkout_url = client.post(url).url
    attempt = PaymentAttempt.objects.get()
    staff = Client()
    staff.force_login(actor)
    start = timezone.now()
    for seconds in (0, 10):
        with patch("django.utils.timezone.now", return_value=start + timedelta(seconds=seconds)):
            failure = decline(attempt)
            assert post_event(client, settings, failure).status_code == 200
            state(client, url, "failed", payable=True)
            assert b"Awaiting payment" not in staff.get(detail(bill)).content
            assert Client().post(url).url == checkout_url
            assert post_event(client, settings, failure).status_code == 200
            state(client, url, "processing")
            assert requests.history(actor, school, bill.order.public_id)["status"] == "processing"
    api.checkout.sessions.create.assert_called_once()
    late = decline(attempt)
    assert post_event(client, settings, late).status_code == 200
    state(client, url, "processing")
    with patch("django.utils.timezone.now", return_value=start + timedelta(seconds=20)):
        assert post_event(client, settings, event(attempt)).status_code == 200
        assert post_event(client, settings, decline(attempt) | {"created": int(start.timestamp())}).status_code == 200
    state(client, url, "paid")
    rows = staff.get(detail(bill)).context["events"]
    assert [r["result"] for r in rows] == ["Payment verified"] + ["Payment failed"] * 4
    assert not PaymentNotification.objects.exists()


def test_only_explicit_cancel_can_resume_the_exact_open_checkout(studio, client, settings):
    actor, school, api = studio
    url = path(issue(actor, school))
    api.checkout.sessions.create.side_effect = session_response
    original = client.post(url).url
    attempt = PaymentAttempt.objects.get()
    back = attempt.cancel_url
    for invalid in (url, url + "?resume=wrong"):
        assert b"Resume checkout" not in state(client, invalid, "processing")
        assert client.post(invalid).url != original
    api.checkout.sessions.retrieve.assert_not_called()
    # A booking checkout (the default scheduling fixture) cannot pay this bill.
    api.checkout.sessions.retrieve.return_value = session_for(attempt)
    assert b"Resume checkout" not in client.get(back).content
    api.checkout.sessions.retrieve.return_value = request_session(attempt)
    assert b"Resume checkout" in client.get(back).content
    assert client.post(back).url == original
    for change in ({"payment_intent": "pi_processing"}, {"payment_status": "paid"},
                   {"status": "expired"}, {"amount_total": 40}, {"id": "cs_test_other"}):
        api.checkout.sessions.retrieve.return_value = request_session(attempt) | change
        assert b"Resume checkout" not in client.get(back).content
        assert client.post(back).url != original
    api.checkout.sessions.retrieve.side_effect = TimeoutError
    assert b"Resume checkout" not in client.get(back).content
    api.checkout.sessions.retrieve.side_effect = None
    api.checkout.sessions.retrieve.return_value = request_session(attempt)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    assert client.post(back).url != original
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    assert b"Resume checkout" in client.get(back).content
    assert post_event(client, settings, event(attempt)).status_code == 200
    assert client.post(back).url != original
    state(client, url, "paid")
    api.checkout.sessions.create.assert_called_once()


def test_small_provider_clock_skew_does_not_override_retry(studio, client, settings):
    actor, school, api = studio
    url = path(issue(actor, school))
    api.checkout.sessions.create.side_effect = session_response
    client.post(url)
    attempt = PaymentAttempt.objects.get()
    now = int(timezone.now().timestamp())
    for invalid in (None, "1", now + 7200):
        assert post_event(client, settings, decline(attempt) | {"created": invalid}).status_code == 400
    assert post_event(client, settings, decline(attempt) | {"created": now + 10}).status_code == 200
    state(client, url, "failed", payable=True)
    client.post(url)
    state(client, url, "processing")


def test_timeout_stays_pending_until_verified_expiry(studio, client, settings):
    actor, school, api = studio
    url = path(issue(actor, school))
    api.checkout.sessions.create.side_effect = TimeoutError
    for _ in range(2):
        client.post(url)
        state(client, url, "processing")
    api.checkout.sessions.create.assert_called_once()
    attempt = PaymentAttempt.objects.get()
    assert attempt.state == "unknown"
    assert post_event(client, settings, event(attempt, expired=True)).status_code == 200
    state(client, url, "outstanding", payable=True)
    api.checkout.sessions.create.side_effect = session_response
    assert client.post(url).url.startswith("https://checkout.stripe.com/")
    assert PaymentAttempt.objects.count() == 2


def test_payer_link_is_independent_of_other_modules(studio, client, settings, mailoutbox):
    actor, school, api = studio
    profile = SchedulingProfile.objects.create(school=school, enabled=False)
    api.checkout.sessions.create.side_effect = session_response
    for index, switches in enumerate(product((False, True), repeat=3), 1):
        toggle(school, profile, *switches)
        bill = issue(actor, school)
        url = path(bill)
        state(client, url, "outstanding", payable=True)
        assert client.post(url).url.startswith("https://checkout.stripe.com/")
        toggle(school, profile, *(not switch for switch in switches))
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        state(client, url, "processing")
        assert post_event(client, settings, event(bill.order.attempts.get())).status_code == 200
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        state(client, url, "paid")
        assert LedgerEntry.objects.count() == PaymentAttempt.objects.count() == index
    assert not mailoutbox and not PaymentNotification.objects.exists()
