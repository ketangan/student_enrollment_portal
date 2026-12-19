"""Explicitly enabled hosted demo trial receipts through the shared booking outbox."""
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.html import format_html

from core.services.email_branding import brand
from core.services.portal_environment import deployment_environment
from . import messaging
from .appointment_models import LessonBookingNotice
from .message_models import BookingMessage
from .models import SchedulingProfile
from .school_navigation import workflow_policy


def eligible_profile(profile):
    return (deployment_environment() == 'demo' and not settings.DEBUG
        and profile.school.is_demo and profile.school.is_active and profile.school.allows_email()
        and profile.enabled and profile.lessons_enabled
        and workflow_policy(profile.school)['demo_trial_checkout'])


def enabled(profile):
    return eligible_profile(profile) and profile.school.automatic_email_preferences.get('trial_updates') is True


def eligible_notice(notice):
    booking = notice.booking
    return (notice.event_key in {'confirmed', 'payment_review'} and booking.intake_id
        and booking.order_id and booking.order.environment == 'test'
        and booking.order.school_id == booking.series.profile.school_id
        and booking.order.purpose == 'lesson_booking')


def payload(notice):
    if not eligible_notice(notice):
        return {'subject': notice.subject, 'body': notice.body}
    booking = notice.booking
    series = booking.series
    item = booking.booked_occurrence
    snapshot = booking.booked_snapshot
    from .terminology import staff_terms
    stamp = item.starts_at.astimezone(ZoneInfo(snapshot['timezone']))
    end = item.ends_at.astimezone(stamp.tzinfo)
    text = ('Your trial lesson is booked.' if notice.event_key == 'confirmed' else
        'Your payment was received, but this time could not be confirmed. Please contact the school.')
    # No browser-bound receipt URL: it cannot be opened from another email client.
    return {'subject': notice.subject, 'body': str(format_html('<p>Hi {},</p><p>{}</p>', booking.contact_name, text)),
        'email_layout': {**brand(series.profile.school), 'heading': notice.subject,
            'details': [('Student', snapshot['student']), ('Instrument', snapshot.get('subject', series.service.subject)),
                (staff_terms(series.profile.school)['singular'], snapshot['teacher']), ('Location', snapshot['location']),
                ('Date', stamp.strftime('%A, %B %d, %Y')),
                ('Time', f'{stamp:%I:%M %p} - {end:%I:%M %p %Z}')],
            'paragraphs': [], 'actions': []}}


def deliverable(message):
    notice = LessonBookingNotice.objects.filter(delivery=message).select_related(
        'booking__series__profile__school', 'booking__order').first()
    if not notice or not eligible_notice(notice):
        return False
    booking = notice.booking
    expected = 'scheduled' if notice.event_key == 'confirmed' else 'review'
    return (enabled(booking.series.profile) and message.profile_id == booking.series.profile_id
        and booking.series.profile.school.allows_notification('trial_updates', notice.created_at)
        and notice.recipient == message.recipient == booking.contact_email
        and booking.booking_state == expected
        and (expected == 'review' or booking.booked_occurrence.starts_at > timezone.now()))


@transaction.atomic
def claim(profile_id):
    profile = SchedulingProfile.objects.select_for_update().select_related('school').get(pk=profile_id)
    if not enabled(profile):
        return None
    messaging.recover_stalled(profile)
    notices = LessonBookingNotice.objects.filter(booking__series__profile=profile,
        booking__intake__isnull=False, event_key__in=['confirmed', 'payment_review'])
    candidates = BookingMessage.objects.filter(profile=profile, pk__in=notices.values('delivery_id'),
        state__in=['queued', 'retry'], next_attempt_at__lte=timezone.now(), attempts__lt=5)
    return messaging.claim_candidate(profile, candidates)


def process(profile_id, limit=20):
    from .party_notifications import process_external
    return process_external(profile_id, limit, claim_message=claim, eligible=deliverable)
