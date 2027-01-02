"""Native reservations. All inventory writers lock the tenant profile."""

from collections import defaultdict
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.models import AdminAuditLog
from core.payments import service as payments
from core.payments.models import PaymentAccount, PaymentAttempt
from .access import get_staff_reservation, require_location_access, staff_locations
from .capabilities import require_capability
from .models import PartyRequest, Reservation, ReservationOccurrence, SchedulingProfile, Session, WorkshopRequest


def active_claims(now=None):
    pending_orders = PaymentAttempt.objects.filter(state__in=PaymentAttempt.ACTIVE).values("order_id")
    return Reservation.objects.filter(Q(state__in=["confirmed", "completed"]) | Q(state="held", hold_until__gt=now or timezone.now())
        | Q(order_id__in=pending_orders))


def at_location(location_id):
    return (Q(party_request__offering__location_id=location_id)
            | Q(session__offering__location_id=location_id)
            | Q(room__location_id=location_id))


def studio_claims(location_id, start, end, exclude=None):
    return active_claims().exclude(pk=exclude).filter(
        party_request__offering__location_id=location_id, starts_at__lt=end, ends_at__gt=start
    ).filter(snapshot__space=PartyRequest.Space.STUDIO)


def roomless_party(location_id):
    return Q(party_request__offering__location_id=location_id, room__isnull=True)


def ensure_studio_available(location_id, start, end, exclude=None):
    if studio_claims(location_id, start, end, exclude).exists():
        raise ValidationError("This studio has an exclusive full-studio reservation at that time.")


def available_party_slots(slots, location_id, exclude=None):
    """Filter advertised times in one query; group capacity is checked on review."""
    from .lessons import capacity_lessons
    window = dict(starts_at__lt=OuterRef("slot_end"), ends_at__gt=OuterRef("starts_at"))
    claims = active_claims().exclude(pk=exclude).filter(**window)
    room_claims = claims.filter(room_id=OuterRef("package__room_id"))
    sessions = Session.objects.filter(is_published=True, **window)
    occurrences = ReservationOccurrence.objects.filter(reservation__in=active_claims().exclude(pk=exclude), **window)
    lessons = capacity_lessons().filter(**window)
    return slots.annotate(
        studio_blocked=Exists(studio_claims(location_id, OuterRef("starts_at"), OuterRef("slot_end"), exclude)),
        room_claimed=Exists(room_claims),
        room_exclusive=Exists(room_claims.filter(Q(exclusive=True) | Q(session__isnull=False))),
        room_session=Exists(sessions.filter(room_id=OuterRef("package__room_id"))),
        room_camp=Exists(occurrences.filter(room_id=OuterRef("package__room_id"))),
        room_lesson=Exists(lessons.filter(series__room_id=OuterRef("package__room_id"))),
        studio_claimed=Exists(claims.filter(at_location(location_id))),
        party_claimed=Exists(claims.filter(roomless_party(location_id))),
        studio_session=Exists(sessions.filter(offering__location_id=location_id)),
        studio_camp=Exists(occurrences.filter(session__offering__location_id=location_id)),
        studio_lesson=Exists(lessons.filter(series__location_id=location_id)),
    ).filter(studio_blocked=False, room_exclusive=False, room_session=False, room_camp=False, room_lesson=False).exclude(
        Q(package__space__in=["exclusive", "studio"], room_claimed=True)
        | Q(package__room__isnull=True, party_claimed=True)
        | (Q(package__space="studio") & (Q(studio_claimed=True) | Q(studio_session=True) | Q(studio_camp=True) | Q(studio_lesson=True))))


def peak_quantity(intervals):
    events = []
    for start, end, quantity in intervals:
        events.extend([(start, quantity), (end, -quantity)])
    current = peak = 0
    for _, delta in sorted(events):
        current += delta
        peak = max(peak, current)
    return peak


