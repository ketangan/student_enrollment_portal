"""Synthetic provider-led monthly billing. No scheduler or provider transport.

The snapshot functions below accept normalized test evidence only, never client
payloads. A future adapter must independently retrieve identity and current
provider state, including the actual invoice payments, before reconciliation.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.utils import timezone

from core.models import AdminAuditLog, School
from . import checkout, recovery, refunds, requests, service
from .accounts import customer_scope, isolated_payments, request_collection_ready, validate_scope
from .models import (
    PaymentAttempt, RecurringAgreement, RecurringAuthorization, RecurringCustomer, RecurringInvoice, RecurringReview, Refund,
)


@dataclass(frozen=True)
class Subscription:
    agreement_id: UUID
    merchant: str
    customer: str
    subscription: str
    livemode: bool


@dataclass(frozen=True)
class CustomerProof:
    """Separate lookup scoped to the setup, not staff-provided contact details."""
    school_id: int
    merchant: str
    setup_key: UUID
    customer: str
    payer_key: UUID
    livemode: bool


@dataclass(frozen=True)
class InvoiceSnapshot:
    binding: Subscription
    invoice: str
    period_start: date
    period_end: date
    amount_cents: int
    currency: str
    status: str
    occurred_at: datetime
    paid_cents: int = 0
    intent: str = ""


def _reference(value, prefix):
    return (isinstance(value, str) and value.startswith(prefix) and len(value) <= 100
            and value[len(prefix):].isascii() and value[len(prefix):].isalnum())


def _timestamp(value, *, tolerance=0):
    return (isinstance(value, datetime) and timezone.is_aware(value)
            and value <= timezone.now() + timedelta(seconds=tolerance))


def _boundary(first, day):
    """Always anchor to the original UTC day: Jan 31 -> Feb 28/29 -> Mar 31."""
    return day >= first and day.day == min(first.day, monthrange(day.year, day.month)[1])


def _next(first, day):
    year, month = day.year + (day.month == 12), day.month % 12 + 1
    return date(year, month, min(first.day, monthrange(year, month)[1]))


def _audit(agreement, actor, name, **details):
    AdminAuditLog.objects.create(
        actor=actor, actor_type="staff" if actor else "customer", environment="demo", action="action",
        model_label=agreement._meta.label_lower, object_id=str(agreement.pk),
        object_repr=f"Recurring agreement #{agreement.pk}",
        extra={"school_id": agreement.school_id, "name": name, **details},
    )


def _agreement(school, public_id, *, lock=True):
    rows = RecurringAgreement.objects.select_related("account")
    if lock:
        rows = rows.select_for_update(of=("self", "account"))
    try:
        return rows.get(school=school, public_id=public_id)
    except RecurringAgreement.DoesNotExist as exc:
        raise PermissionDenied from exc


def _check_account(agreement):
    account = agreement.account
    if (account.school_id != agreement.school_id
            or account.environment != "test" or account.provider != "stripe"
            or account.scope != customer_scope() or account.reference != agreement.merchant_reference):
        raise ValidationError("The recurring account binding changed.")
    validate_scope(account)


_UNCERTAIN = (
    "unexpected_activation", "cancellation_reversed", "invoice_after_end",
    "changed_cancellation", "changed_subscription_metadata",
)


def _review(agreement, reason, binding, *, snapshot=None):
    item, _ = RecurringReview.objects.get_or_create(
        agreement=agreement, reason=reason, reference=snapshot.invoice if snapshot else binding.subscription,
        provider_subscription=binding.subscription, provider_customer=binding.customer,
        intent=snapshot.intent if snapshot else "",
        reported_cents=snapshot.paid_cents if snapshot else 0,
        currency=snapshot.currency if snapshot else "",
        defaults={"occurred_at": snapshot.occurred_at if snapshot else None},
    )
    return item


def reviews(actor, school):
    school = requests._school(actor, school, lock=False)
    return RecurringReview.objects.filter(agreement__school=school).select_related("agreement")


@transaction.atomic
def acknowledge(actor, school, review_id):
    school = requests._school(actor, school)
    item = RecurringReview.objects.filter(agreement__school=school, pk=review_id).first()
    if not item:
        raise PermissionDenied
    if not item.acknowledged_at:
        item.acknowledged_by, item.acknowledged_at = actor, timezone.now()
        item.save(update_fields=["acknowledged_by", "acknowledged_at"])
        _audit(item.agreement, actor, "recurring_review_acknowledged", review_id=item.pk)
    return item


@transaction.atomic
def offer(actor, school, *, key, member_key, service_key, student_name, description, amount_cents, first_charge,
          billing_payer_key=None, payer_name="", payer_email=""):
    school = requests._school(actor, school)
    account = requests._collection_account(school)
    if not request_collection_ready(school, account):
        raise PermissionDenied
    if (not isinstance(student_name, str) or not isinstance(description, str)
            or not all(isinstance(k, UUID) for k in (key, member_key, service_key))
            or type(amount_cents) is not int or not 50 <= amount_cents <= 99999999
            or type(first_charge) is not date):
        raise ValidationError("Supply stable references, a billing date and an amount in whole cents.")
    if billing_payer_key or payer_name or payer_email:
        if not isinstance(billing_payer_key, UUID) or not payer_name.strip() or not payer_email.strip():
            raise ValidationError("Choose a payer with a name and email address.")
    values = dict(member_key=member_key, service_key=service_key, student_name=student_name.strip(),
                  billing_payer_key=billing_payer_key, payer_name=payer_name.strip(), payer_email=payer_email.strip(),
                  description=description.strip(), amount_cents=amount_cents, first_charge=first_charge,
                  account=account, merchant_reference=account.reference, created_by=actor)
    agreement = RecurringAgreement.objects.filter(public_id=key).first()
    if agreement:
        if agreement.school_id != school.pk or any(getattr(agreement, field) != value for field, value in values.items()):
            raise ValidationError("This agreement reference already has different terms.")
        return agreement
    if first_charge < timezone.now().date():
        raise ValidationError("The first charge cannot be backdated.")
    if RecurringAgreement.objects.filter(school=school, member_key=member_key, service_key=service_key).filter(
            Q(ended_at__isnull=True) | Q(reviews__reason__in=_UNCERTAIN)).exists():
        raise ValidationError("This student already has an open agreement for this service.")
    agreement = RecurringAgreement(school=school, public_id=key, **values)
    agreement.terms = terms_for(agreement, first_charge)
    agreement.full_clean(exclude=["setup_key", "setup_at", "cancel_requested_at", "cancel_at", "ended_at",
                                  "checked_at", "next_check_at", "lease_until", "lease_token"])
    agreement.save(force_insert=True)
    _audit(agreement, actor, "recurring_offered", amount_cents=amount_cents)
    return agreement


def terms_for(agreement, first_charge):
    cents = agreement.amount_cents
    return (f"{agreement.school.display_name}: {agreement.description} for {agreement.student_name}. "
            f"USD {cents // 100}.{cents % 100:02d} monthly from {first_charge.isoformat()} "
            f"(UTC; next charge {_next(first_charge, first_charge).isoformat()}, last day in shorter months) "
            "until canceled. Cancel in Manage billing during your session or contact the school. "
            "Unpaid invoices remain due.")


@transaction.atomic
def prepare_setup(actor, school, public_id):
    school = requests._school(actor, school)
    agreement = _agreement(school, public_id)
    _check_account(agreement)
    if not request_collection_ready(school, agreement.account):
        raise PermissionDenied
    if (agreement.status != "pending" or agreement.first_charge < timezone.now().date()
            or agreement.reviews.filter(reason__in=_UNCERTAIN).exists()):
        raise ValidationError("This offer is no longer available.")
    return _reserve_setup(agreement, actor)


def _reserve_setup(agreement, actor, *, first_charge=None):
    """The caller has validated and locked the offer. Freeze once, including on retries."""
    if not agreement.setup_key:
        if first_charge is not None:
            agreement.first_charge = first_charge
            agreement.terms = terms_for(agreement, first_charge)
        agreement.setup_key, agreement.setup_at = uuid4(), timezone.now()
        agreement.save(update_fields=["first_charge", "terms", "setup_key", "setup_at"])
        _audit(agreement, actor, "recurring_setup_prepared")
    return agreement


def _bound(school, binding, *, activating=False):
    # A removed fixture hides the staff workspace. It cannot erase provider facts
    # about an already-issued setup. This still fails closed outside local tests.
    school = School.objects.select_for_update().get(pk=school.pk)
    agreement = _agreement(school, binding.agreement_id)
    _check_account(agreement)
    if (binding.livemode is not False or binding.merchant != agreement.merchant_reference
            or not _reference(binding.subscription, "sub_") or not _reference(binding.customer, "cus_")):
        raise ValidationError("Invalid subscription scope.")
    if hasattr(agreement, "authorization"):
        auth = agreement.authorization
        if (auth.provider_subscription != binding.subscription or auth.customer.account_id != agreement.account_id
                or auth.customer.provider_customer != binding.customer or auth.terms != agreement.terms):
            raise ValidationError("Subscription does not match the authorized agreement.")
    elif not activating and not agreement.reviews.filter(
            reason="unexpected_activation", provider_subscription=binding.subscription,
            provider_customer=binding.customer).exists():
        raise ValidationError("No confirmed authorization.")
    return agreement


@transaction.atomic
def confirm_setup(school, binding, *, proof, provider_setup, accepted_at, accepted_terms, consent,
                  status, amount_cents, currency, interval, first_charge):
    agreement = _bound(school, binding, activating=True)
    if (not agreement.setup_key or proof.setup_key != agreement.setup_key or proof.livemode is not False
            or proof.school_id != agreement.school_id or proof.merchant != binding.merchant
            or proof.customer != binding.customer or not isinstance(proof.payer_key, UUID)
            or not (_reference(provider_setup, "cs_") or _reference(provider_setup, "cs_test_"))
            or (agreement.checkout_session and agreement.checkout_session != provider_setup) or consent is not True
            or not _timestamp(accepted_at, tolerance=300) or accepted_at < agreement.setup_at.replace(microsecond=0)
            or accepted_terms != agreement.terms or type(amount_cents) is not int
            or amount_cents != agreement.amount_cents or currency != "usd"
            or interval != "month" or first_charge != agreement.first_charge):
        raise ValidationError("Verified consent and an active subscription matching the offer are required.")
    if hasattr(agreement, "authorization"):
        auth = agreement.authorization
        if (auth.customer.payer_key, auth.provider_setup, auth.accepted_at) != (
                proof.payer_key, provider_setup, accepted_at):
            raise ValidationError("Consent evidence changed.")
        return auth
    if (RecurringAuthorization.objects.filter(provider_setup=provider_setup).exists()
            or RecurringAuthorization.objects.filter(provider_subscription=binding.subscription).exists()
            or RecurringReview.objects.filter(reason="unexpected_activation", provider_subscription=binding.subscription)
            .exclude(agreement=agreement, provider_customer=binding.customer).exists()):
        raise ValidationError("Setup, subscription or payer already bound.")
    customer, _ = RecurringCustomer.objects.get_or_create(
        provider_customer=proof.customer, defaults=dict(account=agreement.account, payer_key=proof.payer_key))
    if customer.account_id != agreement.account_id or customer.payer_key != proof.payer_key:
        raise ValidationError("Provider customer is already associated elsewhere.")
    if (agreement.ended_at or status != "active" or accepted_at.astimezone(UTC).date() > agreement.first_charge
            or agreement.reviews.filter(reason="unexpected_activation").exists()):
        return _review(agreement, "unexpected_activation", binding)
    authorization = RecurringAuthorization.objects.create(
        agreement=agreement, customer=customer, provider_subscription=binding.subscription,
        provider_setup=provider_setup, terms=accepted_terms, accepted_at=accepted_at,
    )
    if not request_collection_ready(agreement.school, agreement.account):
        _review(agreement, "activation_during_pause", binding)
    return authorization


@transaction.atomic
def request_cancel(actor, school, public_id, *, mode="period_end", reason="", expected_status=None):
    agreement = _agreement(requests._school(actor, school), public_id)
    return _request_cancel(agreement, actor, mode, reason, expected_status)


def _request_cancel(agreement, actor, mode, reason, expected_status):
    _check_account(agreement)
    if expected_status is not None and expected_status != agreement.status:
        raise ValidationError("The agreement changed. Review it before cancelling.")
    if len(reason) > 240:
        raise ValidationError("The reason cannot exceed 240 characters.")
    agreement.cancellation_reason = reason.strip()
    if mode not in ("period_end", "immediate"):
        raise ValidationError("Choose when to stop renewal.")
    if agreement.status == "pending" and not agreement.setup_key:
        agreement.ended_at = timezone.now()
        agreement.save(update_fields=["ended_at", "cancellation_reason"])
        _audit(agreement, actor, "recurring_offer_cancelled")
        return agreement
    if agreement.ended_at and not hasattr(agreement, "authorization"):
        return agreement
    if agreement.cancel_mode:
        if agreement.cancel_mode != mode:
            raise ValidationError("Cancellation was already requested with different instructions.")
        return agreement
    if agreement.status != "active":
        raise ValidationError("Only an active agreement can be cancelled.")
    agreement.cancel_requested_at, agreement.cancel_mode = timezone.now(), mode
    # Supersede an in-flight read: its lease must not delay this stop by an hour.
    agreement.next_check_at = agreement.lease_token = agreement.lease_until = None
    agreement.save(update_fields=["cancel_requested_at", "cancel_mode", "cancellation_reason",
                                  "next_check_at", "lease_token", "lease_until"])
    _audit(agreement, actor, "recurring_cancellation_requested", mode=mode)
    return agreement


@transaction.atomic
def confirm_setup_expired(school, public_id, *, merchant, setup_key, livemode, status):
    """Only provider-confirmed expiry can release an outstanding setup."""
    school = School.objects.select_for_update().get(pk=school.pk)
    agreement = _agreement(school, public_id)
    _check_account(agreement)
    if (merchant != agreement.merchant_reference or livemode is not False or status != "expired"
            or not setup_key or agreement.setup_key != setup_key or hasattr(agreement, "authorization")
            or agreement.reviews.filter(reason="unexpected_activation").exists()):
        raise ValidationError("Setup expiry is not verified.")
    if not agreement.ended_at:
        agreement.ended_at = timezone.now()
        agreement.save(update_fields=["ended_at"])
    return agreement


@transaction.atomic
def confirm_cancellation(school, binding, *, status, effective_at):
    """Provider cancellation can originate outside Pontora. Never infer it from local time."""
    agreement = _bound(school, binding)
    if not hasattr(agreement, "authorization"):
        if status not in ("ending", "ended", "active"):
            raise ValidationError("Invalid provider status.")
        return _review(agreement, "unconfirmed_" + status, binding)
    if status == "active":
        if agreement.cancel_at or agreement.ended_at:
            return _review(agreement, "cancellation_reversed", binding)
        return agreement
    if (not isinstance(effective_at, datetime) or timezone.is_naive(effective_at)
            or effective_at < agreement.authorization.accepted_at):
        raise ValidationError("Invalid cancellation time.")
    if agreement.ended_at:
        if status == "ending" or (status == "ended" and effective_at == agreement.ended_at):
            return agreement
        raise ValidationError("The subscription already ended.")
    if status == "ending":
        day = effective_at.astimezone(UTC).date()
        if not _boundary(agreement.first_charge, day) or (agreement.cancel_at and agreement.cancel_at != effective_at):
            return _review(agreement, "changed_cancellation", binding)
        agreement.cancel_at = effective_at
        agreement.save(update_fields=["cancel_at"])
    elif status == "ended" and _timestamp(effective_at, tolerance=300):
        agreement.ended_at = effective_at
        agreement.save(update_fields=["ended_at"])
    else:
        raise ValidationError("Cancellation is not confirmed.")
    return agreement


@transaction.atomic
def record_invoice(school, snapshot):
    """Reconcile a complete invoice snapshot by invoice and period, not delivery ID."""
    agreement = _bound(school, snapshot.binding)
    start = snapshot.period_start
    paid = snapshot.status == "paid"
    if (not _reference(snapshot.invoice, "in_") or type(start) is not date
            or type(snapshot.amount_cents) is not int or type(snapshot.period_end) is not date
            or not isinstance(snapshot.currency, str) or len(snapshot.currency) != 3
            or not snapshot.currency.isascii() or not snapshot.currency.isalpha()
            or not _timestamp(snapshot.occurred_at, tolerance=300)
            or snapshot.occurred_at < agreement.setup_at.replace(microsecond=0)
            or type(snapshot.paid_cents) is not int
            or (snapshot.intent != "" and not _reference(snapshot.intent, "pi_"))):
        raise ValidationError("Invalid invoice evidence.")
    if not hasattr(agreement, "authorization"):
        return _review(agreement, "unconfirmed_invoice", snapshot.binding, snapshot=snapshot)
    if (not _boundary(agreement.first_charge, start) or snapshot.occurred_at.astimezone(UTC).date() < start
            or snapshot.period_end != _next(agreement.first_charge, start)
            or snapshot.amount_cents != agreement.amount_cents or snapshot.currency != "usd"
            or snapshot.status not in ("open", "failed", "paid")
            or (paid and (snapshot.paid_cents != agreement.amount_cents or not snapshot.intent))
            or (not paid and (snapshot.paid_cents != 0 or snapshot.intent != ""))):
        reason = snapshot.status if snapshot.status in ("void", "uncollectible", "reversed") else "unsupported_invoice"
        return _review(agreement, reason, snapshot.binding, snapshot=snapshot)
    invoice = agreement.invoices.filter(period_start=start).first()
    if invoice and invoice.provider_invoice != snapshot.invoice:
        return _review(agreement, "duplicate_invoice", snapshot.binding, snapshot=snapshot)
    if not invoice:
        if (agreement.cancel_at and start >= agreement.cancel_at.astimezone(UTC).date()
                or agreement.ended_at and start >= agreement.ended_at.astimezone(UTC).date()
                and snapshot.occurred_at >= agreement.ended_at):
            return _review(agreement, "invoice_after_end", snapshot.binding, snapshot=snapshot)
        if RecurringInvoice.objects.filter(provider_invoice=snapshot.invoice).exists():
            raise ValidationError("Invoice already assigned to another period.")
        order = service._record_order(
            school=agreement.school, account=agreement.account, purpose=RecurringInvoice.PURPOSE,
            source_key=f"{agreement.public_id}:{start}", description=agreement.description,
            total_cents=snapshot.amount_cents, deposit_cents=0,
        )
        invoice = RecurringInvoice.objects.create(
            agreement=agreement, period_start=start, provider_invoice=snapshot.invoice, order=order)
    order = invoice.order
    if (order.account_id != agreement.account_id or order.school_id != agreement.school_id
            or order.total_cents != agreement.amount_cents or order.purpose != RecurringInvoice.PURPOSE):
        raise ValidationError("Invoice order binding changed.")
    checkout.validate_account(order, new_payment=False)
    if invoice.paid_at:
        if paid and not order.attempts.filter(provider_intent=snapshot.intent, state="paid").exists():
            return _review(agreement, "second_payment", snapshot.binding, snapshot=snapshot)
        return invoice
    if paid:
        attempt = PaymentAttempt(order=order, account=agreement.account, amount_cents=snapshot.paid_cents,
                                 collection_method="invoice")
        checkout._record_payment(attempt, snapshot.intent)
        attempt.save(force_insert=True)
        invoice.paid_at = snapshot.occurred_at
        invoice.attention = ""
        invoice.save(update_fields=["paid_at", "attention"])
    elif snapshot.status == "failed" and (not invoice.failed_at or snapshot.occurred_at > invoice.failed_at):
        invoice.failed_at = snapshot.occurred_at
        invoice.save(update_fields=["failed_at"])
    return invoice


def reconcile(invoice, read_snapshot):
    """Bounded read-only recovery for a known invoice, never a charge retry."""
    if not isolated_payments():
        raise PermissionDenied

    def check(current):
        if current.paid_at:
            return
        _check_account(current.agreement)
        snapshot = read_snapshot(current.provider_invoice)
        if (snapshot.invoice != current.provider_invoice or snapshot.period_start != current.period_start
                or snapshot.binding.agreement_id != current.agreement.public_id):
            raise ValidationError("Recovery returned a different invoice.")
        record_invoice(current.agreement.school, snapshot)

    return recovery.run(invoice, check)


@transaction.atomic
def approve_refund(actor, school, public_id, *, invoice_id, key, amount_cents, expected_net_cents, reason=""):
    agreement = _agreement(requests._school(actor, school), public_id)
    _check_account(agreement)
    invoice = agreement.invoices.filter(public_id=invoice_id, order__school=school,
        order__account=agreement.account, order__purpose=RecurringInvoice.PURPOSE, paid_at__isnull=False).first()
    if not invoice or not isinstance(key, UUID) or type(expected_net_cents) is not int:
        raise ValidationError("Select a settled invoice and confirm its current balance.")
    if agreement.reviews.filter(reference=invoice.provider_invoice).exists():
        raise ValidationError("Resolve the provider discrepancy before approving a refund.")
    attempt = invoice.order.attempts.get(collection_method="invoice")
    existing = attempt.refunds.filter(key=key).exists()
    refund = refunds.approve(attempt, key=key, amount_cents=amount_cents, reduction_cents=amount_cents,
                             actor=actor, reason=reason.strip() or "Monthly invoice refund",
                             expected_net_cents=expected_net_cents)
    if not existing:
        _audit(agreement, actor, "recurring_refund_approved", refund_id=str(refund.public_id),
               amount_cents=amount_cents)
    return refund


def invoices_for(school):
    flags = RecurringReview.objects.filter(agreement_id=OuterRef("agreement_id"), reference=OuterRef("provider_invoice"))
    return RecurringInvoice.objects.filter(
        agreement__school=school, order__school=school, order__account__school=school,
        order__account_id=F("agreement__account_id"), order__purpose=RecurringInvoice.PURPOSE,
        order__environment="test",
    ).annotate(flagged=Exists(flags)).select_related("order", "agreement").prefetch_related(
        "order__entries__refund", "order__attempts__refunds").order_by("-period_start")


def history(actor, school, public_id):
    agreement = _agreement(requests._school(actor, school, lock=False), public_id, lock=False)
    return invoices_for(school).filter(agreement=agreement)


def activity(actor, school, *, search="", start=None, end=None):
    rows = invoices_for(requests._school(actor, school, lock=False))
    if search:
        rows = rows.filter(Q(agreement__payer_name__icontains=search) | Q(agreement__student_name__icontains=search)
                           | Q(agreement__description__icontains=search) | Q(agreement__payer_email__icontains=search))
    if start:
        rows = rows.filter(order__created_at__date__gte=start, order__created_at__date__lt=end)
    return [invoice_summary(invoice) for invoice in rows]


def invoice_summary(invoice):
    flagged = invoice.flagged
    order = invoice.order
    attempts = list(order.attempts.all())
    amounts = service.prefetched_totals(order, attempts, order.entries.all())
    refunds = sorted((r for a in attempts for r in a.refunds.all()), key=lambda r: r.pk)
    pending = any(r.state in Refund.ACTIVE for r in refunds)
    status = "outstanding" if invoice.status == "open" else invoice.status
    if flagged or invoice.attention or any(r.state == "requires_action" for r in refunds):
        status = "needs_review"
    elif pending:
        status = "refund_pending"
    elif refunds and refunds[-1].state == "failed":
        status = "refund_failed"
    elif amounts["refunded_cents"]:
        status = "partially_refunded" if amounts["net_cents"] else "refunded"
    return dict(invoice=invoice, amounts=amounts,
                refunds=refunds, status=status, flagged=flagged,
                refundable=invoice.paid_at and not invoice.flagged and not pending and amounts["net_cents"] > 0)


def renewal_counts(actor, school):
    school = requests._school(actor, school, lock=False)
    uncertain = RecurringReview.objects.filter(agreement__school=school, reason__in=_UNCERTAIN)
    flagged = Q(pk__in=uncertain.values("agreement_id"))
    renewing = Q(authorization__isnull=False, ended_at__isnull=True, cancel_at__isnull=True)
    return RecurringAgreement.objects.filter(school=school).aggregate(
        confirmed=Count("pk", filter=renewing & ~flagged), uncertain=Count("pk", filter=flagged),
    )
