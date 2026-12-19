"""Workshop confirmations reuse the reservation outbox and delivery worker."""
from zoneinfo import ZoneInfo

from django.utils import timezone

from core.services.url_builder import app_reverse, demo_reverse
from . import messaging, workshop_followup
from .capabilities import has_capability
from .lessons import digest
from .message_models import BookingMessage


def enabled(profile):
    from .notification_preferences import enabled as event_enabled
    return profile.enabled and event_enabled(profile, 'workshop_confirmation') and has_capability(profile, "workshops")


def confirmation_allowed(item):
    from .notification_preferences import event_allowed
    return (item.profile.enabled and has_capability(item.profile, "workshops")
            and item.state == "confirmed" and item.starts_at > timezone.now()
            and item.order.school_id == item.profile.school_id
            and event_allowed(item.profile, "workshop_confirmation", item.created_at))


def signature(item):
    return digest({"start": item.starts_at.isoformat(), "end": item.ends_at.isoformat(),
        "recipient": item.workshop_request.purchaser_email, "quantity": item.quantity, "room": item.room_id})


def deliverable(message, item):
    from . import session_notifications
    if message.notice_kind in session_notifications.KINDS:
        return session_notifications.deliverable(message, item)
    return (confirmation_allowed(item) and item.profile_id == message.profile_id
        and message.notice_kind == "confirmation" and message.recipient == item.workshop_request.purchaser_email
        and message.notice_signature == signature(item))


def capture(item):
    if item.order.import_restricted or not confirmation_allowed(item):
        return
    stamp = signature(item)
    if item.snapshot.get("workshop_update_signature") == stamp:
        return
    key = f"workshop:{item.public_id}:confirmation:{stamp}"
    if BookingMessage.objects.filter(profile=item.profile, event_key=key).exists():
        return
    subject, body = contents(item)
    from .booking_email_templates import payload
    message = messaging.capture(item.profile, event_key=key,
        group_key=f"workshop:{item.public_id}:confirmation", recipient=item.workshop_request.purchaser_email,
        **payload(item, "workshop_confirmation", subject, body))
    message.reservation, message.notice_kind, message.notice_signature = item, "confirmation", stamp
    from .party_notifications import live_enabled
    from .reservation_email import demo_confirmation_allowed
    if (live_enabled(item.profile) and item.order.environment == "live") or demo_confirmation_allowed(item):
        message.state = "queued"
    message.save()
    return message


def contents(item, *, include_guest_link=True):
    source, school = item.workshop_request, item.profile.school
    when = timezone.localtime(item.starts_at, ZoneInfo(source.session.offering.location.timezone_name))
    prefix = "[Demo] " if school.is_demo else ""
    subject = f"{prefix}{school.display_name or school.slug}: Your workshop is confirmed"[:200]
    body = [f"Hi {source.purchaser_name},", "", "Your workshop is confirmed.",
        source.session.offering.name, source.session.offering.location.name,
        f"{when:%B %d, %Y at %I:%M %p %Z}", f"{item.quantity} participant{'s' if item.quantity != 1 else ''}", ""]
    if item.snapshot.get("staff_workshop"):
        from core.payments.service import totals
        money = totals(item.order)
        body.extend([f"Total: {item.order.currency.upper()} {money['total']:.2f}",
            f"Balance due: {item.order.currency.upper()} {money['outstanding']:.2f}",
            "Your places are reserved. Please arrange any outstanding payment with the studio.", ""])
    if include_guest_link and source.session.offering.inventory_catalog_id:
        reverse = demo_reverse if school.is_demo else app_reverse
        body.extend(["Complete participant details and choose your designs:" if item.snapshot.get("staff_workshop") else "Choose your designs:", reverse("scheduling:workshop_selections", kwargs={
            "school_slug": school.slug, "token": workshop_followup.token_for(item)}),
            "You can choose before your visit or at the studio, subject to availability.", ""])
    body.append("Thank you!")
    if school.is_demo:
        body.extend(["", "This is a test booking, not a real reservation."])
    return subject, "\n".join(body)