def party_slot_remaining(slots):
    """Read remaining room places in one batch; writes still lock and recheck."""
    slots = list(slots.select_related("package__room"))
    if not slots:
        return {}
    start = min(slot.starts_at for slot in slots)
    end = max(slot.starts_at + timedelta(minutes=slot.package.duration_minutes) for slot in slots)
    by_room = defaultdict(list)
    for room_id, begins, ends, quantity in active_claims().filter(
            room_id__in={slot.package.room_id for slot in slots}, starts_at__lt=end,
            ends_at__gt=start).values_list("room_id", "starts_at", "ends_at", "quantity"):
        by_room[room_id].append((begins, ends, quantity))
    result = {}
    for slot in slots:
        ends = slot.starts_at + timedelta(minutes=slot.package.duration_minutes)
        intervals = [(max(begins, slot.starts_at), min(finish, ends), quantity)
            for begins, finish, quantity in by_room[slot.package.room_id]
            if begins < ends and finish > slot.starts_at]
        result[str(slot.pk)] = max(0, slot.package.room.capacity - peak_quantity(intervals)) if slot.package.room_id else (slot.package.participant_limit + slot.package.additional_participant_limit)
    return result


def validate_room_capacity(room):
    if not room.pk or room.capacity is None:
        return
    claims = active_claims().filter(room=room, party_request__isnull=False)
    if peak_quantity(claims.values_list("starts_at", "ends_at", "quantity")) > room.capacity:
        raise ValidationError({"capacity": "Capacity cannot be lower than the room's active reservations."})


def validate_session_edit(session, *, allow_booked_move=False):
    if session.is_published and session.offering_id and session.starts_at and session.ends_at:
        ensure_studio_available(session.offering.location_id, session.starts_at, session.ends_at)
    claims = active_claims().filter(Q(session=session.pk) | Q(occurrences__session=session.pk)).distinct()
    if session.pk and (claims.exists() or session.camp_occurrences.exists()):
        old = Session.objects.get(pk=session.pk)
        if (not allow_booked_move or session.camps.exists()) and (old.starts_at, old.ends_at, old.room_id) != (session.starts_at, session.ends_at, session.room_id):
            raise ValidationError({"starts_at": "This session has reservations. Its time and room cannot be changed here; create a new session instead."})
        quantity = claims.aggregate(total=Sum("quantity"))["total"] or 0
        if session.capacity is not None and session.capacity < quantity:
            raise ValidationError({"capacity": "Capacity cannot be lower than active reserved places."})
        if not session.is_published and claims.filter(camp_registration__isnull=False).exists():
            raise ValidationError("Close camp registration instead. A reserved camp session must remain published.")
    if session.is_published and session.room_id and session.starts_at and session.ends_at:
        from .lessons import validate_lesson_room
        validate_lesson_room(session.room_id, session.starts_at, session.ends_at)
        if active_claims().filter(room_id=session.room_id, party_request__isnull=False,
            starts_at__lt=session.ends_at, ends_at__gt=session.starts_at).exists():
            raise ValidationError({"room": "This room has an active party reservation at that time."})


def session_places_taken(session, exclude=None):
    # OR + distinct avoids multiplying a reservation when it has several camp dates.
    claims = active_claims().exclude(pk=exclude).filter(Q(session=session) | Q(occurrences__session=session)).distinct()
    return claims.aggregate(total=Sum("quantity"))["total"] or 0


def ensure_session_capacity(item, session, starts_at, ends_at, room_id):
    ensure_studio_available(session.offering.location_id, starts_at, ends_at, item.pk)
    if session.canceled_at:
        raise ValidationError("This session was canceled. Choose another workshop time.")
    internal_group = False
    if item.snapshot.get("group_roster"):
        from .group_lessons import scheduling_only
        from .school_navigation import workflow_policy
        internal_group = (scheduling_only(item.profile) and item.profile.school.unified_program_catalog
            and workflow_policy(item.profile.school)["session_editor"])
    if not internal_group and ((not session.is_published and not item.snapshot.get("staff_workshop")) or not session.offering.is_published):
        raise ValidationError("This session is no longer published.")
    if (session.starts_at, session.ends_at, session.room_id) != (starts_at, ends_at, room_id):
        raise ValidationError("This session has changed since the quote was created.")
    if session_places_taken(session, item.pk) + item.quantity > session.capacity:
        raise ValidationError("There are not enough places left for this whole group.")
    from .group_lessons import validate_class_session
    validate_class_session(session, booking=True)


