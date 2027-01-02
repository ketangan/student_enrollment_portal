"""Staff operations and shared evidence for one-time sandbox bills."""

from uuid import UUID, uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone

from core.models import AdminAuditLog, School
from core.services.billing_access import billing_role
from core.services.billing_stripe import retrieve_order_checkout
from core.services.portal_environment import require_deployment_school

from . import checkout, recovery, refunds, service
from .accounts import customer_scope, request_collection_ready, request_sandbox
from .models import BillAssociation, LedgerEntry, PaymentAccount, PaymentAttempt, PaymentRequest, Refund


def can_manage(actor, school):
    return (request_sandbox(school) is not None and school.is_active
            and billing_role(actor, school) == "owner" and not actor.is_superuser)


def _collection_account(school):
    return PaymentAccount.objects.filter(
        school=school, provider="stripe", environment="test", scope=customer_scope(), enabled=True,
    ).first()


def can_collect(actor, school):
    return can_manage(actor, school) and request_collection_ready(school, _collection_account(school))


def _school(actor, school, *, lock=True):
    schools = School.objects.select_for_update() if lock else School.objects
    school = schools.get(pk=school.pk)
    require_deployment_school(school)
    if not can_manage(actor, school):
        raise PermissionDenied
    return school


def _bill(actor, school, public_id, *, lock=True):
    school = _school(actor, school, lock=lock)
    bills = PaymentRequest.objects.select_related("order__account")
    if lock:
        bills = bills.select_for_update(of=("self",))
    try:
        return bills.get(order__public_id=public_id, order__school=school,
                         order__purpose=PaymentRequest.PURPOSE, order__environment="test")
    except PaymentRequest.DoesNotExist as exc:
        raise PermissionDenied from exc


def _audit(bill, actor, name, **details):
    AdminAuditLog.objects.create(
        actor=actor, actor_type="staff", environment="demo", action="action",
        model_label=bill._meta.label_lower, object_id=str(bill.pk),
        object_repr=f"Payment request #{bill.pk}",
        extra={"school_id": bill.order.school_id, "name": name, **details},
    )


@transaction.atomic
def create(actor, school, *, key, payer_name, payer_email, student_name, description, amount_cents, due_date=None):
    school = _school(actor, school)
    if not school.is_active or school.is_access_expired:
        raise PermissionDenied
    if not isinstance(key, UUID) or type(amount_cents) is not int or not 50 <= amount_cents <= 99999999:
        raise ValidationError("A request key and a valid amount in whole cents are required.")
    account = _collection_account(school)
    if not account:
        raise ValidationError("Connect a payment account first.")
    order = service.create_order(
        school=school, purpose=PaymentRequest.PURPOSE, source_key=str(key),
        total_cents=amount_cents, deposit_cents=0, description=description.strip(), account=account,
    )
    contact = dict(payer_name=payer_name.strip(), payer_email=payer_email.strip(), due_date=due_date,
                   student_name=student_name.strip(), created_by=actor)
    existing = PaymentRequest.objects.filter(order=order).first()
    if existing:
        if any(getattr(existing, field) != value for field, value in contact.items()):
            raise ValidationError("Request already used for different billing details.")
        return existing
    bill = PaymentRequest(order=order, **contact)
    bill.full_clean()
    bill.save()
    checkout.validate_account(order)
    _audit(bill, actor, "payment_request_created", amount_cents=amount_cents)
    return bill


@transaction.atomic
def prepare(actor, school, public_id):
    bill = _bill(actor, school, public_id)
    URLValidator(schemes=["https", "http"])(settings.DEMO_BASE_URL)
    return checkout.prepare_attempt(bill.order, return_url=settings.DEMO_BASE_URL)


def open_checkout(actor, school, public_id):
    # Commit the attempt before contacting the provider, using its UUID on retries.
    return checkout.open_checkout(prepare(actor, school, public_id))


