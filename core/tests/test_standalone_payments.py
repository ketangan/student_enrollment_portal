from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import connections, transaction
from django.utils import timezone

from core.models import AdminAuditLog, PaymentNotification, School, SchoolAdminMembership, Submission
from core.payments import checkout, refunds, requests, service
from core.payments.models import LedgerEntry, PaymentAccount, PaymentAttempt, PaymentOrder, PaymentRequest, Refund
from scheduling.models import SchedulingMembership, SchedulingProfile
from scheduling.tests.test_checkout import event_for, post_event, session_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def studio(settings, monkeypatch):
    settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = "sk_test_synthetic"
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = "acct_synthetic"
    settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = "pmc_synthetic"
    settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = "whsec_synthetic"
    settings.PAYMENT_ALERT_TEST_EVENTS = True
    stripe = MagicMock()
    monkeypatch.setattr("stripe.StripeClient", stripe)
    school = School.objects.create(slug="studio", display_name="Studio", is_demo=True)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    actor = User.objects.create(username="manager", is_staff=True)
    SchoolAdminMembership.objects.create(school=school, user=actor, role="owner")
    PaymentAccount.objects.create(school=school, reference="acct_synthetic", scope="platform_demo", enabled=True)
    return actor, school, stripe.return_value.v1


def issue(actor, school, **overrides):
    data = dict(key=uuid4(), payer_name="Payer", payer_email="payer@example.test",
                student_name="Student", description="Belt test", amount_cents=5000)
    return requests.create(actor, school, **{**data, **overrides})


def event(attempt, expired=False):
    data = event_for(attempt, expired=expired)
    del data["account"]
    data["data"]["object"]["metadata"]["purpose"] = "payment_request"
    return data


def result(refund, status="succeeded"):
    return dict(id="re_" + refund.public_id.hex, status=status, currency="usd", livemode=False,
                payment_intent=refund.attempt.provider_intent, amount=refund.amount_cents,
                metadata={"payment_refund": str(refund.public_id),
                          "payment_order": str(refund.attempt.order.public_id)})


@pytest.mark.django_db(transaction=True)
def test_request_checkout_signed_settlement_and_two_refunds(studio, client, settings, mailoutbox):
    actor, school, api = studio
    key = uuid4()
    bill = issue(actor, school, key=key)
    public_id = bill.order.public_id
    assert issue(actor, school, key=key) == bill
    for change in (dict(student_name="Sibling"), dict(amount_cents=9000), dict(payer_email="other@example.test")):
        with pytest.raises(ValidationError):
            issue(actor, school, key=key, **change)
    assert issue(actor, school, student_name="Sibling").pk != bill.pk
    assert not Submission.objects.exists() and not SchedulingProfile.objects.exists()
    assert requests.history(actor, school, public_id)["status"] == "outstanding"
    attempt = requests.prepare(actor, school, public_id)
    session = session_for(attempt)
    session["metadata"]["purpose"] = "payment_request"
    def committed():
        try:
            return PaymentAttempt.objects.get(pk=attempt.pk).submitted_at
        finally:
            connections.close_all()

    def provider(**kwargs):
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(committed).result(timeout=10) is not None
        return session

    api.checkout.sessions.create.side_effect = provider
    with transaction.atomic(), pytest.raises(ValidationError, match="Commit"):
        requests.open_checkout(actor, school, public_id)
    api.checkout.sessions.create.assert_not_called()
    assert requests.open_checkout(actor, school, public_id) == session["url"]
    assert requests.open_checkout(actor, school, public_id) == session["url"]
    api.checkout.sessions.create.assert_called_once()
    params = api.checkout.sessions.create.call_args.kwargs["params"]
    assert params["metadata"] == session["metadata"]
    assert params["payment_method_types"] == ["card"]
    assert "payment_method_configuration" not in params
    assert params["line_items"][0]["price_data"]["unit_amount"] == 5000
    assert requests.history(actor, school, public_id)["status"] == "processing"
    payload = event(attempt)
    assert post_event(client, settings, payload, secret="whsec_wrong").status_code == 400
    assert not LedgerEntry.objects.exists()
    for _ in range(2):
        assert post_event(client, settings, payload).status_code == 200
    assert requests.history(actor, school, public_id)["status"] == "paid"
    assert bill.order.entries.count() == 1

    for amount, remaining in [(1500, 3500), (3500, 0)]:
        args = dict(key=uuid4(), amount_cents=amount, attempt_id=attempt.public_id)
        refund = requests.approve_refund(actor, school, public_id, **args)
        assert requests.approve_refund(actor, school, public_id, **args) == refund
        api.refunds.create.return_value = result(refund)
        assert refunds.process(refund)
        refunds.apply_snapshot(refund, result(refund))
        history = requests.history(actor, school, public_id)
        assert history["status"] == ("partially_refunded" if remaining else "refunded")
        assert history["amounts"]["net_cents"] == history["amounts"]["total_cents"] == remaining
        assert history["amounts"]["outstanding_cents"] == 0
        assert history["amounts"]["paid_cents"] == history["request"].order.total_cents == 5000
        for action in (requests.prepare, requests.cancel):
            with pytest.raises(ValidationError):
                action(actor, school, public_id)
    assert len(history["entries"]) == 3 and len(history["refunds"]) == 2
    assert api.refunds.create.call_count == 2
    logs = AdminAuditLog.objects.filter(model_label=bill._meta.label_lower, object_id=str(bill.pk))
    assert logs.count() == 3 and "payer@example.test" not in str(list(logs.values()))
    assert not PaymentNotification.objects.exists() and not mailoutbox


