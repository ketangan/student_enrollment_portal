from datetime import timedelta
from itertools import product
from uuid import uuid4

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.models import PaymentNotification, School, SchoolAdminMembership
from core.payments import checkout, refunds, requests, service
from core.payments.models import LedgerEntry, PaymentAccount, PaymentAttempt, PaymentOrder, PaymentRequest, Refund
from scheduling.models import Location, SchedulingMembership, SchedulingProfile
from scheduling.school_navigation import workflow_policy
from .test_standalone_payments import event, issue, result, studio

pytestmark = pytest.mark.django_db


def activity(school):
    return reverse("payment_activity", args=[school.slug])


def detail(bill):
    return reverse("payment_detail", args=[bill.order.school.slug, bill.order.public_id])


def payload():
    return dict(key=str(uuid4()), student_name="Student", payer_name="Parent", payer_email="payer@example.test",
                description="Workshop", amount="43.75", due_date=timezone.localdate().isoformat())


def paid(actor, school):
    bill = issue(actor, school, description="Paid lesson")
    attempt = requests.prepare(actor, school, bill.order.public_id)
    checkout.apply_event(event(attempt))
    return bill, dict(action="refund", amount="12.34", key=str(uuid4()), return_excess="no", expected_net_cents=5000,
                      attempt_id=str(attempt.public_id))


def toggle(school, profile, leads, scheduling, inventory):
    school.feature_flags = dict(leads_enabled=leads, inventory_enabled=inventory)
    school.save(update_fields=["feature_flags"])
    profile.enabled = scheduling
    profile.save(update_fields=["enabled"])
    school.refresh_from_db()
    assert school.features.leads_enabled is leads
    assert ("inventory" in workflow_policy(school)["optional_features"]) is inventory


def test_fresh_payments_under_every_combination(studio, client, settings, mailoutbox):
    actor, school, api = studio
    client.force_login(actor)
    profile = SchedulingProfile.objects.create(school=school, enabled=False)
    for index, switches in enumerate(product((False, True), repeat=3), 1):
        toggle(school, profile, *switches)
        data = payload()
        assert client.post(activity(school), data).status_code == 302
        bill = PaymentRequest.objects.get(order__source_key=data["key"])
        attempt = requests.prepare(actor, school, bill.order.public_id)
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        evidence = event(attempt)
        checkout.apply_event(evidence)
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        checkout.apply_event(evidence)
        row = client.get(detail(bill)).context["row"]
        assert row["status"] == "paid" and row["amounts"] == service.totals(bill.order)
        assert row["amounts"]["net_cents"] == 4375
        assert LedgerEntry.objects.count() == PaymentAttempt.objects.count() == index
        assert not mailoutbox and not api.mock_calls and not PaymentNotification.objects.exists()