def ensure_capacity(item):
    from .inventory import ensure_stock
    ensure_stock(item)
    now = timezone.now()
    if item.starts_at <= now:
        raise ValidationError("This time has already started. No reservation can be made.")
    claims = active_claims(now).exclude(pk=item.pk)
    if item.camp_registration_id:
        occurrences = list(item.occurrences.select_related("session__offering"))
        expected = set(item.camp_registration.camp.sessions.values_list("pk", flat=True))
        if len(occurrences) < 2 or {o.session_id for o in occurrences} != expected:
            raise ValidationError("The camp schedule is incomplete. Contact the studio before paying.")
        for occurrence in occurrences:
            ensure_session_capacity(item, occurrence.session, occurrence.starts_at, occurrence.ends_at, occurrence.room_id)
        return
    if item.session_id:
        session = Session.objects.select_related("offering").get(pk=item.session_id)
        ensure_session_capacity(item, session, item.starts_at, item.ends_at, item.room_id)
        return
    ensure_party_capacity(item.room, item.starts_at, item.ends_at, item.quantity,
                          exclusive=item.exclusive, space=item.snapshot.get("space"), exclude=item.pk,
                          location_id=item.party_request.offering.location_id if not item.room_id else None)


def ensure_party_capacity(room, starts_at, ends_at, quantity, *, exclusive, space, exclude=None, location_id=None):
    claims = active_claims().exclude(pk=exclude)
    if room:
        location_id = room.location_id
    elif not location_id:
        raise ValidationError("Choose a location for this party.")
    ensure_studio_available(location_id, starts_at, ends_at, exclude)
    if space == PartyRequest.Space.STUDIO:
        from .lessons import capacity_lessons
        window = dict(starts_at__lt=ends_at, ends_at__gt=starts_at)
        if (claims.filter(at_location(location_id), **window).exists()
                or Session.objects.filter(offering__location_id=location_id, is_published=True, **window).exists()
                or ReservationOccurrence.objects.filter(reservation__in=claims, session__offering__location_id=location_id, **window).exists()
                or capacity_lessons().filter(series__location_id=location_id, **window).exists()):
            raise ValidationError("The full studio is not available at that time.")
    if not room:
        # One party slot, not exclusive use of the studio.
        if claims.filter(roomless_party(location_id), starts_at__lt=ends_at, ends_at__gt=starts_at).exists():
            raise ValidationError("This studio already has a party at that time.")
        return
    from .lessons import validate_lesson_room
    validate_lesson_room(room.pk, starts_at, ends_at)
    overlaps = claims.filter(room=room, starts_at__lt=ends_at, ends_at__gt=starts_at)
    if Session.objects.filter(room=room, is_published=True, starts_at__lt=ends_at, ends_at__gt=starts_at).exists():
        raise ValidationError("This room has a published session at the requested time.")
    if ReservationOccurrence.objects.filter(reservation__in=claims, room=room,
            starts_at__lt=ends_at, ends_at__gt=starts_at).exists():
        raise ValidationError("This room has a camp reservation at the requested time.")
    if overlaps.exists() and (exclusive or overlaps.filter(Q(exclusive=True) | Q(session__isnull=False)).exists()):
        raise ValidationError("An exclusive reservation conflicts with this room and time.")
    intervals = list(overlaps.values_list("starts_at", "ends_at", "quantity"))
    intervals.append((starts_at, ends_at, quantity))
    if peak_quantity(intervals) > room.capacity:
        raise ValidationError("This room does not have enough shared capacity for the whole group.")


def _audit(user, item, action, *, actor_type="unknown", **details):
    AdminAuditLog.objects.create(actor=user, actor_type=actor_type, action="change", model_label="scheduling.reservation",
        object_id=str(item.pk), object_repr=str(item.public_id), changes={"action": action, "state": item.state},
        extra={"scheduling_profile_id": item.profile_id, **details})


def locked_profile(user, slug):
    profile, _ = require_location_access(user, slug, "setup.edit", capability="reservations")
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    return require_location_access(user, slug, "setup.edit", capability="reservations")[0]