@pytest.mark.parametrize("values", [
    {"amount_cents": 49}, {"amount_cents": 50.0}, {"amount_cents": True}, {"amount_cents": 100000000},
    {"student_name": " "}, {"payer_name": ""}, {"payer_email": "invalid"}, {"description": " "}, {"key": None},
])
def test_invalid_request_leaves_no_order(studio, values):
    with pytest.raises(ValidationError):
        issue(*studio[:2], **values)
    assert not PaymentOrder.objects.exists()


@pytest.mark.parametrize("role", ["viewer", "editor", "inactive", "other_school", "superuser", "restricted"])
def test_actions_require_full_school_authority(studio, role):
    actor, school, _ = studio
    public_id = issue(actor, school).order.public_id
    member = SchoolAdminMembership.objects.get(user=actor)
    if role == "other_school":
        other = School.objects.create(slug="other", is_demo=True)
        member.school = other
    elif role == "superuser":
        actor.is_superuser = True
        actor.save()
    elif role == "restricted":
        member.is_active = False
        SchedulingMembership.objects.create(user=actor, role="owner", all_locations=False,
            profile=SchedulingProfile.objects.create(school=school, enabled=True))
    elif role == "inactive":
        member.is_active = False
    else:
        member.role = role
    member.save()
    with pytest.raises(PermissionDenied):
        issue(actor, school)
    for action in (requests.prepare, requests.open_checkout, requests.history, requests.cancel):
        with pytest.raises(PermissionDenied):
            action(actor, school, public_id)
    with pytest.raises(PermissionDenied):
        requests.approve_refund(actor, school, public_id, attempt_id=uuid4(), key=uuid4(), amount_cents=50)
    if role == "other_school":
        with pytest.raises(PermissionDenied):
            requests.history(actor, other, public_id)
    assert not PaymentAttempt.objects.exists()


def test_scheduling_owner_requires_independent_servicing_owner(studio):
    actor, school, _ = studio
    SchoolAdminMembership.objects.filter(school=school).delete()
    SchedulingMembership.objects.create(user=actor, role="owner", all_locations=True,
        profile=SchedulingProfile.objects.create(school=school, enabled=True))
    with pytest.raises(ValidationError):
        issue(actor, school)
    SchoolAdminMembership.objects.create(school=school, role="owner",
                                         user=User.objects.create(username="independent", is_staff=True))
    assert issue(actor, school).created_by == actor


@pytest.mark.parametrize("boundary", ["production", "not_demo", "missing_webhook", "disabled", "live_square"])
def test_sandbox_boundary(studio, settings, boundary):
    actor, school, _ = studio
    if boundary == "production":
        settings.PORTAL_DEPLOYMENT_ENV = "production"
    elif boundary == "not_demo":
        School.objects.filter(pk=school.pk).update(is_demo=False)
    elif boundary == "missing_webhook":
        settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = ""
    elif boundary == "disabled":
        PaymentAccount.objects.update(enabled=False)
    else:
        PaymentAccount.objects.update(environment="live", provider="square", scope="connected", location_reference="loc")
    with pytest.raises((ValidationError, PermissionDenied)):
        issue(actor, school)
    assert not PaymentOrder.objects.exists()


