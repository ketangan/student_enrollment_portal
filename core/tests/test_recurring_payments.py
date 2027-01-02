from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import product
from threading import Barrier
from uuid import uuid4

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.utils import timezone

from core.models import AdminAuditLog, PaymentNotification, School, SchoolAdminMembership, Submission
from core.payments import checkout, notifications, recurring as billing, refunds, requests, service
from core.payments.models import (
    LedgerEntry, PaymentAccount, PaymentAttempt, PaymentOrder, RecurringAgreement,
    RecurringAuthorization, RecurringCustomer, RecurringInvoice, RecurringReview, Refund,
)
from scheduling.models import SchedulingMembership, SchedulingProfile
from .test_payment_workspace import toggle
from .test_standalone_payments import issue, result, studio

pytestmark = pytest.mark.django_db


def data():
    return dict(key=uuid4(), member_key=uuid4(), service_key=uuid4(), student_name="Student",
                description="Monthly lessons", amount_cents=5000, first_charge=timezone.now().date())


def setup(actor, school, **changes):
    agreement = billing.offer(actor, school, **{**data(), **changes})
    return billing.prepare_setup(actor, school, agreement.public_id)


def evidence(agreement):
    binding = billing.Subscription(agreement.public_id, agreement.merchant_reference,
                                   "cus_" + uuid4().hex, "sub_" + uuid4().hex, False)
    proof = billing.CustomerProof(agreement.school_id, binding.merchant, agreement.setup_key,
                                  binding.customer, uuid4(), False)
    return dict(binding=binding, proof=proof, provider_setup="cs_" + uuid4().hex,
                accepted_at=timezone.now(), accepted_terms=agreement.terms, consent=True, status="active",
                amount_cents=5000, currency="usd", interval="month", first_charge=agreement.first_charge)


def activate(actor, school):
    proof = evidence(setup(actor, school))
    billing.confirm_setup(school, **proof)
    return proof["binding"]


def charge(binding, **changes):
    start = timezone.now().date()
    return replace(billing.InvoiceSnapshot(
        binding, "in_" + uuid4().hex, start, billing._next(start, start),
        5000, "usd", "paid", timezone.now(), 5000, "pi_" + uuid4().hex,
    ), **changes)


def failed(snapshot):
    return replace(snapshot, status="failed", paid_cents=0, intent="")


def test_no_enrollment_or_scheduling_required_and_terms_are_frozen(studio):
    actor, school, api = studio
    fields = data()
    offer = billing.offer(actor, school, **fields)
    assert offer.status == "pending" and "USD 50.00 monthly" in offer.terms
    assert billing.offer(actor, school, **fields) == offer
    for change in (dict(amount_cents=5200), dict(key=uuid4()), dict(student_name="Renamed"),
                   dict(first_charge=fields["first_charge"] + timedelta(days=1))):
        with pytest.raises(ValidationError):
            billing.offer(actor, school, **{**fields, **change})
    prepared = billing.prepare_setup(actor, school, offer.public_id)
    assert billing.prepare_setup(actor, school, offer.public_id).setup_key == prepared.setup_key
    proof = evidence(prepared)
    with pytest.raises(ValidationError):
        billing.record_invoice(school, charge(proof["binding"]))
    auth = billing.confirm_setup(school, **proof)
    assert auth == billing.confirm_setup(school, **proof)
    assert auth.terms == offer.terms and not billing.reviews(actor, school).exists()
    assert RecurringAgreement.objects.get().status == "active"
    assert not Submission.objects.exists() and not SchedulingProfile.objects.exists()
    assert not PaymentOrder.objects.exists() and not api.mock_calls
    assert not issue(actor, school).associations.exists()


@pytest.mark.parametrize("change", [
    {"amount_cents": True}, {"amount_cents": 49}, {"amount_cents": 100000000},
    {"student_name": " "}, {"description": ""}, {"member_key": None}, {"service_key": None},
    {"first_charge": date(1999, 1, 1)},
])
def test_invalid_offer(studio, change):
    with pytest.raises(ValidationError):
        setup(*studio[:2], **change)
    assert not RecurringAgreement.objects.exists()


