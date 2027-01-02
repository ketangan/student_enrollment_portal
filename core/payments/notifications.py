"""Record one-time declines separately from booking failure alerts."""
from datetime import datetime, timezone

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone as clock
from core.models import School
from core.services.payment_notifications import queue_payment_notice
from .accounts import matches_event_account


def notify_booking_failure(event, *, customer=False):
    if event.get("type") != "payment_intent.payment_failed":
        return False
    from core.payments.models import PaymentAttempt, PaymentRequest
    intent = event["data"]["object"]
    metadata = intent.get("metadata") or {}
    if not metadata.get("payment_attempt"):
        return True
    try:
        attempt = PaymentAttempt.objects.select_related("order__school", "account").get(
            public_id=metadata["payment_attempt"])
    except (PaymentAttempt.DoesNotExist, ValueError) as exc:
        raise ValidationError("Unknown booking payment") from exc
    order = attempt.order
    if attempt.collection_method == "invoice":
        return False  # Invoice evidence must never trigger booking mail.
    if (not matches_event_account(attempt.account, event, customer=customer) or event.get("livemode") is not False
            or (customer and order.purpose != PaymentRequest.PURPOSE)
            or intent.get("livemode") is not False or order.environment != "test"
            or attempt.account_id != order.account_id or attempt.account.school_id != order.school_id
            or metadata.get("payment_order") != str(order.public_id) or metadata.get("purpose") != order.purpose
            or intent.get("amount") != attempt.amount_cents or intent.get("currency") != order.currency
            or not intent.get("id") or not event.get("id")):
        raise ValidationError("Booking payment binding mismatch")
    if order.purpose == PaymentRequest.PURPOSE:
        _record_decline(attempt, event)
        return True  # A decline is not proof the checkout has closed.
    queue_payment_notice(key=f"booking:{order.merchant_reference}:{event['id']}", school=order.school,
        kind="Booking payment failed", reference=intent["id"], amount=attempt.amount_cents,
        currency=order.currency, livemode=False,
        detail="Parent payment. Reservation and school access are unchanged; the customer may retry.")
    return True


@transaction.atomic
def _record_decline(attempt, event):
    from .checkout import validate_account
    from .models import ProviderEventReceipt
    School.objects.select_for_update().get(pk=attempt.order.school_id)
    validate_account(attempt.order, new_payment=False)
    if not isinstance(event["id"], str) or not event["id"].startswith("evt_") or len(event["id"]) > 100:
        raise ValidationError("Invalid event reference.")
    created = event.get("created")
    received = clock.now()
    if type(created) is not int or not 0 < created <= int(received.timestamp()) + 300:
        raise ValidationError("Invalid event time.")
    receipt, _ = ProviderEventReceipt.objects.get_or_create(
        account=attempt.account, environment="test", event_id=event["id"],
        defaults={"attempt": attempt, "event_type": event["type"],
                  "occurred_at": min(received, datetime.fromtimestamp(created, timezone.utc))})
    if receipt.attempt_id != attempt.pk or receipt.event_type != event["type"]:
        raise ValidationError("Payment event reference already in use.")
