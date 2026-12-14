"""Cutover only authorizes new operational notices, never money or backfill."""
from django.utils import timezone


def allowed(item, *, event_at=None):
    order = item.order
    if not order.import_restricted:
        return True
    start = order.import_notifications_from
    return bool(order.import_source and order.import_reference and start
        and order.environment == "live" and not item.profile.school.is_demo
        and order.school_id == item.profile.school_id
        and start <= timezone.now() and (event_at is None or event_at >= start))


def allowed_message(item, message):
    if not item.order.import_restricted:
        return True
    from . import appointment_reminders, booking_update_notifications, reservation_cancellation
    from .reservation_email import MANUAL_KINDS
    from .session_notifications import KINDS
    return (message.notice_kind in {appointment_reminders.KIND, booking_update_notifications.KIND,
            reservation_cancellation.KIND, *KINDS, *MANUAL_KINDS}
        and message.notice_kind != "manual_payment" and not message.document_snapshot
        and not any(a.get("kind") == "payment" for a in message.email_layout.get("actions", []))
        and allowed(item, event_at=message.created_at))