def test_cancel_after_verified_expiry_and_late_evidence(studio):
    actor, school, _ = studio
    public_id = issue(actor, school).order.public_id
    attempt = requests.prepare(actor, school, public_id)
    with pytest.raises(ValidationError):
        requests.cancel(actor, school, public_id)
    checkout.apply_event(event(attempt, expired=True))
    canceled = requests.cancel(actor, school, public_id)
    assert requests.cancel(actor, school, public_id).canceled_at == canceled.canceled_at
    assert requests.history(actor, school, public_id)["status"] == "canceled"
    assert service.totals(canceled.order)["outstanding_cents"] == 0
    with pytest.raises(ValidationError):
        requests.prepare(actor, school, public_id)
    checkout.apply_event(event(attempt))
    assert requests.history(actor, school, public_id)["status"] == "needs_review"
    assert canceled.order.entries.get().amount_cents == 5000 and not Refund.objects.exists()
    refund = requests.approve_refund(actor, school, public_id, attempt_id=attempt.public_id,
                                     amount_cents=5000, key=uuid4(), return_excess=True)
    refunds.apply_snapshot(refund, result(refund))
    assert requests.history(actor, school, public_id)["status"] == "refunded"
    with pytest.raises(ValidationError):
        requests.prepare(actor, school, public_id)


def test_late_duplicate_requires_explicit_excess_return_without_discount(studio):
    actor, school, _ = studio
    order = issue(actor, school).order
    first = requests.prepare(actor, school, order.public_id)
    checkout.apply_event(event(first, expired=True))
    second = requests.prepare(actor, school, order.public_id)
    checkout.apply_event(event(second))
    checkout.apply_event(event(first))
    history = requests.history(actor, school, order.public_id)
    assert history["status"] == "needs_review" and history["excess_cents"] == 5000
    assert history["amounts"] == service.totals(order)
    assert len(history["entries"]) == 2 and not Refund.objects.exists()
    args = dict(key=uuid4(), amount_cents=5000, attempt_id=first.public_id)
    with pytest.raises(ValidationError, match="excess"):
        requests.approve_refund(actor, school, order.public_id, **args)
    refund = requests.approve_refund(actor, school, order.public_id, return_excess=True, **args)
    refunds.apply_snapshot(refund, result(refund))
    assert requests.approve_refund(actor, school, order.public_id, return_excess=True, **args) == refund
    history = requests.history(actor, school, order.public_id)
    assert history["status"] == "paid" and history["excess_cents"] == 0
    assert history["amounts"] == service.totals(order)
    with pytest.raises(ValidationError, match="lower the bill"):
        requests.approve_refund(actor, school, order.public_id, return_excess=True,
                                amount_cents=5000, key=uuid4(), attempt_id=second.public_id)
    assert history["amounts"]["total_cents"] == history["amounts"]["net_cents"] == 5000
    refund = requests.approve_refund(actor, school, order.public_id, key=uuid4(),
                                     amount_cents=5000, attempt_id=second.public_id)
    refunds.apply_snapshot(refund, result(refund))
    assert service.totals(order)["total_cents"] == service.totals(order)["outstanding_cents"] == 0


@pytest.fixture
def recovery_studio(studio, settings):
    _, _, api = studio
    settings.PAYMENTS_SANDBOX_TRANSPORT = lambda *args: None
    api.accounts.retrieve_current.return_value = {"object": "account", "id": "acct_synthetic"}
    return studio


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("submitted", [False, True])
def test_only_never_submitted_attempt_can_expire_locally(recovery_studio, submitted):
    actor, school, api = recovery_studio
    public_id = issue(actor, school).order.public_id
    attempt = requests.prepare(actor, school, public_id)
    if submitted:
        api.checkout.sessions.create.side_effect = TimeoutError
        with pytest.raises(ValidationError):
            requests.open_checkout(actor, school, public_id)
        api.checkout.sessions.list.return_value = {"data": []}
    PaymentAttempt.objects.filter(pk=attempt.pk).update(expires_at=timezone.now(), recovery_failures=5)
    call_command("reconcile_booking_payments")
    attempt.refresh_from_db()
    assert not attempt.checked_at
    call_command("reconcile_customer_payments")
    if submitted:
        assert requests.history(actor, school, public_id)["status"] == "needs_review"
        with pytest.raises(ValidationError):
            requests.cancel(actor, school, public_id)
    else:
        api.checkout.sessions.list.assert_not_called()
        assert requests.cancel(actor, school, public_id).canceled_at


def test_invalid_payment_evidence_and_failed_intent_are_not_receipts(studio, client, settings):
    actor, school, _ = studio
    public_id = issue(actor, school).order.public_id
    attempt = requests.prepare(actor, school, public_id)
    for changes in ({"amount_total": 1}, {"livemode": True}, {"currency": "eur"}):
        payload = event(attempt)
        payload["data"]["object"].update(changes)
        assert post_event(client, settings, payload).status_code == 400
    payload = event(attempt)
    payload["account"] = "acct_other"
    assert post_event(client, settings, payload).status_code == 400
    payload = event(attempt)
    payload["type"] = "payment_intent.payment_failed"
    payload["created"] = int(timezone.now().timestamp())
    payload["data"]["object"].update(amount=5000, id="pi_failed")
    assert post_event(client, settings, payload).status_code == 200
    assert not PaymentNotification.objects.exists() and not LedgerEntry.objects.exists()
    assert requests.prepare(actor, school, public_id) == attempt


