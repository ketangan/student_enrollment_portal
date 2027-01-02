"""Isolated and demo payment delivery and recovery. Never store the incoming body."""
from datetime import timedelta

from django.core.exceptions import RequestDataTooBig, ValidationError
from django.db import DatabaseError
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.services import billing_stripe as gateway
from . import recurring, recurring_stripe as adapter, recovery
from .accounts import customer_merchant, isolated_payments
from .models import RecurringEvent


def configured_merchant():
    account = customer_merchant()
    if (callable(gateway.sandbox_transport()) or gateway.customer_test_key()) and recurring._reference(account, "acct_"):
        return account


@csrf_exempt
@require_POST
def recurring_webhook(request):
    merchant = configured_merchant()
    if not merchant or (not isolated_payments() and not gateway.customer_signing_secret()):
        return HttpResponse(status=404)
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > 262144 or len(request.body) > 262144:
            return HttpResponse(status=413)
        event = gateway.construct_recurring_test_event(request.body, request.headers.get("Stripe-Signature", ""))
        kind, reference, created = adapter._event(event)
        if not isinstance(kind, str) or not kind:
            return HttpResponse(status=400)
        if not isolated_payments():
            from . import checkout
            from .notifications import notify_booking_failure
            if kind == "payment_intent.payment_failed":
                notify_booking_failure(event, customer=True)
                return HttpResponse(status=204)
            if kind in adapter.CHECKOUT_EVENTS and event["data"]["object"].get("mode") == "payment":
                checkout.apply_event(event, customer=True)
                return HttpResponse(status=204)
        if kind in adapter.CHECKOUT_EVENTS:
            if event["data"]["object"].get("mode") in ("payment", "setup"):
                return HttpResponse(status=204)
            prefix = "cs_test_"
        elif kind in adapter.INVOICE_EVENTS:
            prefix = "in_"
        elif kind in adapter.SUBSCRIPTION_EVENTS:
            prefix = "sub_"
        else:
            return HttpResponse(status=204)
        if not recurring._reference(reference, prefix):
            return HttpResponse(status=400)
    except DatabaseError:
        return HttpResponse(status=503)
    except (ValidationError, RequestDataTooBig, KeyError, TypeError, AttributeError, ValueError, OverflowError):
        return HttpResponse(status=400)

    try:
        row, _ = RecurringEvent.objects.get_or_create(
            merchant_reference=merchant, event_id=event["id"],
            defaults=dict(event_type=kind, object_reference=reference, occurred_at=created))
    except DatabaseError:
        return HttpResponse(status=503)
    if (row.event_type, row.object_reference, row.occurred_at) != (kind, reference, created):
        return HttpResponse(status=400)
    return HttpResponse(status=204)


def process_delivery(row, respond):
    def verify(current):
        if current.processed_at:
            return
        if current.merchant_reference != configured_merchant():
            raise ValidationError("Check the payment account before retrying.")
        adapter.process_event(current.event_type, current.object_reference, current.occurred_at, respond=respond)
        RecurringEvent.objects.filter(pk=current.pk, lease_token=current.lease_token).update(processed_at=timezone.now())

    return recovery.run(row, verify, retry_cap_minutes=60)


def check_agreement(agreement, respond):
    stopping = agreement.status == "cancel_pending"

    def verify(current):
        # Include older unpaid invoices and overlap the last successful scan.
        since = None
        if current.checked_at and not current.recovery_failures:
            since = current.checked_at - timedelta(days=2)
            if current.invoices.filter(paid_at=None, period_start__lte=since.date()).exists():
                since = None
        adapter.recover(current.school, current.public_id, respond=respond, since=since,
                        retry_cancellation=stopping)
        current.refresh_from_db()
        if current.status == "cancel_pending":
            raise ValidationError("Cancellation not confirmed.")

    return recovery.run(agreement, verify, retry_cap_minutes=15 if stopping else 60,
                        interval=timedelta(minutes=5 if agreement.status == "pending" else 60))
