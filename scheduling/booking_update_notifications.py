"""Individual booking updates use the reservation outbox and school templates."""
from django.utils import timezone

from core.payments.service import totals
from . import messaging, party_notifications, workshop_notifications
from .lessons import digest

KIND = "booking_updated"


def state(item):
    from .reservation_email import variables
    values = variables(item)
    return {key: values[key] for key in ("customer_name", "email", "package_name",
        "starts_at", "ends_at", "room", "participant_count")} | {
        "state": item.state, "money": totals(item.order),
        "phone": (item.party_request.organizer_phone if item.party_request_id
                  else item.workshop_request.purchaser_phone)}


def signature(item):
    return digest(state(item))


def deliverable(message, item):
    from .reservation_email import enabled
    current = state(item)
    return (enabled(item) and item.profile_id == message.profile_id
        and item.state == "confirmed" and item.starts_at > timezone.now()
        and message.recipient == current["email"]
        and message.notice_signature == digest(current))


def content(item, *, note='', notification_template=None, money=None):
    from .booking_email_templates import payload
    after = state(item)
    after['money'] = money or after['money']
    title = 'Your reservation has been updated'
    currency = item.order.currency.upper()
    body = '\n'.join([f"Hi {after['customer_name']},", '', title + '.',
        after['package_name'], f"Starts: {after['starts_at']}", f"Ends: {after['ends_at']}",
        f"Participants: {after['participant_count']}",
        f"Balance due: {currency} {after['money']['outstanding']:.2f}" if not item.order.import_restricted else "", '', note])
    return payload(item, KIND, f'{item.profile.school.display_name}: {title}'[:200], body,
        customer_message=note, notification_template=notification_template, money=money)


def capture(item, before, key, *, notify, note="", actor=None, notification_template=None):
    after = state(item)
    if before == after:
        return
    # A deliberate edit is not a new confirmation, including when staff opt out.
    if item.workshop_request_id:
        item.snapshot["workshop_update_signature"] = workshop_notifications.signature(item)
    else:
        item.snapshot["party_update_signature"] = party_notifications.signature(item)
    item.save(update_fields=["snapshot"])
    from .reservation_email import enabled, external_delivery_allowed
    if not notify or not enabled(item):
        return
    message = messaging.capture(item.profile,
        event_key=f"booking-update:{item.public_id}:{key}",
        group_key=f"booking-update:{item.public_id}", recipient=after["email"],
        **content(item, note=note, notification_template=notification_template))
    message.reservation, message.notice_kind = item, KIND
    message.notice_signature, message.created_by = digest(after), actor
    if external_delivery_allowed(item):
        message.state = "queued"
    message.save()
    return message