def test_activation_requires_matching_independent_evidence(studio):
    actor, school, _ = studio
    offer = setup(actor, school)
    proof = evidence(offer)
    for field, value in (("consent", False), ("consent", 1),
                         ("accepted_terms", "other"), ("amount_cents", 5100), ("currency", "cad"),
                         ("interval", "week"), ("first_charge", date(2040, 1, 1)),
                         ("accepted_at", offer.setup_at - timedelta(seconds=1)),
                         ("accepted_at", timezone.now() + timedelta(days=1)), ("provider_setup", "pi_bad")):
        with pytest.raises(ValidationError):
            billing.confirm_setup(school, **{**proof, field: value})
    for field, value in (("customer", "cus_other"), ("merchant", "acct_other"), ("school_id", -1),
                         ("livemode", True), ("setup_key", uuid4()), ("payer_key", None)):
        with pytest.raises(ValidationError):
            billing.confirm_setup(school, **dict(proof, proof=replace(proof["proof"], **{field: value})))
    assert not RecurringAuthorization.objects.exists() and not RecurringCustomer.objects.exists()
    billing.confirm_setup(school, **proof)
    assert billing.confirm_setup(school, **dict(proof, status="past_due")) == RecurringAuthorization.objects.get()
    with pytest.raises(ValidationError):
        billing.confirm_setup(school, **dict(proof, provider_setup="cs_other"))


def test_switches_repeat_without_losing_provider_obligations(studio, settings, mailoutbox):
    actor, school, api = studio
    profile = SchedulingProfile.objects.create(school=school, enabled=True)
    for leads, scheduling, inventory, email in product([False, True], repeat=4):
        toggle(school, profile, leads, scheduling, inventory)
        school.feature_flags["email_notifications_enabled"] = email
        school.save(update_fields=["feature_flags"])
        school.refresh_from_db()
        assert school.features.email_notifications_enabled is email
        offer = setup(actor, school)
        proof = evidence(offer)
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
        with pytest.raises(PermissionDenied):
            billing.offer(actor, school, **data())
        with pytest.raises(PermissionDenied):
            billing.prepare_setup(actor, school, offer.public_id)
        auth = billing.confirm_setup(school, **proof)
        assert billing.reviews(actor, school).get(agreement=offer).reason == "activation_during_pause"
        assert billing.renewal_counts(actor, school) == {"confirmed": 1, "uncertain": 0}
        payment = charge(proof["binding"])
        invoice = billing.record_invoice(school, failed(payment))
        assert invoice.status == "failed" and service.totals(invoice.order)["outstanding_cents"] == 5000
        toggle(school, profile, not leads, not scheduling, not inventory)
        assert billing.request_cancel(actor, school, offer.public_id, mode="immediate").status == "cancel_pending"
        assert billing.renewal_counts(actor, school)["confirmed"] == 1
        ended = timezone.now()
        assert billing.confirm_cancellation(school, proof["binding"], status="ended", effective_at=ended).status == "ended"
        assert billing.renewal_counts(actor, school) == {"confirmed": 0, "uncertain": 0}
        assert billing.record_invoice(school, replace(payment, occurred_at=timezone.now())).status == "paid"
        assert billing.history(actor, school, offer.public_id).get() == invoice
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        assert billing.confirm_setup(school, **proof) == auth
        assert billing.reviews(actor, school).filter(agreement=offer).count() == 1
        assert billing.renewal_counts(actor, school)["confirmed"] == 0
        with pytest.raises(ValidationError):
            billing.prepare_setup(actor, school, offer.public_id)
    assert LedgerEntry.objects.count() == PaymentOrder.objects.count() == 16
    assert not mailoutbox and not api.mock_calls and not PaymentNotification.objects.exists()
    school.refresh_from_db()
    assert not school.stripe_subscription_id


