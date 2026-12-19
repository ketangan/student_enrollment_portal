"""Opt-in booking receipts from existing immutable payment evidence and refund groups."""
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Value, CharField
from django.db.models.functions import Cast, Concat, JSONArray

from core.models import AdminAuditLog, SchoolEmailTemplate
from core.payments.models import LedgerEntry, Refund
from core.payments.service import totals
from . import booking_email_templates as templates, messaging
from .appointment_reminders import recipient
from .capabilities import has_capability
from .message_models import BookingMessage
from .models import Reservation, SchedulingProfile

EVENTS = ("payment_received", "refund_completed")
PREFIX = {EVENTS[0]: "payment", EVENTS[1]: "refund"}


def enabled(profile, event):
    from .notification_preferences import enabled as event_enabled
    return (profile.enabled and profile.school.allows_email() and event_enabled(profile, event)
        and getattr(profile, PREFIX[event] + "_confirmations_since") is not None)


def eligible(item, event, occurred_at):
    capability = "parties" if item.party_request_id else "workshops"
    return (not item.order.import_restricted and bool(item.party_request_id or item.workshop_request_id) and enabled(item.profile, event)
        and has_capability(item.profile, capability)
        and item.profile.school.allows_email(occurred_at)
        and occurred_at >= getattr(item.profile, PREFIX[event] + "_confirmations_since")
        and item.order.school_id == item.profile.school_id)


def delivery_allowed(item):
    from .appointment_reminders import delivery_allowed as allowed
    return allowed(item)


def refund_amount(rows):
    if not rows or any(row.state in Refund.ACTIVE for row in rows):
        return 0
    return sum(row.entry.amount_cents for row in rows if row.state == "succeeded" and row.entry_id)


def deliverable(message, item):
    evidence = message.email_layout.get("financial_evidence", {})
    event = message.notice_kind
    if message.profile_id != item.profile_id or message.recipient != recipient(item):
        return False
    if event == EVENTS[0]:
        entry = LedgerEntry.objects.filter(pk=evidence.get("entry"), order=item.order,
            school_id=item.profile.school_id, environment=item.order.environment, kind="payment", reversal__isnull=True).first()
        return bool(entry and eligible(item, event, entry.created_at))
    rows = list(Refund.objects.filter(public_id__in=evidence.get("refunds", []), attempt__order=item.order).select_related("entry"))
    return (bool(rows) and len(rows) == len(evidence.get("refunds", [])) and refund_amount(rows) == evidence.get("amount_cents")
        and all(eligible(item, event, row.created_at) for row in rows))


def capture(item, event, key, occurred_at, evidence, details, paragraphs=()):
    if not eligible(item, event, occurred_at):
        return None
    existing = BookingMessage.objects.filter(profile=item.profile, event_key=key).first()
    if existing:
        if existing.state == "draft" and delivery_allowed(item) and deliverable(existing, item):
            existing.state = "queued"
            existing.save(update_fields=["state"])
        return existing
    templates.seed_defaults(item.profile, events=(event,))
    template = SchoolEmailTemplate.objects.get(school=item.profile.school, purpose="bookings", booking_event=event)
    data = templates.payload(item, event, template.subject, template.body,
        financial={"details": details, "paragraphs": list(paragraphs), "evidence": evidence})
    message = messaging.capture(item.profile, event_key=key, group_key=key, recipient=recipient(item), **data)
    message.reservation, message.notice_kind = item, event
    if delivery_allowed(item):
        message.state = "queued"
    message.save()
    return message


def reservations(profile):
    return Reservation.objects.filter(profile=profile).select_related("profile__school", "order",
        "party_request__offering__location", "workshop_request__session__offering__location", "room")


