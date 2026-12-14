"""Workshop schedule notices use the existing booking outbox and mail worker."""
from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils import timezone

from . import import_notifications
from . import messaging, workshop_notifications
from .lessons import digest
from .message_models import BookingMessage

KINDS = {"rescheduled", "canceled"}


def delivery_enabled(item):
    if not import_notifications.allowed(item):
        return False
    if item.profile.notification_preferences:
        from .reservation_email import external_delivery_allowed
        return external_delivery_allowed(item)
    from .party_notifications import live_enabled
    from .reservation_email import demo_confirmation_allowed
    return (workshop_notifications.enabled(item.profile)
        and ((live_enabled(item.profile) and item.order.environment == "live") or demo_confirmation_allowed(item)))


def signature(item):
    return digest({"booking": workshop_notifications.signature(item), "state": item.state})


def deliverable(message, item):
    from .notification_preferences import staff_available
    return (message.notice_kind in KINDS and staff_available(item.profile, 'workshop')
        and message.profile_id == item.profile_id and message.notice_signature == signature(item)
        and message.recipient == item.workshop_request.purchaser_email
        and (item.state == "canceled" if message.notice_kind == "canceled" else item.state == "confirmed"))


def content(item, kind, before, *, refund_requested=False, customer_message="", notification_template=None):
    """Build the same recipient-specific payload for review and outbox capture."""
    source, school = item.workshop_request, item.profile.school
    zone = ZoneInfo(source.session.offering.location.timezone_name)
    def when(value):
        return timezone.localtime(value, zone).strftime("%B %d, %Y at %I:%M %p %Z")
    title = "Your workshop has been canceled" if kind == "canceled" else "Your workshop time has changed"
    lines = [f"Hi {source.purchaser_name},", "", title + ".", source.session.offering.name,
        source.session.offering.location.name, f"Previous time: {when(datetime.fromisoformat(before['start']))}"]
    if kind == "rescheduled":
        lines.extend([f"New time: {when(item.starts_at)}", f"Ends: {when(item.ends_at)}",
            f"Room: {item.room.name}" if item.room else "", f"Participants: {item.quantity}",
            "Your agreed price and payments have not changed."])
    elif refund_requested:
        lines.append("A refund has been requested to the original payment method. Processing time depends on the payment provider.")
    if customer_message:
        lines.extend(["", customer_message])
    lines.extend(["", "Please contact the studio with any questions."])
    if school.is_demo:
        lines.extend(["", "This is a test booking, not a real reservation."])
    subject = f"{'[Demo] ' if school.is_demo else ''}{school.display_name or school.slug}: {title}"[:200]
    from .booking_email_templates import payload
    return payload(item, kind, subject, "\n".join(lines), before=before,
        refund_requested=refund_requested, customer_message=customer_message, notification_template=notification_template)


def capture(item, kind, before, key, *, refund_requested=False, customer_message="", notification_template=None):
    from .notification_preferences import staff_available
    if not import_notifications.allowed(item) or not staff_available(item.profile, 'workshop'):
        return
    stamp = signature(item)
    event_key = f"session:{key}:{item.public_id}:{kind}"
    existing = BookingMessage.objects.filter(profile=item.profile, event_key=event_key).first()
    if existing:
        return existing
    message = messaging.capture(item.profile, event_key=event_key,
        group_key=f"workshop:{item.public_id}:confirmation", recipient=item.workshop_request.purchaser_email,
        **content(item, kind, before, refund_requested=refund_requested, customer_message=customer_message,
            notification_template=notification_template))
    message.reservation, message.notice_kind, message.notice_signature = item, kind, stamp
    if delivery_enabled(item):
        message.state = "queued"
    message.save()
    # The maintenance confirmation sweep must not add a second email for this move.
    item.snapshot["workshop_update_signature"] = workshop_notifications.signature(item)
    item.save(update_fields=["snapshot"])
    return message