def test_paused_refunds_and_missing_fixture_reconciliation(studio, settings, mailoutbox):
    actor, school, api = studio
    binding = activate(actor, school)
    payment = charge(binding)
    PaymentAccount.objects.update(enabled=False)
    with pytest.raises(PermissionDenied):
        setup(actor, school)
    settings.PAYMENT_REQUEST_FIXTURES = {}
    with pytest.raises(PermissionDenied):
        billing.history(actor, school, binding.agreement_id)
    invoice = billing.record_invoice(school, payment)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    fields = dict(invoice_id=invoice.public_id, key=uuid4(), amount_cents=1000, expected_net_cents=5000)
    refund = billing.approve_refund(actor, school, binding.agreement_id, **fields)
    assert billing.approve_refund(actor, school, binding.agreement_id, **fields) == refund
    with pytest.raises(ValidationError):
        billing.approve_refund(actor, school, binding.agreement_id, **dict(fields, key=uuid4()))
    assert refund.state == "queued" and not refund.entry_id
    assert not refunds.process(refund)
    assert not api.mock_calls
    settings.PAYMENT_REQUEST_FIXTURES = {}
    for _ in range(2):
        refunds.apply_snapshot(refund, result(refund))
    amounts = service.totals(invoice.order)
    assert amounts["refunded_cents"] == 1000 and amounts["net_cents"] == 4000
    assert amounts["outstanding_cents"] == 0 and not mailoutbox
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
    for changed in (dict(key=uuid4()), dict(key=uuid4(), expected_net_cents=4000, amount_cents=4001)):
        with pytest.raises(ValidationError):
            billing.approve_refund(actor, school, binding.agreement_id, **{**fields, **changed})
    assert Refund.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_competing_refunds_cannot_exceed_verified_money(studio, settings):
    actor, school, _ = studio
    binding = activate(actor, school)
    invoice = billing.record_invoice(school, charge(binding))
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    barrier = Barrier(2)

    def approve():
        try:
            barrier.wait(timeout=10)
            billing.approve_refund(actor, school, binding.agreement_id, invoice_id=invoice.public_id,
                                   key=uuid4(), amount_cents=3000, expected_net_cents=5000)
            return True
        except ValidationError as exc:
            assert "in progress" in str(exc)
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        contenders = [pool.submit(approve) for _ in range(2)]
        assert sorted(job.result(timeout=15) for job in contenders) == [False, True]
    refund = Refund.objects.get()
    assert refund.state == "queued" and refund.amount_cents == 3000
    assert service.totals(invoice.order)["net_cents"] == 5000
    assert AdminAuditLog.objects.filter(extra__name="recurring_refund_approved").count() == 1