@transaction.atomic
def create_reservation(user, slug, kind, public_id, total_cents=None, deposit_cents=None, source_revision=None, online=False, staff_managed=False,
                       *, customer_checkout=False):
    profile = locked_profile(user, slug)
    if not profile.native_reservations_enabled:
        raise ValidationError("Native reservations are not enabled for this workspace.")
    if kind == "workshop":
        require_capability(profile, "workshops")
        source = get_object_or_404(WorkshopRequest.objects.select_related("session__offering__location", "session__room"),
            public_id=public_id, session__offering__location__in=staff_locations(profile))
        account = booking_account(profile, online, source.session.offering.location)
        existing = Reservation.objects.filter(workshop_request=source).first()
        if existing:
            if (existing.order.total_cents, existing.order.deposit_cents, existing.order.account_id) != (total_cents, deposit_cents, account.pk if account else None):
                raise ValidationError("A reservation already exists with a different quote.")
            return existing
        if source.status != "pending":
            raise ValidationError("Only pending workshop requests can become reservations.")
        item = workshop_reservation_item(profile, source)
    elif kind == "party":
        require_capability(profile, "parties")
        source = get_object_or_404(PartyRequest.objects.select_related("offering__location", "room"),
            public_id=public_id, offering__location__in=staff_locations(profile))
        account = booking_account(profile, online, source.offering.location)
        existing = Reservation.objects.filter(party_request=source).first()
        if existing:
            if existing.order.account_id != (account.pk if account else None):
                raise ValidationError("This reservation already uses a different payment method.")
            return existing
        if source_revision is not None and source.revision != source_revision:
            raise ValidationError("The party proposal changed. Open a new reservation form before approving it.")
        if (source.status != "reviewed" or source.proposed_total is None or not source.ends_at
                or (not source.room_id and source.offering.location.rooms.exists())):
            raise ValidationError("Review this party with a proposed room, duration, total and deposit first.")
        total_cents, deposit_cents = int(source.proposed_total * 100), int(source.proposed_deposit * 100)
        item = party_reservation_item(profile, source)
    else:
        raise ValidationError("Choose a workshop request or party inquiry.")
    if staff_managed and kind == "party":
        item.snapshot["staff_managed"] = True
        item.state = "confirmed"
    return save_reservation(item, source, kind, total_cents, deposit_cents, account, None if customer_checkout and profile.school.is_demo else user)


def workshop_reservation_item(profile, source):
    session = source.session
    return Reservation(profile=profile, workshop_request=source, session=session, room=session.room,
        starts_at=session.starts_at, ends_at=session.ends_at, quantity=source.participants.count(),
        snapshot={"name": source.purchaser_name, "workshop": source.session_snapshot["workshop"],
                  "timezone": source.session_snapshot["timezone"], "organizer_phone": source.purchaser_phone})


def party_reservation_item(profile, source):
    from .guest_lists import deadline_days
    return Reservation(profile=profile, party_request=source, room=source.room, starts_at=source.starts_at,
        ends_at=source.ends_at, quantity=source.group_size, exclusive=source.space in ("exclusive", "studio"),
        snapshot={"name": source.organizer_name, "workshop": source.offering_snapshot["workshop"],
                  "timezone": source.offering_snapshot["timezone"],
                  "party_package": source.package_snapshot, "space": source.space,
                  "guest_list_deadline_days": deadline_days(profile.school),
                  "occasion": source.occasion, "age_range": source.age_range,
                  "participant_estimate": source.participant_estimate,
                  "organizer_phone": source.organizer_phone,
                  "birthday_name": source.birthday_name, "birthday_age": source.birthday_age})


def save_reservation(item, source, kind, total_cents, deposit_cents, account, user):
    """Called by validated intake paths while holding the tenant profile lock."""
    ensure_capacity(item)
    item.order = payments.create_order(school=item.profile.school, purpose="booking", source_key=f"{kind}:{source.public_id}",
        total_cents=total_cents, deposit_cents=deposit_cents, description=item.snapshot["workshop"], account=account)
    item.hold_until = min(timezone.now() + timedelta(minutes=30), item.starts_at)
    if total_cents == 0:
        item.state = "confirmed"
    item.full_clean()
    item.save()
    from .inventory import allocate
    allocate(item)
    _audit(user, item, "created", actor_type="customer" if user is None else "staff")
    return item


def workshop_unit_price(offering):
    if offering.price_per_participant is None:
        raise ValidationError("This workshop does not have a price yet. Please contact the studio.")
    return int(offering.price_per_participant * 100)


