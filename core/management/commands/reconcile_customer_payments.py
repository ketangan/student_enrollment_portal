"""Isolated Payments recovery only. No scheduling, application fees or platform billing."""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, F, Max, Min, Q
from django.utils import timezone

from core.payments import recurring, recurring_operations as operations, recurring_stripe, recovery, refunds, requests
from core.payments.accounts import customer_scope
from core.payments.models import (
    PaymentAttempt, PaymentRequest, RecurringAgreement, RecurringEvent, RecurringInvoice, RecurringReview, Refund,
)
from core.services import billing_stripe as gateway


STOPPING = Q(cancel_requested_at__isnull=False, cancel_at=None, ended_at=None)


def outstanding():
    agreements = RecurringAgreement.objects.filter(
        school__is_demo=True, setup_key__isnull=False, account__provider="stripe",
        account__scope=customer_scope(), account__environment="test",
    )
    # An ended subscription can still have unpaid invoices. Recheck through the
    # final settlement window; late events are processed regardless of age.
    unpaid = RecurringInvoice.objects.filter(paid_at=None).values("agreement_id")
    agreements = agreements.filter(
        Q(ended_at=None) | Q(ended_at__gte=timezone.now() - timedelta(days=2), authorization__isnull=False)
        | Q(pk__in=unpaid) | Q(recovery_failures__gt=0)
    )
    attempts = PaymentAttempt.objects.filter(
        order__purpose=PaymentRequest.PURPOSE, order__environment="test", order__school__is_demo=True,
        state__in=PaymentAttempt.ACTIVE, account__scope=customer_scope(),
    )
    pending = Refund.objects.filter(
        attempt__order__purpose__in=[PaymentRequest.PURPOSE, RecurringInvoice.PURPOSE],
        attempt__order__environment="test", attempt__order__school__is_demo=True, state__in=Refund.ACTIVE,
        attempt__account__scope=customer_scope(),
    )
    return (
        ("stops", agreements.filter(STOPPING), "cancel_requested_at"),
        ("refunds", pending, "created_at"),
        ("events", RecurringEvent.objects.filter(processed_at=None), "received_at"),
        ("attempts", attempts, "created_at"),
        ("agreements", agreements.exclude(STOPPING), "setup_at"),
    )


def status():
    now = timezone.now()
    for name, records, start in outstanding():
        oldest = records.aggregate(value=Min(start))["value"]
        age = int((now - oldest).total_seconds() // 60) if oldest else 0
        overdue = records.filter(Q(next_check_at__lt=now - timedelta(minutes=15))
            | Q(next_check_at=None, **{start + "__lt": now - timedelta(minutes=15)}))
        yield (f"{name}: total={records.count()} oldest_minutes={age} overdue={overdue.count()} "
               f"errors={records.filter(recovery_failures__gt=0).count()} "
               f"repeated_failures={records.filter(recovery_failures__gte=6).count()}")
    reviews = RecurringReview.objects.filter(agreement__school__is_demo=True, acknowledged_at=None)
    active = RecurringAgreement.objects.filter(school__is_demo=True, authorization__isnull=False, ended_at=None)
    missing = gaps = 0
    for first, last, stop, count in active.annotate(
            last=Max("invoices__period_start"), periods=Count("invoices")).values_list(
            "first_charge", "last", "cancel_at", "periods").iterator():
        if last and (last.year - first.year) * 12 + last.month - first.month + 1 > count:
            gaps += 1
        due = recurring._next(first, last) if last else first
        if due < now.date() and (not stop or due < stop.date()):
            missing += 1
    stale = RecurringAgreement.objects.filter(school__is_demo=True, setup_at__lt=now - timedelta(hours=2),
                                              authorization=None, ended_at=None)
    yield (f"unacknowledged_reviews={reviews.count()} stale_setups={stale.count()} "
           f"missing_latest_invoice={missing} earlier_gaps={gaps}")


def process(row, respond):
    if isinstance(row, RecurringAgreement):
        return operations.check_agreement(row, respond)
    if isinstance(row, RecurringEvent):
        return operations.process_delivery(row, respond)
    if isinstance(row, PaymentAttempt):
        return requests.recover_attempt(row)
    if row.attempt.order.purpose == RecurringInvoice.PURPOSE:
        return recurring_stripe.process_refund(row.public_id, respond=respond)
    return refunds.process(row, retry_cap_minutes=60)


class Command(BaseCommand):
    help = "Check existing test payments. Never start a new checkout or retry a charge."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=10, help="Maximum checks per queue.")
        parser.add_argument("--status", action="store_true", help="Read-only counts; no provider calls.")

    def handle(self, *args, **options):
        limit = options["limit"]
        if not customer_scope() or not 1 <= limit <= 100:
            raise CommandError("Only isolated payments with a limit of 1 to 100 are supported.")
        if not options["status"]:
            respond = gateway.customer_transport()
            try:
                if not operations.configured_merchant():
                    raise CommandError
                recurring_stripe._merchant_api(respond)
            except Exception:
                for line in status():
                    self.stdout.write(line)
                raise CommandError("Cannot verify the isolated test account. No payments checked.") from None
            for name, records, _ in outstanding():
                due = recovery.due_records(records.model, keep_retrying=True).filter(pk__in=records)
                if records.model == RecurringAgreement:
                    due = due.select_related("authorization")
                checked = verified = 0
                for row in due.order_by(F("next_check_at").asc(nulls_first=True), "pk")[:limit]:
                    checked += 1
                    verified += bool(process(row, respond))
                self.stdout.write(f"{name}: checked={checked} verified={verified}")
        for line in status():
            self.stdout.write(line)