def test_repeated_module_switches_are_independent(studio, client, settings, mailoutbox):
    actor, school, api = studio
    profile = SchedulingProfile.objects.create(school=school, enabled=True)
    scheduler = User.objects.create(username="scheduler", is_staff=True)
    SchedulingMembership.objects.create(profile=profile, user=scheduler, role="owner", all_locations=True)
    unpaid = issue(actor, school)
    settled, _ = paid(actor, school)
    partial, refund_data = paid(actor, school)
    pending, pending_data = paid(actor, school)
    client.force_login(actor)
    assert client.post(detail(partial), refund_data).status_code == 302
    refund = Refund.objects.get()
    refunds.apply_snapshot(refund, result(refund))
    assert client.post(detail(pending), pending_data).status_code == 302
    old = service.create_order(school=school, purpose="booking", source_key="legacy", total_cents=999,
                               deposit_cents=0, description="Legacy booking", account=PaymentAccount.objects.get())
    states = list(product((False, True), repeat=3))
    for leads, scheduling, inventory in states + states[::-1]:
        toggle(school, profile, leads, scheduling, inventory)
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        client.force_login(actor)
        response = client.get(activity(school))
        assert response.status_code == 200 and b"Request payment" in response.content
        assert b"Legacy booking" not in response.content
        assert response.context["outstanding"] == 50
        states_by_bill = {r["request"].pk: r["status"] for r in response.context["page"]}
        assert states_by_bill == {unpaid.pk: "outstanding", settled.pk: "paid",
                                  partial.pk: "partially_refunded", pending.pk: "refund_pending"}
        assert client.get(detail(partial)).context["row"]["amounts"]["net_cents"] == 3766
        client.force_login(scheduler)
        scheduling_page = client.get(activity(school))
        assert scheduling_page.status_code == (200 if scheduling else 404)
        if scheduling:
            assert b'id="booking-nav"' in scheduling_page.content
            assert b'aria-current="page">Payments' in scheduling_page.content
        if not scheduling:
            assert client.post(detail(unpaid), {"action": "cancel"}).status_code == 404
            assert client.post(activity(school), payload()).status_code == 404
        client.force_login(actor)
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        assert b"Request payment" not in client.get(activity(school)).content
        assert client.post(activity(school), payload()).status_code == 403
        assert client.get(detail(partial)).status_code == 200
        with pytest.raises(ValidationError):
            requests.prepare(actor, school, unpaid.order.public_id)
        settings.PAYMENT_REQUEST_FIXTURES = {}
        assert client.get(activity(school)).status_code == 404
        assert client.post(detail(unpaid), {"action": "cancel"}).status_code == 404
        assert service.totals(old)["outstanding_cents"] == 999
        assert PaymentAttempt.objects.count() == 3 and LedgerEntry.objects.count() == 4
        assert PaymentRequest.objects.count() == 4 and not PaymentRequest.objects.filter(canceled_at__isnull=False).exists()
        assert Refund.objects.count() == 2 and Refund.objects.filter(state="queued").count() == 1
        assert not PaymentNotification.objects.exists() and not mailoutbox and not api.mock_calls


@pytest.mark.django_db(transaction=True)
def test_direct_collection_blocked_even_after_attempt_prepared(studio, settings):
    actor, school, api = studio
    bill = issue(actor, school)
    attempt = requests.prepare(actor, school, bill.order.public_id)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    with pytest.raises(ValidationError):
        issue(actor, school)
    for operation in (requests.prepare, requests.open_checkout):
        with pytest.raises(ValidationError):
            operation(actor, school, bill.order.public_id)
    with pytest.raises(ValidationError):
        checkout.open_checkout(attempt)
    assert not api.mock_calls and PaymentOrder.objects.count() == PaymentAttempt.objects.count() == 1


def test_unconfigured_school_header_and_direct_access(studio, client, settings, monkeypatch):
    actor, school, _ = studio
    client.force_login(actor)
    for value in ({}, {school.pk: True}, {school.pk: False}, {}):
        settings.PAYMENT_REQUEST_FIXTURES = value
        page = client.get(reverse("school_dashboard", args=[school.slug]))
        assert page.status_code == 200
        assert (activity(school).encode() in page.content) == bool(value)
        assert client.get(activity(school)).status_code == (200 if value else 404)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings")
    assert client.get(activity(school)).status_code == 404
    assert client.post(activity(school), payload()).status_code == 404


def test_unconfigured_payment_recovery_leaves_requests_untouched(studio, settings):
    actor, school, api = studio
    attempt = requests.prepare(actor, school, issue(actor, school).order.public_id)
    settings.PAYMENT_REQUEST_FIXTURES = {}
    call_command("reconcile_booking_payments")
    attempt.refresh_from_db()
    assert not attempt.checked_at and not api.mock_calls


def test_booking_shell_does_not_apply_or_change_location(studio, client):
    _, school, _ = studio
    profile = SchedulingProfile.objects.create(school=school, enabled=True)
    first, second = [Location.objects.create(profile=profile, name=name) for name in ("East", "West")]
    manager = User.objects.create(username="studio_manager")
    SchedulingMembership.objects.create(profile=profile, user=manager, role="owner", all_locations=True)
    client.force_login(manager)
    session = client.session
    key = f"booking_location:{profile.pk}"
    session[key] = str(first.pk)
    session.save()
    page = client.get(activity(school), {"location": second.pk})
    assert page.status_code == 200 and b'id="booking-nav"' in page.content
    assert b'id="dashboard-location-filter"' not in page.content
    assert client.session[key] == str(first.pk)