def workshop_quote(offering, unit_price_cents, quantity):
    deposit = int(offering.deposit_per_participant * 100)
    if deposit and (deposit < 50 or deposit > unit_price_cents - 50):
        raise ValidationError("This workshop's deposit needs updating. Please contact the studio.")
    return workshop_price_breakdown(offering, unit_price_cents, quantity)["total_cents"], deposit * quantity


def workshop_price_breakdown(offering, unit_price_cents, quantity):
    from decimal import Decimal, ROUND_HALF_UP
    subtotal = unit_price_cents * quantity
    rate = offering.location.default_tax_rate or Decimal("0")
    tax = int((Decimal(subtotal) * rate / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {"subtotal_cents": subtotal, "tax_cents": tax, "total_cents": subtotal + tax,
            "tax_rate": str(rate)}


def booking_account(profile, online, location=None):
    if not online:
        return None
    from core.payments.providers import ready
    environment = "test" if profile.school.is_demo else "live"
    if profile.payment_provider == "square":
        from .models import SquareConnection, SquareLocationMapping
        if SquareConnection.objects.filter(profile=profile, environment=environment).exclude(merchant_id="").exists():
            from django.db.models import F
            mapping = SquareLocationMapping.objects.select_related("account__school").filter(
                connection__profile=profile, connection__environment=environment, environment=environment,
                location=location, location__profile=profile,
                account__school=profile.school, account__reference=F("connection__merchant_id"),
                account__provider="square", account__scope="connected", account__environment=environment).first() if location else None
            if not mapping or not mapping.account.enabled or not ready(mapping.account):
                raise ValidationError("Square is not ready for this location. Check Settings > Integrations.")
            return mapping.account
        if environment == "live":
            raise ValidationError("Connect Square and map this location in Settings > Integrations first.")
    accounts = PaymentAccount.objects.filter(school=profile.school, provider=profile.payment_provider,
        enabled=True, environment="test").exclude(scope=PaymentAccount.Scope.CUSTOMER_DEMO)
    if profile.payment_provider == "square":
        accounts = accounts.filter(scope="platform_demo")
    account = accounts.first()
    if not account or not ready(account):
        raise ValidationError("Online payments are unavailable. Check Settings > Integrations.")
    return account


@transaction.atomic
def settle_offline(user, slug, public_id, *, key, kind, amount_cents, reference, customer_checkout=False):
    profile = locked_profile(user, slug)
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    # Exact retries remain valid after cancellation. A different payload is rejected in the ledger.
    existing = item.order.entries.filter(key=key).exists()
    if not existing and ((kind == "refund" and item.state != "canceled") or (kind == "payment" and item.state == "canceled")):
        raise ValidationError("Cancel the reservation before recording a refund; canceled reservations cannot receive new payments.")
    payments.record_offline(order=item.order, actor=user, key=key, kind=kind, amount_cents=amount_cents, reference=reference)
    if existing or item.state == "canceled":
        return item
    required = item.order.deposit_cents or item.order.total_cents
    if item.state not in ("confirmed", "completed") and payments.totals(item.order)["net_cents"] >= required:
        try:
            ensure_capacity(item)
        except ValidationError:
            # Received money must not disappear just because an expired hold lost its capacity.
            item.state = "review"
        else:
            item.state = "confirmed"
        item.save(update_fields=["state"])
    elif item.state == "held" and item.hold_until <= timezone.now():
        item.state = "review"
        item.save(update_fields=["state"])
    _audit(None if customer_checkout and profile.school.is_demo else user, item, "offline_settlement", actor_type="customer")
    return item


@transaction.atomic
def cancel_reservation(user, slug, public_id, *, customer_checkout=False):
    profile = locked_profile(user, slug)
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    if item.order.attempts.filter(state__in=PaymentAttempt.ACTIVE).exists():
        raise ValidationError("A checkout may still accept payment. Verify its expiry before canceling this reservation.")
    if item.state == "completed":
        raise ValidationError("Completed reservations cannot be canceled. Review any payment adjustment separately.")
    if item.state != "canceled":
        item.snapshot["state_before_cancellation"] = item.state
        item.state = "canceled"
        item.save(update_fields=["state", "snapshot"])
        _audit(None if customer_checkout and profile.school.is_demo else user, item, "canceled", actor_type="customer")
    return item
