"""Shared, account-bound refunds. Domain code authorizes eligibility first."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.models import School
from .providers import gateway
from .checkout import validate_account
from .service import totals
from .models import LedgerEntry, PaymentAttempt, PaymentOrder, PaymentRequest, RecurringInvoice, Refund
from . import recovery


@transaction.atomic
def approve(attempt, *, key, amount_cents, reason, actor, reduction_cents=0, expected_net_cents=None):
    School.objects.select_for_update().get(pk=attempt.order.school_id)
    PaymentOrder.objects.select_for_update().get(pk=attempt.order_id)
    attempt = PaymentAttempt.objects.select_related("order__account").get(pk=attempt.pk)
    validate_account(attempt.order, new_payment=False)
    if (attempt.state != "paid" or not attempt.entry_id or not attempt.provider_intent
            or attempt.account_id != attempt.order.account_id):
        raise ValidationError("Only verified payments can be refunded.")
    if type(amount_cents) is not int or amount_cents < 1 or not reason.strip() or len(reason.strip()) > 240:
        raise ValidationError("Enter a valid refund amount and reason.")
    standalone = attempt.order.purpose in (PaymentRequest.PURPOSE, RecurringInvoice.PURPOSE)
    if (type(reduction_cents) is not int or not 0 <= reduction_cents <= amount_cents
            or (not standalone and reduction_cents and attempt.account.provider != "square")):
        raise ValidationError("Invalid refund price reduction.")
    existing = Refund.objects.filter(key=key).first()
    if existing:
        if (existing.attempt_id, existing.amount_cents, existing.reason, existing.actor_id, existing.reduction_cents) != (
                attempt.pk, amount_cents, reason.strip(), actor.pk, reduction_cents):
            raise ValidationError("This refund request was already used with different details.")
        return existing
    if standalone:
        if (attempt.order.attempts.filter(state__in=PaymentAttempt.ACTIVE).exists()
                or Refund.objects.filter(attempt__order=attempt.order, state__in=Refund.ACTIVE).exists()):
            raise ValidationError("Wait for the payment or refund in progress.")
        amounts = totals(attempt.order)
        # A second tab may still show a balance from before another partial refund.
        if expected_net_cents is not None and amounts["net_cents"] != expected_net_cents:
            raise ValidationError("The balance changed. Review the bill before refunding.")
        excess = max(0, amounts["net_cents"] - amounts["total_cents"])
        # Never silently switch between returning an overpayment and lowering a bill.
        if excess and (reduction_cents or amount_cents > excess):
            raise ValidationError("Return the excess payment first.")
        if not excess and reduction_cents != amount_cents:
            raise ValidationError("A refund of the original charge must lower the bill.")
    allocated = attempt.refunds.exclude(state__in=["failed", "canceled"]).aggregate(value=Sum("amount_cents"))["value"] or 0
    if amount_cents > attempt.amount_cents - allocated:
        raise ValidationError("Refund exceeds the payment available after completed and pending refunds.")
    return Refund.objects.create(attempt=attempt, key=key, amount_cents=amount_cents, reason=reason.strip(), actor=actor,
        reduction_cents=reduction_cents)


@transaction.atomic
def apply_snapshot(refund, snapshot):
    School.objects.select_for_update().get(pk=refund.attempt.order.school_id)
    PaymentOrder.objects.select_for_update().get(pk=refund.attempt.order_id)
    refund = Refund.objects.select_for_update(of=("self",)).select_related("attempt__order__account").get(pk=refund.pk)
    attempt, order = refund.attempt, refund.attempt.order
    validate_account(order, new_payment=False)
    metadata = snapshot.get("metadata") or {}
    # Stripe refund objects may omit livemode; its account transport remains test-only.
    wrong_environment = (snapshot.get("livemode") is not (order.environment == "live")
                         if order.account.provider == "square" else snapshot.get("livemode") is True)
    if (attempt.account_id != order.account_id or wrong_environment or snapshot.get("currency") != order.currency
            or type(snapshot.get("amount")) is not int or snapshot["amount"] != refund.amount_cents
            or snapshot.get("payment_intent") != attempt.provider_intent
            or metadata.get("payment_refund") != str(refund.public_id)
            or metadata.get("payment_order") != str(order.public_id)
            or snapshot.get("status") not in {"pending", "requires_action", "succeeded", "failed", "canceled"}
            or not isinstance(snapshot.get("id"), str) or not snapshot["id"] or len(snapshot["id"]) > 100
            or (order.account.provider == "stripe" and not snapshot["id"].startswith("re_"))
            or (refund.provider_refund and refund.provider_refund != snapshot["id"])):
        raise ValidationError("Refund does not match its approved payment, amount or identity.")
    if Refund.objects.filter(provider_refund=snapshot["id"]).exclude(pk=refund.pk).exists():
        raise ValidationError("Provider refund is already bound to another request.")
    if refund.state in {"succeeded", "failed", "canceled"}:
        if refund.state != snapshot["status"]:
            raise ValidationError("Terminal refund state changed; operator investigation is required.")
        return refund
    refund.provider_refund, refund.state = snapshot["id"], snapshot["status"]
    if refund.state == "succeeded" and not refund.entry_id:
        refund.entry = LedgerEntry.objects.create(order=order, school_id=order.school_id, environment=order.environment,
            key=refund.public_id, kind="refund", channel=order.account.provider, amount_cents=refund.amount_cents, reference=snapshot["id"])
    refund.save(update_fields=["provider_refund", "state", "entry"])
    return refund


def claim_submission(current):
    # A slow account lookup may outlive the worker lease. Commit uncertainty
    # exactly once, before sending; any subsequent recovery is a lookup.
    if not Refund.objects.filter(pk=current.pk, lease_token=current.lease_token, lease_until__gt=timezone.now(),
                                 state="queued", submitted_at=None).update(submitted_at=timezone.now(), state="unknown"):
        raise ValidationError("Refund submission is no longer available.")


def process(refund, *, force=False, retry_submission=False, interactive=False, retry_cap_minutes=None):
    def operation(current):
        validate_account(current.attempt.order, new_payment=False)
        if current.attempt.order.purpose == RecurringInvoice.PURPOSE:
            raise ValidationError("Synthetic invoices have no refund transport.")
        if current.attempt.account_id != current.attempt.order.account_id:
            raise ValidationError("Payment account binding changed.")
        if current.state not in Refund.ACTIVE:
            return
        if retry_submission and current.attempt.account.provider != "square":
            raise ValidationError("Submission retries are only supported for Square refunds.")
        if not current.submitted_at:
            claim_submission(current)
            snapshot = gateway(current.attempt.account).create_order_refund(current)
        elif retry_submission and current.state == "unknown" and not current.provider_refund:
            # Replay the original approved request and UUID, never approve a second refund.
            snapshot = gateway(current.attempt.account).create_order_refund(current)
        else:
            snapshot = gateway(current.attempt.account).retrieve_order_refund(current)
        apply_snapshot(current, snapshot)
    recent_booking = (interactive and refund.attempt.account.provider == "square"
        and refund.attempt.order.purpose == "booking"
        and (refund.submitted_at or refund.created_at) > timezone.now() - timedelta(minutes=2))
    return recovery.run(refund, operation, force=force, minimum_interval=5 if recent_booking else 30,
                        retry_cap_minutes=retry_cap_minutes)
