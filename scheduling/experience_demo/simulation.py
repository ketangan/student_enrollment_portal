"""Demo-only synthetic settlement and reversal."""
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404

from scheduling import reservations
from scheduling.models import Reservation, SchedulingMembership, SchedulingProfile
from .config import available


def actor(profile, config):
    member = get_object_or_404(SchedulingMembership.objects.select_related("user"), profile=profile,
        user__username=config["owner"], user__is_active=True, user__is_superuser=False, is_active=True, role="owner")
    return member.user


@transaction.atomic
def simulate(profile, item, config, action):
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    profile.refresh_from_db()
    if not available(profile):
        raise Http404
    reservation = Reservation.objects.select_related("order").get(workshop_request=item, profile=profile)
    if reservation.order.account_id:
        raise ValidationError("Stripe bookings require a verified Stripe payment, not a simulated result.")
    user = actor(profile, config)
    if action == "complete":
        if reservation.state == "canceled":
            raise ValidationError("This booking was canceled. Start a new booking.")
        if reservation.state not in ("confirmed", "completed"):
            reservations.ensure_capacity(reservation)
        return reservations.settle_offline(user, profile.school.slug, reservation.public_id,
            customer_checkout=True, key=uuid.uuid5(item.public_id, "local-demo-success"), kind="payment",
            amount_cents=reservation.order.deposit_cents or reservation.order.total_cents, reference=f"DEMO-NO-MONEY-{item.public_id}")
    if action == "abandon":
        if reservation.state in ("confirmed", "completed"):
            raise ValidationError("A confirmed booking cannot be abandoned from checkout.")
        return reservations.cancel_reservation(user, profile.school.slug, reservation.public_id, customer_checkout=True)
    raise ValidationError("Choose a supported demo action.")


def has_simulated_payment(profile, reservation):
    """Only the exact local demo receipt is eligible for a simulated refund."""
    if not available(profile) or reservation.order.account_id or not reservation.workshop_request_id:
        return False
    source = reservation.workshop_request
    return bool("experience_demo" in source.session_snapshot
        and reservation.order.entries.filter(kind="payment").count() == 1
        and reservation.order.entries.filter(kind="payment", channel="offline",
            key=uuid.uuid5(source.public_id, "local-demo-success"),
            reference=f"DEMO-NO-MONEY-{source.public_id}",
            amount_cents=reservation.order.deposit_cents or reservation.order.total_cents).exists())


def refund_simulated_payment(user, profile, reservation, key):
    from core.payments import service as payments
    if reservation.state != "canceled" or not has_simulated_payment(profile, reservation):
        raise ValidationError("Only canceled local demo bookings can receive a simulated refund.")
    return payments.record_offline(order=reservation.order, actor=user,
        key=uuid.uuid5(key, "local-demo-refund"), kind="refund",
        amount_cents=payments.totals(reservation.order)["net_cents"],
        reference=f"DEMO-NO-MONEY-REFUND-{reservation.public_id}")
