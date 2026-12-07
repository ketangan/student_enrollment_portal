"""Occurrence inventory adapter for the existing public lesson checkout."""
from copy import copy
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.utils import timezone

from core.payments.models import PaymentAttempt
from .lesson_models import LessonOccurrence
from .session_claim_models import TrialSessionClaim
from .school_navigation import workflow_policy


def enabled(profile):
    return workflow_policy(profile.school)['open_trial_booking']


def booking_for_occurrence(item):
    from .appointment_models import LessonBooking
    ids = [item.pk]
    while True:
        previous = LessonOccurrence.objects.filter(replacement_id=ids[-1]).values_list('pk', flat=True).first()
        if previous is None:
            break
        ids.append(previous)
    return LessonBooking.objects.filter(claim__occurrence_id__in=ids,
        claim__state__in=TrialSessionClaim.ACTIVE_STATES).select_related('claim', 'order').first()


def inventory(offer, start, end):
    from .session_trial_catalog import open_occurrences
    return open_occurrences(offer.profile).filter(series_id__in=offer.series_ids,
        starts_at__gte=start, starts_at__lt=end).select_related('series__profile__school',
            'series__service__program', 'series__teacher', 'series__location', 'series__room').order_by('starts_at', 'pk')


def row_for(offer, item, student=None, calendar=None):
    from .appointments import slot_data
    from .lessons import SlotCalendar, plan_dates
    from .session_trial_catalog import SessionTrial
    if item.series.room_id != offer.series.room_id:
        calendar = None
    offer = SessionTrial(item.series, offer.last_day)
    if item.ends_at - item.starts_at != timedelta(minutes=offer.lesson_duration):
        raise ValidationError('This session duration has changed. Choose a time again.')
    data = slot_data(offer, student)
    calendar = copy(calendar) if calendar else SlotCalendar(data, item.starts_at, item.ends_at)
    calendar.lessons = [other for other in calendar.lessons if other.pk != item.pk]
    wall = item.starts_at.astimezone(ZoneInfo(offer.location.timezone_name)).replace(tzinfo=None)
    row = plan_dates(data, [wall], calendar=calendar)[0]
    return {**row, 'occurrence_id': item.pk, 'occurrence_version': item.version,
            'session_series': str(item.series.public_id)}


def release_unattempted(profile):
    """Called under the profile inventory lock, never from availability GETs."""
    pending = TrialSessionClaim.objects.filter(occurrence__series__profile=profile,
        state='held', hold_until__lte=timezone.now()).select_related('occurrence', 'order')
    for claim in pending:
        if claim.order_id and (claim.order.attempts.filter(state__in=PaymentAttempt.ACTIVE).exists()
                or claim.order.entries.exists()):
            continue
        claim.state = 'released'
        claim.save(update_fields=['state'])
        item = claim.occurrence
        if item.state == 'held' and item.student_id == claim.student_id:
            item.state, item.student_id = 'scheduled', None
            item.version += 1
            item.save(update_fields=['state', 'student', 'version'])


def claim_booking(offer, row, signed, payload, contact, student, browser_hash, intake, account, online, actor):
    from core.payments import service as payments
    from .appointment_models import LessonBooking
    from .lessons import audit
    item = LessonOccurrence.objects.select_for_update().select_related('series').get(pk=row['occurrence_id'])
    snapshot = {**item.series.snapshot, 'student': student.name, 'household': student.household.name,
        'booking_offer': offer.title, 'booking_price_cents': offer.fee_cents,
        'makeup_eligible': offer.makeup_eligible}
    order = payments.create_order(school=offer.profile.school, purpose='lesson_booking',
        source_key=signed['key'], total_cents=offer.fee_cents, deposit_cents=0,
        description=offer.title, account=account) if offer.fee_cents else None
    until = timezone.now() + timedelta(minutes=15) if online else None
    claim = TrialSessionClaim.objects.create(occurrence=item, student=student, order=order,
        submission_key=signed['key'], submission_digest=payload, snapshot=snapshot,
        state='held' if online else 'confirmed', hold_until=until)
    item.student, item.state = student, 'held' if online else 'scheduled'
    item.version += 1
    item.save(update_fields=['student', 'state', 'version'])
    from .session_trial_catalog import SessionTrial
    booking = LessonBooking.objects.create(offer=None if isinstance(offer, SessionTrial) else offer,
        series=item.series, claim=claim, order=order,
        contact_name=contact['contact_name'], contact_email=contact['contact_email'],
        browser_hash=browser_hash, intake=intake, hold_until=until)
    audit(actor, offer.profile, booking, 'add', {'trial_occurrence': item.pk})
    if not online:
        from .appointments import save_notice
        save_notice(booking, 'confirmed', 'Lesson booked')
    return booking