def test_same_monthly_agreement_across_all_module_and_collection_states(studio, settings, mailoutbox, monkeypatch):
    actor, school, api = studio
    profile = SchedulingProfile.objects.create(school=school, enabled=False)
    now = datetime(2028, 1, 15, 14, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    binding = activate(actor, school)
    original = RecurringAuthorization.objects.get()
    switches = list(product([False, True], repeat=3))
    for index, flags in enumerate(switches + switches[::-1]):
        toggle(school, profile, *flags)
        now = datetime(2028 + index // 12, index % 12 + 1, 15, 14, tzinfo=UTC)
        paid = charge(binding)
        for enabled in (False, True, False, True):
            settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
            assert billing.record_invoice(school, paid).status == "paid"
            assert billing.renewal_counts(actor, school) == {"confirmed": 1, "uncertain": 0}
            assert billing.history(actor, school, binding.agreement_id).count() == index + 1
    assert RecurringAuthorization.objects.get().terms == original.terms
    assert not RecurringReview.objects.exists()
    assert LedgerEntry.objects.count() == PaymentOrder.objects.count() == 16
    assert not api.mock_calls and not mailoutbox


@pytest.mark.parametrize("boundary", ["production", "not_demo", "missing_webhook", "disabled", "live_square",
                                      "superuser", "editor", "viewer", "missing_fixture", "non_boolean"])
def test_unavailable_or_unauthorized_cannot_start(studio, settings, boundary):
    actor, school, _ = studio
    pending = billing.offer(actor, school, **data())
    if boundary == "production":
        settings.PORTAL_DEPLOYMENT_ENV = "production"
    elif boundary == "not_demo":
        School.objects.filter(pk=school.pk).update(is_demo=False)
    elif boundary == "missing_webhook":
        settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = ""
    elif boundary == "disabled":
        PaymentAccount.objects.update(enabled=False)
    elif boundary == "live_square":
        PaymentAccount.objects.update(environment="live", provider="square", scope="connected", location_reference="loc")
    elif boundary == "superuser":
        actor.is_superuser = True
    elif boundary in ("editor", "viewer"):
        SchoolAdminMembership.objects.update(role=boundary)
    else:
        settings.PAYMENT_REQUEST_FIXTURES = {} if boundary == "missing_fixture" else {school.pk: 1}
    error = ValidationError if boundary == "production" else PermissionDenied
    message = "different portal environment" if boundary == "production" else None
    with pytest.raises(error, match=message):
        billing.offer(actor, school, **data())
    if boundary == "live_square":
        error, message = ValidationError, "recurring account binding changed"
    with pytest.raises(error, match=message):
        billing.prepare_setup(actor, school, pending.public_id)
    assert RecurringAgreement.objects.count() == 1
    assert not RecurringAgreement.objects.get().setup_key
    assert not PaymentOrder.objects.exists()


def test_unexpected_activation_never_hides_money_or_allows_automatic_activation(studio):
    actor, school, _ = studio
    offer = setup(actor, school)
    proof = evidence(offer)
    binding = proof["binding"]
    review = billing.confirm_setup(school, **dict(proof, status="past_due"))
    assert review.reason == "unexpected_activation"
    assert billing.confirm_setup(school, **proof) == review
    billing.acknowledge(actor, school, review.pk)
    assert billing.renewal_counts(actor, school) == {"confirmed": 0, "uncertain": 1}
    with pytest.raises(ValidationError):
        billing.prepare_setup(actor, school, offer.public_id)
    for wrong in (replace(binding, customer="cus_other"), replace(binding, subscription="sub_other"),
                  replace(binding, merchant="acct_other"), replace(binding, livemode=True)):
        with pytest.raises(ValidationError):
            billing.record_invoice(school, charge(wrong))
    paid = charge(binding)
    receipt = billing.record_invoice(school, paid)
    assert receipt.reason == "unconfirmed_invoice" and receipt.reported_cents == 5000
    assert billing.record_invoice(school, paid) == receipt
    assert billing.confirm_cancellation(school, binding, status="ended", effective_at=timezone.now()).reason == "unconfirmed_ended"
    assert billing.reviews(actor, school).count() == 3
    assert not RecurringAuthorization.objects.exists() and not LedgerEntry.objects.exists()
    assert not PaymentOrder.objects.exists()


def test_close_unissued_offer_or_confirm_expiry_before_replacement(studio):
    actor, school, _ = studio
    values = data()
    offer = billing.offer(actor, school, **values)
    for _ in range(2):
        assert billing.request_cancel(actor, school, offer.public_id).status == "ended"
    offer = setup(actor, school, **dict(values, key=uuid4()))
    with pytest.raises(ValidationError):
        billing.request_cancel(actor, school, offer.public_id)
    fields = dict(merchant=offer.merchant_reference, setup_key=offer.setup_key, livemode=False, status="expired")
    for changes in (dict(setup_key=uuid4()), dict(livemode=True), dict(status="open"), dict(merchant="acct_other")):
        with pytest.raises(ValidationError):
            billing.confirm_setup_expired(school, offer.public_id, **{**fields, **changes})
    assert billing.confirm_setup_expired(school, offer.public_id, **fields).status == "ended"
    replacement = setup(actor, school, **dict(values, key=uuid4()))
    billing.confirm_setup(school, **evidence(replacement))
    with pytest.raises(ValidationError):
        billing.confirm_setup_expired(school, replacement.public_id, **dict(fields, setup_key=replacement.setup_key))


def test_inactive_school_prevents_staff_access_not_reconciliation(studio):
    actor, school, _ = studio
    binding = activate(actor, school)
    School.objects.filter(pk=school.pk).update(is_active=False)
    with pytest.raises(PermissionDenied):
        billing.history(actor, school, binding.agreement_id)
    with pytest.raises(PermissionDenied):
        billing.request_cancel(actor, school, binding.agreement_id)
    assert billing.record_invoice(school, charge(binding)).status == "paid"
    assert billing.confirm_cancellation(school, binding, status="ended", effective_at=timezone.now()).status == "ended"


def test_duplicate_money_and_reversal_remain_visible_after_acknowledgement(studio):
    actor, school, _ = studio
    payment = charge(activate(actor, school))
    invoice = billing.record_invoice(school, payment)
    for fact, reason in ((replace(payment, intent="pi_second"), "second_payment"),
                         (replace(payment, status="reversed", paid_cents=-5000), "reversed"),
                         (replace(payment, status="void", paid_cents=0), "void"),
                         (replace(payment, status="uncollectible", paid_cents=0), "uncollectible"),
                         (replace(payment, paid_cents=4800), "unsupported_invoice")):
        review = billing.record_invoice(school, fact)
        assert (review.reason, review.reported_cents, review.currency) == (reason, fact.paid_cents, "usd")
        assert review.intent == fact.intent and review.reference == payment.invoice
        billing.acknowledge(actor, school, review.pk)
        assert billing.record_invoice(school, fact).acknowledged_by == actor
    assert billing.reviews(actor, school).count() == 5
    assert service.totals(invoice.order)["net_cents"] == 5000
    assert LedgerEntry.objects.count() == 1
    with pytest.raises(ValidationError):
        billing.approve_refund(actor, school, payment.binding.agreement_id, invoice_id=invoice.public_id,
                               key=uuid4(), amount_cents=5000, expected_net_cents=5000)


def test_sibling_new_provider_customer_and_inflight_first_payment(studio):
    actor, school, _ = studio
    first = evidence(setup(actor, school))
    billing.confirm_setup(school, **first)
    second_offer = setup(actor, school, student_name="Second")
    second = evidence(second_offer)
    second["proof"] = replace(second["proof"], payer_key=first["proof"].payer_key)
    payment = charge(second["binding"], occurred_at=second_offer.setup_at)
    with pytest.raises(ValidationError):
        billing.record_invoice(school, payment)
    billing.confirm_setup(school, **second)
    assert billing.record_invoice(school, payment).status == "paid"
    assert RecurringCustomer.objects.count() == 2
    assert not billing.history(actor, school, first["binding"].agreement_id).exists()


def test_decline_delayed_success_replay_and_conflict(studio, mailoutbox):
    actor, school, api = studio
    binding = activate(actor, school)
    payment = charge(binding)
    decline = failed(payment)
    invoice = billing.record_invoice(school, decline)
    assert invoice == billing.record_invoice(school, replace(decline, status="open"))
    assert not LedgerEntry.objects.exists()
    assert billing.reconcile(invoice, lambda ref: payment)
    assert not billing.reconcile(invoice, lambda ref: pytest.fail("lease throttling"))
    for item in (payment, decline, payment):
        assert billing.record_invoice(school, item).status == "paid"
    for item in (replace(payment, intent="pi_other"), replace(payment, invoice="in_other")):
        assert isinstance(billing.record_invoice(school, item), RecurringReview)
    assert invoice.order.attempts.get().provider_intent == payment.intent
    assert LedgerEntry.objects.count() == 1 and not api.mock_calls and not mailoutbox
    assert not requests.bills_for(school).exists()
    with pytest.raises(ValidationError):
        checkout.prepare_attempt(invoice.order, return_url="https://example.test")
    attempt = invoice.order.attempts.get()
    with pytest.raises(ValidationError):
        checkout.apply_snapshot(attempt, {})
    assert not notifications.notify_booking_failure(dict(type="payment_intent.payment_failed",
        data={"object": {"metadata": {"payment_attempt": str(attempt.public_id)}}}))
    assert not PaymentNotification.objects.exists()


def test_recovery_cannot_settle_another_invoice(studio):
    actor, school, _ = studio
    payment = charge(activate(actor, school))
    invoice = billing.record_invoice(school, failed(payment))
    assert not billing.reconcile(invoice, lambda ref: replace(payment, invoice="in_wrong"))
    invoice.refresh_from_db()
    assert invoice.recovery_failures == 1 and invoice.attention
    assert not LedgerEntry.objects.exists()


def test_only_matching_provider_evidence_is_money(studio, monkeypatch):
    actor, school, _ = studio
    binding = activate(actor, school)
    payment = charge(binding)
    for changes in (dict(invoice="sub_wrong"), dict(paid_cents=5000.0),
                    dict(occurred_at=timezone.now() + timedelta(hours=1))):
        with pytest.raises(ValidationError):
            billing.record_invoice(school, replace(payment, **changes))
    for changes in (dict(intent=""), dict(paid_cents=0), dict(amount_cents=4000),
                    dict(currency="eur"), dict(status="requires_action"),
                    dict(period_end=payment.period_start), dict(period_start=payment.period_end)):
        assert isinstance(billing.record_invoice(school, replace(payment, **changes)), RecurringReview)
    for changes in (dict(livemode=True), dict(merchant="acct_other"), dict(customer="cus_other"),
                    dict(subscription="sub_platform")):
        with pytest.raises(ValidationError):
            billing.record_invoice(school, replace(payment, binding=replace(binding, **changes)))
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "hosted.settings")
    with pytest.raises(ValidationError):
        billing.record_invoice(school, payment)
    with pytest.raises(PermissionDenied):
        billing.offer(actor, school, **data())
    assert not PaymentOrder.objects.exists()


def test_shared_merchant_two_schools_and_siblings(studio, settings):
    actor, school, _ = studio
    other = School.objects.create(slug="second", display_name="Second", is_demo=True)
    SchoolAdminMembership.objects.create(school=other, user=actor, role="owner")
    PaymentAccount.objects.create(school=other, reference="acct_synthetic", scope="platform_demo", enabled=True)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True, other.pk: True}
    first = evidence(setup(actor, school))
    auth = billing.confirm_setup(school, **first)
    payment = charge(first["binding"])
    billing.record_invoice(school, payment)
    for tenant in (other, school):
        second = evidence(setup(actor, tenant, student_name="Sibling"))
        second["binding"] = replace(second["binding"], customer=first["binding"].customer)
        second["proof"] = replace(second["proof"], customer=first["binding"].customer,
                                  payer_key=first["proof"].payer_key)
        if tenant == other:
            with pytest.raises(ValidationError):
                billing.confirm_setup(tenant, **second)
            with pytest.raises(PermissionDenied):
                billing.record_invoice(tenant, payment)
            with pytest.raises(PermissionDenied):
                billing.history(actor, tenant, first["binding"].agreement_id)
            with pytest.raises(PermissionDenied):
                billing.request_cancel(actor, tenant, first["binding"].agreement_id)
            continue
        assert billing.confirm_setup(tenant, **second).customer == auth.customer
        for changes in (dict(intent=payment.intent), dict(invoice=payment.invoice)):
            with pytest.raises(ValidationError):
                billing.record_invoice(tenant, charge(second["binding"], **changes))
        billing.record_invoice(tenant, charge(second["binding"]))
    assert LedgerEntry.objects.count() == PaymentOrder.objects.count() == 2
    assert RecurringCustomer.objects.count() == 1


