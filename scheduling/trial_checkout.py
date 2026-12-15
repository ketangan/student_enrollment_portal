"""Lesson capacity adapter for the existing account-bound sandbox checkout."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.payments import checkout, recovery, service
from core.payments.models import PaymentAccount, PaymentAttempt
from core.services import billing_stripe
from core.services.portal_environment import deployment_environment, require_deployment_school
from .appointment_models import LessonBooking
from .models import SchedulingProfile


def payment_account(school):
    from .trial_intake import require_enabled
    require_enabled(school)
    account = PaymentAccount.objects.filter(school=school, provider='stripe', environment='test',
        scope='platform_demo', enabled=True).first()
    from django.conf import settings
    if (not account or not billing_stripe.merchant_test_checkout_ready()
            or not settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG.startswith('pmc_')):
        raise ValidationError('Test checkout is not connected yet. Your inquiry is saved; no lesson or payment has been booked.')
    from core.payments.accounts import validate_scope
    validate_scope(account)
    return account


def validate_order(order):
    require_deployment_school(order.school)
    if (deployment_environment() == 'production' or not order.school.is_demo
            or order.purpose != 'lesson_booking' or order.environment != 'test'
            or not order.account_id or order.account.provider != 'stripe'
            or order.account.environment != 'test' or order.account.scope != 'platform_demo'):
        raise ValidationError('Trial checkout requires an isolated sandbox account.')
    checkout.validate_account(order, new_payment=False)


def _locked_booking(order):
    booking = LessonBooking.objects.select_related('series__profile__school', 'order__account').get(order=order)
    SchedulingProfile.objects.select_for_update().get(pk=booking.series.profile_id)
    booking.refresh_from_db()
    validate_order(booking.order)
    return booking


@transaction.atomic
def prepare(booking, return_url):
    from . import trial_intake
    from .lessons import plan_dates
    booking = _locked_booking(booking.order)
    trial_intake.require_enabled(booking.series.profile.school)
    item = booking.booked_occurrence
    if not booking.series.profile.enabled or not booking.series.profile.lessons_enabled:
        raise ValidationError('Trial booking is unavailable.')
    active = booking.order.attempts.filter(state__in=PaymentAttempt.ACTIVE).exists()
    if booking.booking_state != 'held' or (booking.hold_until <= timezone.now() and not active):
        raise ValidationError('This time is no longer held. Please start the trial form again.')
    from .trial_sessions import enabled
    session_based = enabled(booking.series.profile)
    if session_based and item.starts_at <= timezone.now():
        raise ValidationError('This trial has already started. Choose another session.')
    if not session_based and item.starts_at < timezone.now() + timedelta(minutes=40):
        raise ValidationError('Choose a later time; checkout closes 40 minutes before a lesson.')
    if not active:
        wall = item.starts_at.astimezone(ZoneInfo(booking.series.snapshot['timezone'])).replace(tzinfo=None)
        data = dict(service=booking.series.service, teacher=booking.series.teacher, location=booking.series.location,
            room=booking.series.room, student=booking.booked_student)
        row = plan_dates(data, [wall], duration_minutes=booking.series.snapshot['duration_minutes'], exclude_ids=[item.pk])[0]
        if row['state'] != 'scheduled':
            raise ValidationError('This time is no longer available. Please contact the school.')
    attempt = checkout.prepare_attempt(booking.order, return_url=return_url)
    booking.hold_until = max(booking.hold_until, attempt.expires_at)
    booking.save(update_fields=['hold_until'])
    if booking.claim_id:
        booking.claim.hold_until = booking.hold_until
        booking.claim.save(update_fields=['hold_until'])
    return attempt


def _settle(booking, attempt):
    from .appointments import save_notice
    from .lessons import plan_dates, audit
    if booking.claim_id:
        return _settle_claim(booking, attempt)
    item = booking.booked_occurrence
    if attempt.state == 'paid' and item.state not in ('scheduled', 'review'):
        wall = item.starts_at.astimezone(ZoneInfo(booking.series.snapshot['timezone'])).replace(tzinfo=None)
        data = dict(service=booking.series.service, teacher=booking.series.teacher, location=booking.series.location,
            room=booking.series.room, student=booking.series.student)
        try:
            row = plan_dates(data, [wall], duration_minutes=booking.series.snapshot['duration_minutes'], exclude_ids=[item.pk])[0]
            valid = (item.state != 'canceled' and row['state'] == 'scheduled'
                and service.totals(booking.order)['net_cents'] == booking.order.total_cents)
        except ValidationError:
            valid = False
        item.state = 'scheduled' if valid else 'review'
        item.save(update_fields=['state'])
        save_notice(booking, 'confirmed' if valid else 'payment_review',
            'Trial lesson confirmed' if valid else 'Trial payment received - please contact the school')
        audit(None, booking.series.profile, booking, 'change', {'trial_checkout': item.state}, actor_type="system")
    elif attempt.state == 'expired' and item.state == 'held':
        item.state = 'expired'
        item.save(update_fields=['state'])


def _settle_claim(booking, attempt):
    from .appointments import save_notice
    from .lessons import plan_dates, audit
    claim, item = booking.claim, booking.booked_occurrence
    if attempt.state == 'paid' and claim.state not in ('confirmed', 'review') and not claim.snapshot.get('payment_review'):
        wall = item.starts_at.astimezone(ZoneInfo(booking.booked_snapshot['timezone'])).replace(tzinfo=None)
        data = dict(service=booking.series.service, teacher=booking.series.teacher,
            location=booking.series.location, room=booking.series.room, student=claim.student)
        try:
            row = plan_dates(data, [wall], duration_minutes=booking.booked_snapshot['duration_minutes'],
                exclude_ids=[item.pk])[0]
            valid = (claim.state == 'held' and item.state == 'held' and item.student_id == claim.student_id
                and row['state'] == 'scheduled' and service.totals(booking.order)['net_cents'] == booking.order.total_cents)
        except ValidationError:
            valid = False
        if claim.state == 'held':
            claim.state = 'confirmed' if valid else 'review'
            item.state = 'scheduled' if valid else 'review'
            item.version += 1
            item.save(update_fields=['state', 'version'])
        if not valid:
            # A released slot may belong to another customer. Keep their session
            # untouched, retain this customer's money and require manual review.
            claim.snapshot = {**claim.snapshot, 'payment_review': True}
        claim.save(update_fields=['state', 'snapshot'])
        save_notice(booking, 'confirmed' if valid else 'payment_review',
            'Trial lesson confirmed' if valid else 'Trial payment received - please contact the school')
        audit(None, booking.series.profile, booking, 'change', {'trial_checkout': claim.state}, actor_type="system")
    elif attempt.state == 'expired' and claim.state == 'held':
        claim.state = 'released'
        claim.save(update_fields=['state'])
        if item.state == 'held' and item.student_id == claim.student_id:
            item.state, item.student_id = 'scheduled', None
            item.version += 1
            item.save(update_fields=['state', 'student', 'version'])


@transaction.atomic
def settle_snapshot(attempt, snapshot):
    booking = _locked_booking(attempt.order)
    attempt = checkout.apply_snapshot(attempt, snapshot)
    _settle(booking, attempt)


@transaction.atomic
def settle_event(event):
    attempt = checkout.event_attempt(event)
    if attempt is None:
        return
    booking = _locked_booking(attempt.order)
    attempt = checkout.apply_event(event)
    _settle(booking, attempt)


def recover_attempt(attempt, *, force=False):
    def operation(current):
        validate_order(current.order)
        if current.account_id != current.order.account_id:
            raise ValidationError('Trial payment account changed.')
        if current.state not in PaymentAttempt.ACTIVE:
            return
        snapshot = billing_stripe.retrieve_order_checkout(current)
        checkout._validate_session(current, snapshot)
        if snapshot.get('status') == 'open' and (current.close_requested or current.expires_at <= timezone.now()):
            snapshot = billing_stripe.expire_order_checkout(current, snapshot['id'])
        settle_snapshot(current, snapshot)
    return recovery.run(attempt, operation, force=force)