def test_disallow_refund_of_different_bill_or_changed_refund(studio):
    actor, school, _ = studio
    first = issue(actor, school).order
    second = issue(actor, school).order
    attempt = requests.prepare(actor, school, first.public_id)
    checkout.apply_event(event(attempt))
    args = dict(key=uuid4(), amount_cents=1000, attempt_id=attempt.public_id)
    with pytest.raises(ValidationError):
        requests.approve_refund(actor, school, second.public_id, **args)
    refund = requests.approve_refund(actor, school, first.public_id, **args)
    with pytest.raises(ValidationError):
        requests.approve_refund(actor, school, first.public_id, **{**args, "amount_cents": 2500})
    with pytest.raises(ValidationError):
        refunds.apply_snapshot(refund, {**result(refund), "amount": 2500})
    assert first.entries.count() == 1
    with pytest.raises(ValidationError):
        refunds.approve(attempt, actor=actor, key=uuid4(), amount_cents=50, reason="No reduction")


def test_recovery_never_processes_requests_on_production(studio, settings):
    actor, school, api = studio
    order = issue(actor, school).order
    attempt = requests.prepare(actor, school, order.public_id)
    settings.PORTAL_DEPLOYMENT_ENV = "production"
    call_command("reconcile_booking_payments")
    attempt.refresh_from_db()
    assert not attempt.checked_at and not api.mock_calls
    with pytest.raises(ValidationError):
        checkout.apply_event(event(attempt))
    assert not LedgerEntry.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_recovery_after_uncertain_creation_and_pending_refund(recovery_studio):
    actor, school, api = recovery_studio
    public_id = issue(actor, school).order.public_id
    attempt = requests.prepare(actor, school, public_id)
    api.checkout.sessions.create.side_effect = TimeoutError
    with pytest.raises(ValidationError):
        checkout.open_checkout(attempt)
    with pytest.raises(ValidationError):
        requests.cancel(actor, school, public_id)
    assert requests.prepare(actor, school, public_id) == attempt
    api.checkout.sessions.list.return_value = {"data": [event(attempt)["data"]["object"]]}
    PaymentAccount.objects.update(enabled=False)
    call_command("reconcile_customer_payments")
    assert requests.history(actor, school, public_id)["status"] == "paid"
    args = dict(attempt_id=attempt.public_id, amount_cents=5000)
    refund = requests.approve_refund(actor, school, public_id, key=uuid4(), **args)
    api.refunds.create.return_value = result(refund, "pending")
    call_command("reconcile_booking_payments")
    api.refunds.create.assert_not_called()
    call_command("reconcile_customer_payments")
    assert requests.history(actor, school, public_id)["status"] == "refund_pending"
    Refund.objects.filter(pk=refund.pk).update(recovery_failures=6)
    assert requests.history(actor, school, public_id)["status"] == "needs_review"
    assert service.totals(attempt.order)["total_cents"] == 5000
    with pytest.raises(ValidationError):
        requests.approve_refund(actor, school, public_id, key=uuid4(), **args)
    refunds.apply_snapshot(refund, result(refund, "failed"))
    assert requests.history(actor, school, public_id)["status"] == "refund_failed"
    assert service.totals(attempt.order)["net_cents"] == 5000
    assert service.totals(attempt.order)["total_cents"] == 5000
    assert requests.approve_refund(actor, school, public_id, key=uuid4(), **args) != refund


@pytest.mark.django_db(transaction=True)
def test_concurrent_request_checkout_event_and_refund(studio):
    actor, school, _ = studio
    key = uuid4()
    barrier = Barrier(2, timeout=10)

    def run():
        try:
            barrier.wait()
            bill = issue(actor, school, key=key)
            barrier.wait()
            attempt = requests.prepare(actor, school, bill.order.public_id)
            barrier.wait()
            checkout.apply_event(event(attempt))
            barrier.wait()
            try:
                requests.approve_refund(actor, school, bill.order.public_id, key=uuid4(),
                                        attempt_id=attempt.public_id, amount_cents=4000)
            except ValidationError as exc:
                assert "in progress" in str(exc)
                return False
            return True
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: run(), range(2))) == [False, True]
    assert PaymentRequest.objects.count() == PaymentAttempt.objects.count() == 1
    assert LedgerEntry.objects.count() == Refund.objects.count() == 1