@transaction.atomic
def cancel(actor, school, public_id, *, reason=""):
    bill = _bill(actor, school, public_id)
    if bill.canceled_at:
        return bill
    if bill.order.attempts.exclude(state="expired").exists() or bill.order.entries.exists():
        raise ValidationError("This request has a payment or checkout in progress.")
    bill.canceled_by, bill.canceled_at = actor, timezone.now()
    bill.cancellation_reason = reason.strip()
    bill.full_clean()
    bill.save(update_fields=["canceled_by", "canceled_at", "cancellation_reason"])
    _audit(bill, actor, "payment_request_canceled", amount_cents=bill.order.total_cents)
    return bill


@transaction.atomic
def approve_refund(actor, school, public_id, *, attempt_id, key, amount_cents, reason="", return_excess=False,
                   expected_net_cents=None):
    bill = _bill(actor, school, public_id)
    attempt = bill.order.attempts.filter(public_id=attempt_id).first()
    if not attempt or not isinstance(key, UUID) or type(return_excess) is not bool:
        raise ValidationError("Select a payment for this request and supply a refund key.")
    existing = attempt.refunds.filter(key=key).exists()
    refund = refunds.approve(
        attempt, key=key, amount_cents=amount_cents, actor=actor,
        reason=reason.strip() or ("Return excess payment" if return_excess else "Payment request refund"),
        reduction_cents=0 if return_excess else amount_cents,
        expected_net_cents=expected_net_cents,
    )
    if not existing:
        _audit(bill, actor, "payment_request_refund_approved",
               amount_cents=amount_cents, refund_id=str(refund.public_id), return_excess=return_excess)
    return refund


def bills_for(school):
    return PaymentRequest.objects.filter(
        order__school=school, order__purpose=PaymentRequest.PURPOSE, order__environment="test",
    ).select_related("order__account").prefetch_related(
        Prefetch("order__entries", queryset=LedgerEntry.objects.select_related("refund").order_by("pk")),
        Prefetch("order__attempts", queryset=PaymentAttempt.objects.order_by("pk").prefetch_related(
            "refunds", "providereventreceipt_set")),
    ).order_by("-pk")


def activity(actor, school, *, search="", start=None, end=None, public_id=None):
    bills = bills_for(_school(actor, school, lock=False))
    if public_id:
        bills = bills.filter(order__public_id=public_id)
    if search:
        bills = bills.filter(Q(payer_name__icontains=search) | Q(student_name__icontains=search)
                             | Q(order__description__icontains=search) | Q(payer_email__icontains=search))
    if start:
        bills = bills.filter(order__created_at__date__gte=start, order__created_at__date__lt=end)
    return [summary(bill) for bill in bills]


def history(actor, school, public_id):
    rows = activity(actor, school, public_id=public_id)
    if not public_id or not rows:
        raise PermissionDenied
    return rows[0]


def _links(school, kind):
    if kind not in BillAssociation.Kind.values:
        raise ValidationError("Choose payer or student history.")
    return BillAssociation.objects.filter(
        kind=kind, revoked_at__isnull=True, bill__order__school=school,
        bill__order__purpose=PaymentRequest.PURPOSE, bill__order__environment="test",
    )


def linked_history(actor, school, public_id, *, kind):
    """Only explicitly grouped bills. Never infer identity from contact details."""
    bill = _bill(actor, school, public_id, lock=False)
    links = _links(school, kind)
    key = links.filter(bill=bill).values_list("group_key", flat=True).first()
    bills = bills_for(school)
    if key:
        bills = bills.filter(pk__in=links.filter(group_key=key).values("bill_id"))
    else:
        bills = bills.filter(pk=bill.pk)
    return {"kind": kind, "group_key": key, "rows": [summary(item) for item in bills]}


