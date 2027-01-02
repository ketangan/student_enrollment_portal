"""Financial records shared by domains. No Stripe or enrollment side effects."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from core.models import AdminAuditLog, School
from .models import LedgerEntry, PaymentOrder, PaymentRequest
from .accounts import validate_scope


def totals(order):
    rows = list(order.entries.values("kind").annotate(amount=Sum("amount_cents"), extras=Sum("extra_charge_cents"),
        reductions=Sum("refund__reduction_cents")))
    amounts = {row["kind"]: row["amount"] for row in rows}
    extras = sum(row["extras"] * (-1 if row["kind"] == "void" else 1) for row in rows)
    adjustments = dict(order.attempts.filter(state="paid").exclude(adjustment_cents=0)
        .values("adjustment_kind").annotate(amount=Sum("adjustment_cents")).values_list("adjustment_kind", "amount"))
    reduction = sum(row["reductions"] or 0 for row in rows if row["kind"] == "refund")
    canceled = order.purpose == PaymentRequest.PURPOSE and PaymentRequest.objects.filter(
        order=order, canceled_at__isnull=False).exists()
    return _balances(order, amounts, extras, adjustments, reduction, canceled)


def request_totals(bill, attempts, entries):
    return prefetched_totals(bill.order, attempts, entries, canceled=bill.canceled_at)


def prefetched_totals(order, attempts, entries, *, canceled=False):
    """Use the prefetched evidence on Activity, without querying each bill again."""
    from collections import Counter
    amounts, adjustments = Counter(), Counter()
    extras = reduction = 0
    for entry in entries:
        amounts[entry.kind] += entry.amount_cents
        extras += entry.extra_charge_cents * (-1 if entry.kind == "void" else 1)
        if entry.kind == "refund" and hasattr(entry, "refund"):
            reduction += entry.refund.reduction_cents
    for attempt in attempts:
        if attempt.state == "paid":
            adjustments[attempt.adjustment_kind] += attempt.adjustment_cents
    return _balances(order, amounts, extras, adjustments, reduction, canceled)


def _balances(order, amounts, extras, adjustments, reduction, canceled):
    extras += adjustments.get("purchase", 0)
    discount, credit = -adjustments.get("discount", 0), -adjustments.get("credit", 0)
    total = order.total_cents + extras - discount - credit - reduction
    if order.purpose == PaymentRequest.PURPOSE:
        # Keep the agreed price on the order even when collection has stopped.
        total = 0 if canceled else max(0, total)
    paid, refunded = amounts.get("payment", 0) - amounts.get("void", 0), amounts.get("refund", 0)
    net = paid - refunded
    return {"paid_cents": paid, "refunded_cents": refunded, "net_cents": net,
            "total_cents": total, "total": Decimal(total) / 100,
            "extras_cents": extras, "extras": Decimal(extras) / 100,
            "discount_cents": discount, "discount": Decimal(discount) / 100,
            "credit_cents": credit, "credit": Decimal(credit) / 100,
            "refund_reduction_cents": reduction, "refund_reduction": Decimal(reduction) / 100,
            "outstanding_cents": max(0, total - net),
            "paid": Decimal(paid) / 100, "refunded": Decimal(refunded) / 100,
            "net": Decimal(net) / 100, "outstanding": Decimal(max(0, total - net)) / 100}


@transaction.atomic
def create_order(*, school, purpose, source_key, total_cents, deposit_cents, description, account=None):
    if type(total_cents) is not int or type(deposit_cents) is not int:
        raise ValidationError("Money must be expressed as whole cents.")
    School.objects.select_for_update().get(pk=school.pk)
    if account and (account.school_id != school.pk or not account.enabled
            or account.environment not in {"test", "live"}
            or (account.environment == "live" and (account.provider != "square" or account.scope != "connected"))):
        raise ValidationError("A payment account is not enabled for this business.")
    if account:
        validate_scope(account)
        if account.scope == "customer_demo" and purpose != PaymentRequest.PURPOSE:
            raise ValidationError("This account is reserved for customer payment requests.")
    return _record_order(school=school, purpose=purpose, source_key=source_key, total_cents=total_cents,
                         deposit_cents=deposit_cents, description=description, account=account)


def _record_order(*, school, purpose, source_key, total_cents, deposit_cents, description, account):
    """Caller owns the school lock and checked new collection or an existing obligation."""
    values = dict(total_cents=total_cents, deposit_cents=deposit_cents, description=description,
                  merchant_reference=account.reference if account else f"offline:{school.pk}",
                  account=account, currency="usd")
    identity = dict(school=school, purpose=purpose, source_key=source_key, environment=account.environment if account else "test")
    existing = PaymentOrder.objects.filter(**identity).first()
    if existing:
        if any(getattr(existing, field) != value for field, value in values.items()):
            raise ValidationError("This order already exists with a different quote.")
        return existing
    order = PaymentOrder(**identity, **values)
    order.full_clean()
    order.save()
    return order


@transaction.atomic
def record_offline(*, order, actor, key, kind, amount_cents, reference):
    """Called after domain authorization. A reference may settle only one order."""
    if type(amount_cents) is not int:
        raise ValidationError("Money must be expressed as whole cents.")
    School.objects.select_for_update().get(pk=order.school_id)
    order = PaymentOrder.objects.select_for_update().get(pk=order.pk)
    order.require_actionable()
    if order.environment != "test" or order.merchant_reference != f"offline:{order.school_id}":
        raise ValidationError("Offline preview settlement is available only for test orders.")
    reference = reference.strip()
    existing = LedgerEntry.objects.filter(key=key).first()
    if existing:
        if (existing.order_id, existing.kind, existing.amount_cents, existing.reference) != (order.pk, kind, amount_cents, reference):
            raise ValidationError("This action was already used with different payment details.")
        return existing
    entry = LedgerEntry(order=order, school_id=order.school_id, environment=order.environment,
        key=key, kind=kind, amount_cents=amount_cents, reference=reference, actor=actor)
    entry.full_clean()
    amounts = totals(order)
    maximum = amounts["outstanding_cents"] if kind == "payment" else amounts["net_cents"]
    if amount_cents > maximum:
        raise ValidationError("The amount exceeds the outstanding balance or refundable amount.")
    entry.save()
    AdminAuditLog.objects.create(actor=actor, action="add", model_label="payments.ledgerentry",
        object_id=str(entry.pk), object_repr=str(order.public_id),
        changes={"kind": kind, "amount_cents": amount_cents},
        extra={"school_id": order.school_id, "environment": order.environment})
    return entry