@transaction.atomic
def capture_due(profile):
    """Bounded maintenance sweep, including completed/canceled reservations, without backfill."""
    profile = SchedulingProfile.objects.select_for_update().select_related("school").get(pk=profile.pk)
    if not profile.school.allows_email():
        return
    # Bound the query before slicing so historical evidence cannot starve new receipts.
    since = profile.school.email_notifications_since
    items = reservations(profile)
    environment = "test" if profile.school.is_demo else "live"
    if messaging.preview_enabled() and profile.message_preview_enabled:
        environment = "test"
    items = items.filter(order__review_only=False, order__import_source="", order__import_reference="",
        order__environment=environment, order__school_id=profile.school_id).filter(
        Q(party_request__isnull=False) | Q(workshop_request__isnull=False))
    if profile.school.is_demo:
        items = items.filter(created_at__gte=profile.demo_notifications_since)
    if enabled(profile, EVENTS[0]):
        entries = LedgerEntry.objects.filter(order__in=items.values("order_id"), kind="payment",
            school_id=profile.school_id, environment=environment, reversal__isnull=True,
            created_at__gte=profile.payment_confirmations_since)
        if since:
            entries = entries.filter(created_at__gt=since)
        earlier = LedgerEntry.objects.filter(order_id=OuterRef("order_id"), kind="payment",
            reversal__isnull=True, pk__lt=OuterRef("pk"))
        sent = BookingMessage.objects.filter(profile=profile, event_key=Concat(Value("payment:"), Cast(OuterRef("pk"), CharField())))
        # Exclude the initial payment: its booking/deposit confirmation already acknowledges it.
        entries = list(entries.annotate(additional=Exists(earlier), captured=Exists(sent)).filter(
            additional=True, captured=False).order_by("pk")[:200])
        by_order = {item.order_id: item for item in items.filter(order_id__in=[entry.order_id for entry in entries])}
        for entry in entries:
            item = by_order[entry.order_id]
            currency = item.order.currency.upper()
            capture(item, EVENTS[0], f"payment:{entry.pk}", entry.created_at, {"entry": entry.pk},
                [("Payment received", f"{currency} {entry.amount:.2f}"),
                 ("Balance due", f"{currency} {totals(item.order)['outstanding']:.2f}")])
    if enabled(profile, EVENTS[1]):
        # Select only newly completed evidence; active groups remain eligible on the next sweep.
        refunds = Refund.objects.filter(attempt__order__in=items.values("order_id"), state="succeeded",
            entry__isnull=False, created_at__gte=profile.refund_confirmations_since)
        if since:
            refunds = refunds.filter(created_at__gt=since)
        active = Refund.objects.filter(attempt__order_id=OuterRef("attempt__order_id"), state__in=Refund.ACTIVE)
        covered = BookingMessage.objects.filter(profile=profile, notice_kind=EVENTS[1],
            email_layout__financial_evidence__refunds__contains=JSONArray(Cast(OuterRef("public_id"), CharField())))
        # Booking refunds allow one active request per order. Do not let unresolved
        # split requests occupy the bounded batch and starve later completed ones.
        rows = list(refunds.annotate(captured=Exists(covered), pending=Exists(active)).filter(captured=False, pending=False)
            .select_related("entry", "attempt").order_by("pk")[:200])
        by_order = {item.order_id: item for item in items.filter(order_id__in=[row.attempt.order_id for row in rows])}
        audits = AdminAuditLog.objects.filter(model_label="scheduling.reservation", extra__scheduling_profile_id=profile.pk,
            object_id__in=[str(item.pk) for item in by_order.values()], extra__refunds__isnull=False).order_by("pk")
        groups = {pk: audit.extra["refunds"] for audit in audits for pk in audit.extra["refunds"]}
        processed = set()
        for row in rows:
            ids = sorted(groups.get(str(row.public_id), [str(row.public_id)]))
            key = "refund:" + ids[0]
            if key in processed:
                continue
            processed.add(key)
            item = by_order[row.attempt.order_id]
            components = list(Refund.objects.filter(public_id__in=ids, attempt__order=item.order).select_related("entry"))
            amount = refund_amount(components)
            if len(components) != len(ids) or not amount:
                continue
            currency = item.order.currency.upper()
            incomplete = sum(part.amount_cents for part in components) - amount
            paragraphs = ([f"{currency} {incomplete / 100:.2f} of the requested refund could not be completed. Please contact the studio."] if incomplete else [])
            capture(item, EVENTS[1], key, min(part.created_at for part in components),
                {"refunds": ids, "amount_cents": amount}, [("Amount refunded", f"{currency} {amount / 100:.2f}")], paragraphs)
    drafts = BookingMessage.objects.filter(profile=profile, notice_kind__in=EVENTS, state="draft")
    if since:
        drafts = drafts.filter(created_at__gt=since)
    for message in drafts.select_related("reservation__profile__school", "reservation__order")[:200]:
        if deliverable(message, message.reservation) and delivery_allowed(message.reservation):
            message.state = "queued"
            message.save(update_fields=["state"])