@transaction.atomic
def associate(actor, school, public_id, *, kind, anchor_id, expected_group, confirmed):
    """Attach one ungrouped bill to an explicitly reviewed bill or group."""
    if confirmed is not True:
        raise ValidationError("Confirm this association before linking bills.")
    # As with checkout, the school lock serializes writers before any bill lock.
    bill = _bill(actor, school, public_id)
    anchor = _bill(actor, school, anchor_id)
    if bill.pk == anchor.pk:
        raise ValidationError("Select two different bills.")
    links = _links(school, kind)
    current = dict(links.filter(bill__in=[bill, anchor]).values_list("bill_id", "group_key"))
    target = current.get(anchor.pk)
    if target and current.get(bill.pk) == target:
        return target
    if bill.pk in current or target != expected_group:
        raise ValidationError("Review the current links before changing history.")
    key = target or uuid4()
    for item in ([bill] if target else [anchor, bill]):
        BillAssociation.objects.create(bill=item, kind=kind, group_key=key, confirmed_by=actor)
        _audit(item, actor, f"payment_{kind}_linked", group=str(key))
    return key


@transaction.atomic
def unlink(actor, school, public_id, *, kind, expected_group):
    """Remove only the selected bill. A single remaining bill no longer needs a link."""
    bill = _bill(actor, school, public_id)
    links = _links(school, kind)
    group = links.filter(group_key=expected_group).select_related("bill__order")
    if not group.filter(bill=bill).exists():
        raise ValidationError("Review the current links before removing this bill.")
    removed = group if group.count() == 2 else group.filter(bill=bill)
    now = timezone.now()
    for link in removed:
        link.revoked_at, link.revoked_by = now, actor
        link.save(update_fields=["revoked_at", "revoked_by"])
        _audit(link.bill, actor, f"payment_{kind}_unlinked", group=str(expected_group))


def declines(attempt):
    return [receipt for receipt in attempt.providereventreceipt_set.all()
            if receipt.event_type == "payment_intent.payment_failed"]


def summary(bill):
    order = bill.order
    entries = list(order.entries.all())
    attempts = list(order.attempts.all())
    amounts = service.request_totals(bill, attempts, entries)
    returns = sorted((r for a in attempts for r in a.refunds.all()), key=lambda r: r.pk)
    active = [a for a in attempts if a.state in PaymentAttempt.ACTIVE]
    pending = [r for r in returns if r.state in Refund.ACTIVE]
    excess = max(0, amounts["net_cents"] - amounts["total_cents"])
    if (excess or (active and amounts["paid_cents"])
            or any(row.recovery_failures >= 6 for row in active + pending)
            or any(r.state == "requires_action" for r in pending)):
        status = "needs_review"
    elif pending:
        status = "refund_pending"
    elif returns and returns[-1].state == "failed":
        status = "refund_failed"
    elif amounts["refunded_cents"] and not amounts["net_cents"]:
        status = "refunded"
    elif amounts["refund_reduction_cents"]:
        status = "partially_refunded"
    elif bill.canceled_at:
        status = "canceled"
    elif amounts["paid_cents"]:
        status = "paid"
    elif attempts and attempts[-1].state in ("expired", "open") and any(
        receipt.occurred_at and (not bill.last_retry_at or receipt.occurred_at > bill.last_retry_at)
        for receipt in declines(attempts[-1])
    ):
        status = "failed"
    elif active:
        status = "processing"
    else:
        status = "outstanding"
    return {
        "request": bill, "status": status, "amounts": amounts, "attempts": attempts,
        "refunds": returns, "excess_cents": excess,
        "pending_refund": sum(r.amount for r in pending),
        "entries": entries,
    }


def recover_attempt(attempt, *, force=False):
    def verify(current):
        if current.order.purpose != PaymentRequest.PURPOSE or current.account_id != current.order.account_id:
            raise ValidationError("Invalid payment request binding.")
        checkout.validate_account(current.order, new_payment=False)
        if current.state == "pending" and not current.submitted_at:
            PaymentAttempt.objects.filter(pk=current.pk, state="pending", submitted_at=None,
                provider_session=None, expires_at__lte=timezone.now()).update(state="expired")
            return
        if current.state in PaymentAttempt.ACTIVE:
            checkout.apply_snapshot(current, retrieve_order_checkout(current))
    return recovery.run(attempt, verify, force=force, retry_cap_minutes=60)