def test_lost_or_restricted_access(studio):
    actor, school, _ = studio
    binding = activate(actor, school)
    staff = User.objects.create(username="staff", is_staff=True)
    profile = SchedulingProfile.objects.create(school=school, enabled=True)
    member = SchedulingMembership.objects.create(user=staff, profile=profile, role="owner", all_locations=True)
    assert billing.renewal_counts(staff, school)["confirmed"] == 1
    for enabled, all_locations in ((False, True), (True, False)):
        profile.enabled = enabled
        profile.save()
        member.all_locations = all_locations
        member.save()
        with pytest.raises(PermissionDenied):
            billing.request_cancel(staff, school, binding.agreement_id)
        with pytest.raises(PermissionDenied):
            billing.history(staff, school, binding.agreement_id)
    SchoolAdminMembership.objects.filter(school=school).update(is_active=False)
    with pytest.raises(PermissionDenied):
        billing.request_cancel(actor, school, binding.agreement_id)
    assert billing.record_invoice(school, charge(binding)).status == "paid"


def test_leap_year_anchor_delayed_invoice_and_period_end(studio, monkeypatch):
    actor, school, _ = studio
    now = datetime(2028, 1, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    binding = activate(actor, school)
    jan = charge(binding, period_end=date(2028, 2, 29))
    now = datetime(2028, 2, 29, 12, tzinfo=UTC)
    feb = charge(binding, period_end=date(2028, 3, 31))
    billing.record_invoice(school, failed(feb))
    billing.record_invoice(school, jan)
    for _ in range(2):
        assert billing.request_cancel(actor, school, binding.agreement_id).status == "cancel_pending"
    assert AdminAuditLog.objects.filter(extra__name="recurring_cancellation_requested").count() == 1
    with pytest.raises(ValidationError):
        billing.request_cancel(actor, school, binding.agreement_id, mode="immediate")
    end = datetime(2028, 3, 31, tzinfo=UTC)
    with pytest.raises(ValidationError):
        billing.confirm_cancellation(school, binding, status="ended", effective_at=end)
    assert billing.confirm_cancellation(school, binding, status="ending", effective_at=end).status == "ending"
    assert billing.confirm_cancellation(school, binding, status="active", effective_at=None).reason == "cancellation_reversed"
    assert billing.renewal_counts(actor, school) == {"confirmed": 0, "uncertain": 1}
    now = end + timedelta(days=1)
    for status in ("ended", "ending", "ended"):
        assert billing.confirm_cancellation(school, binding, status=status, effective_at=end).status == "ended"
    assert billing.record_invoice(school, replace(feb, occurred_at=now)).status == "paid"
    unexpected = charge(binding, period_start=end.date(), period_end=date(2028, 4, 30))
    assert billing.record_invoice(school, unexpected).reason == "invoice_after_end"
    assert billing.renewal_counts(actor, school) == {"confirmed": 0, "uncertain": 1}
    jan_invoice = RecurringInvoice.objects.get(provider_invoice=jan.invoice)
    assert billing.record_invoice(school, replace(feb, status="reversed", paid_cents=-5000)).reason == "reversed"
    assert billing.approve_refund(actor, school, binding.agreement_id, invoice_id=jan_invoice.public_id,
        key=uuid4(), amount_cents=5000, expected_net_cents=5000).state == "queued"
    assert list(billing.history(actor, school, binding.agreement_id).values_list("period_start", flat=True)) == [
        feb.period_start, jan.period_start]


@pytest.mark.django_db(transaction=True)
def test_parallel_setup_activation_settlement_and_cancel(studio):
    actor, school, _ = studio
    assert connection.vendor == "postgresql"
    barrier = Barrier(2)

    def race(operation):
        def worker():
            try:
                barrier.wait(timeout=10)
                return operation()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = [pool.submit(worker) for _ in range(2)]
            first, second = a.result(timeout=15), b.result(timeout=15)
            assert first == second
            return first

    values = data()
    offer = race(lambda: setup(actor, school, **values))
    proof = evidence(offer)
    race(lambda: billing.confirm_setup(school, **proof))
    payment = charge(proof["binding"])
    invoice = race(lambda: billing.record_invoice(school, payment))
    race(lambda: billing.request_cancel(actor, school, offer.public_id))
    assert service.totals(invoice.order)["net_cents"] == 5000
    assert LedgerEntry.objects.count() == PaymentAttempt.objects.count() == RecurringInvoice.objects.count() == 1
    assert RecurringAuthorization.objects.count() == RecurringAgreement.objects.count() == 1
    assert AdminAuditLog.objects.filter(extra__name="recurring_cancellation_requested").count() == 1
