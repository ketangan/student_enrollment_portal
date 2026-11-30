"""Opt-in timed appointment notices using the reservation outbox and templates."""
from datetime import timedelta

from django.utils import timezone

from core.payments.service import totals
from core.models import SchoolEmailTemplate
from . import booking_email_templates, messaging
from .capabilities import has_capability
from .lessons import digest
from .message_models import BookingMessage

KIND = "appointment"
EVENTS = ("party_appointment_reminder", "workshop_appointment_reminder")


def eligible(item):
    profile = item.profile
    if not (profile.enabled and profile.appointment_reminders_enabled
            and item.state == "confirmed" and item.starts_at > timezone.now()):
        return False
    capability = "parties" if item.party_request_id else "workshops"
    if not (item.party_request_id or item.workshop_request_id) or not has_capability(profile, capability):
        return False
    due = item.starts_at - timedelta(hours=24)
    # Short-notice bookings already receive a confirmation; do not send both together.
    return item.created_at < due <= timezone.now()


def delivery_allowed(item):
    from .party_notifications import live_enabled
    from .reservation_email import demo_delivery_enabled
    if item.profile.school.is_demo:
        return (item.order.environment == "test" and demo_delivery_enabled(item.profile)
            and item.created_at >= item.profile.demo_notifications_since)
    return item.order.environment == "live" and live_enabled(item.profile)


def recipient(item):
    return item.party_request.organizer_email if item.party_request_id else item.workshop_request.purchaser_email


def signature(item):
    money = totals(item.order)
    return digest({"start": item.starts_at.isoformat(), "end": item.ends_at.isoformat(),
        "recipient": recipient(item), "quantity": item.quantity, "room": item.room_id,
        "total": str(money["total"]), "balance": str(money["outstanding"])})


def group_key(item):
    return f"appointment:{item.public_id}:{int(item.starts_at.timestamp())}"


def template_disabled(item):
    event = EVENTS[0] if item.party_request_id else EVENTS[1]
    return SchoolEmailTemplate.objects.filter(school_id=item.profile.school_id, purpose="bookings",
        booking_event=event, is_active=False).exists()


def deliverable(message, item):
    return (message.profile_id == item.profile_id and eligible(item)
        and not template_disabled(item)
        and message.recipient == recipient(item) and message.notice_signature == signature(item))


def capture(item):
    """Caller holds the profile lock, shared with reservation edits and outbox claims."""
    if not eligible(item) or template_disabled(item):
        return None
    group = group_key(item)
    # Never resend an accepted/uncertain notice because its wording or balance changed.
    existing = BookingMessage.objects.filter(profile=item.profile, group_key=group)
    if existing.filter(state__in=["sent", "simulated", "sending", "uncertain"]).exists():
        return None
    stamp = signature(item)
    key = f"{group}:{stamp}"
    if (message := existing.filter(event_key=key).first()):
        if message.state == "draft" and delivery_allowed(item):
            message.state = "queued"
            message.save(update_fields=["state"])
        return message
    event = EVENTS[0] if item.party_request_id else EVENTS[1]
    booking_email_templates.seed_defaults(item.profile, events=(event,))
    template = booking_email_templates.default_template(item.profile.school, event)
    data = booking_email_templates.payload(item, event, template.subject, template.body)
    message = messaging.capture(item.profile, event_key=key, group_key=group,
        recipient=recipient(item), **data)
    message.reservation = item
    message.notice_kind, message.notice_signature = KIND, stamp
    if delivery_allowed(item):
        message.state = "queued"
    message.save()
    return message