def test_paused_collection_accepts_settlement_and_servicing_not_new_charges(studio, client, settings):
    actor, school, _ = studio
    client.force_login(actor)
    bill = issue(actor, school)
    unpaid = issue(actor, school)
    attempt = requests.prepare(actor, school, bill.order.public_id)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    checkout.apply_event(event(attempt))
    payload = dict(action="refund", key=str(uuid4()), amount="50", attempt_id=str(attempt.public_id),
                   expected_net_cents=5000, return_excess="no")
    for _ in range(2):
        assert client.post(detail(unpaid), {"action": "cancel", "reason": "Changed plans"}).status_code == 302
        assert client.post(detail(bill), payload).status_code == 302
    assert PaymentRequest.objects.get(pk=unpaid.pk).cancellation_reason == "Changed plans"
    refund = Refund.objects.get()
    refunds.apply_snapshot(refund, result(refund))
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    assert client.get(detail(bill)).context["row"]["status"] == "refunded"
    assert client.get(activity(school)).context["outstanding"] == 0
    assert not PaymentNotification.objects.exists()


def test_second_refund_dialog_requires_updated_balance(studio, client):
    actor, school, _ = studio
    client.force_login(actor)
    bill, data = paid(actor, school)
    url = detail(bill)
    assert client.post(url, data).status_code == 302
    refund = Refund.objects.get()
    refunds.apply_snapshot(refund, result(refund))
    assert client.post(url, data).status_code == 302
    stale = client.post(url, {**data, "key": str(uuid4())})
    assert stale.status_code == 400 and stale.context["stale"]
    assert stale.context["form"].initial["expected_net_cents"] == 3766
    assert Refund.objects.count() == 1


def test_submission_validation_replays_and_filters(studio, client):
    actor, school, _ = studio
    client.force_login(actor)
    data = payload()
    url = activity(school)
    for changes in [dict(amount="1.001"), dict(amount="-5"), dict(key=""), dict(payer_email="bad")]:
        assert client.post(url, {**data, **changes}).status_code == 400
    assert not PaymentOrder.objects.exists()
    assert client.post(url, data).status_code == client.post(url, data).status_code == 302
    assert client.post(url, {**data, "amount": "60"}).status_code == 400
    created = PaymentRequest.objects.get()
    assert created.order.total_cents == 4375 and created.due_date == timezone.localdate()
    issue(actor, school, due_date=timezone.localdate() - timedelta(days=1))
    assert client.get(url, {"status": "attention"}).context["outstanding"] == 50
    assert client.get(url, {"search": "work", "dates": "this"}).context["page"][0]["request"] == created
    assert not client.get(url, {"dates": "last"}).context["page"]
    with CaptureQueriesContext(connection) as small:
        client.get(url)
    for _ in range(10):
        issue(actor, school)
    with CaptureQueriesContext(connection) as large:
        response = client.get(url)
    assert len(large) == len(small)
    assert response.context["page"].has_next() and response.context["outstanding"] * 100 == 59375
    assert len(client.get(url, {"page": 2}).context["page"]) == 2


def test_no_cross_tenant_or_implicit_account_activation(studio, client, settings):
    actor, school, _ = studio
    bill, data = paid(actor, school)
    other = School.objects.create(slug="second", is_demo=True)
    SchoolAdminMembership.objects.create(school=other, user=actor, role="owner")
    PaymentAccount.objects.create(school=other, reference="acct_synthetic", scope="platform_demo", enabled=True)
    client.force_login(actor)
    assert client.get(activity(other)).status_code == 404
    settings.PAYMENT_REQUEST_FIXTURES = {other.pk: True}
    assert client.get(activity(school)).status_code == 404
    assert client.post(detail(bill), data).status_code == 404
    assert not client.get(activity(other)).context["page"]
    foreign = reverse("payment_detail", args=[other.slug, bill.order.public_id])
    assert client.get(foreign).status_code == client.post(foreign, data).status_code == 403
    assert not Refund.objects.exists()
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    assert client.get(activity(other)).status_code == 404
