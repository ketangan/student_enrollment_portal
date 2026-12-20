"""Fixed, fictional data for the bookings workspace (shaped as The Plushie Workshop) and its customer flow.

Stitch & Story Studio from shell_fixture, now with workshop sessions at two locations, a
material catalog with stock, reservations in each state (paid, prepared, completed,
canceled), party inquiries and a booked party with its deposit paid. Records are made
through the application's own setup, reservation and inquiry services, so every state
is one the product can actually reach.

No customer names or brand assets: designs are generated squares, colours and people are
fictional. Identifiers come from a seeded generator and every timestamp from FIXED_NOW.
"""
import random
import uuid
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from shell_fixture import BOOKING_DEMOS as SHELL_DEMOS, CONFIGS as SHELL_CONFIGS, FIXED_NOW, ago, logo

SLUG = "stitch-story-studio"
CONFIGS = {SLUG: SHELL_CONFIGS[SLUG]}
BOOKING_DEMOS = {SLUG: {
    **SHELL_DEMOS[SLUG],
    "capabilities": ["workshops", "parties", "reservations", "integrations"],
    "design_image": "",
    "designs": [{"name": name, "image_url": logo(name[:2], colour)} for name, colour in
                (("Fox", "#c2410c"), ("Owl", "#7c5c3b"), ("Whale", "#1d4ed8"), ("Turtle", "#15803d"))],
    "colors": [{"name": "Cream", "hex": "#f4ecd8"}, {"name": "Sage", "hex": "#a7c4a0"},
               {"name": "Rust", "hex": "#b5542d"}, {"name": "Slate", "hex": "#64748b"}],
}}

PEOPLE = [
    # username, first, last, scheduling role
    ("stitch.owner", "Hana", "Ito", "owner"),
    ("stitch.scheduler", "Marco", "Silva", "scheduler"),
]


@contextmanager
def fixed_identifiers(seed=20261110):
    """UUIDs from a seeded generator: booking references and links are identical every run."""
    rng = random.Random(seed)
    with mock.patch.object(uuid, "os", SimpleNamespace(urandom=rng.randbytes)):
        yield


def party_inquiry(client, offering, *, organizer, email, days, guests, notes):
    """A customer inquiry posted through the public form, as a browser would: one design and colour per guest."""
    from zoneinfo import ZoneInfo
    from django.urls import reverse
    url = reverse("scheduling:party_inquiry", kwargs={"school_slug": SLUG, "pk": offering.pk})
    page = client.get(url)
    assert page.status_code == 200, page.status_code
    start = (FIXED_NOW + timedelta(days=days)).astimezone(
        ZoneInfo(offering.location.timezone_name)).replace(hour=14, minute=0)
    design, colour = offering.inventory_catalog.choice_groups.filter(tracks_stock=True).order_by("position")
    designs, colours = list(design.options.order_by("position")), list(colour.options.order_by("position"))
    data = {"request_token": page.context["request_token"], "organizer_name": organizer, "organizer_email": email,
            "starts_at": start.strftime("%Y-%m-%dT%H:%M"), "duration_minutes": "120", "group_size": str(len(guests)),
            "space": "exclusive", "customer_notes": notes,
            "materials-TOTAL_FORMS": str(len(guests)), "materials-INITIAL_FORMS": "0",
            "materials-MIN_NUM_FORMS": "0", "materials-MAX_NUM_FORMS": "50"}
    for index, name in enumerate(guests):
        data.update({f"materials-{index}-guest_name": name,
                     f"materials-{index}-design": designs[index % len(designs)].pk,
                     f"materials-{index}-color": colours[index % len(colours)].pk})
    response = client.post(url, data)
    form = response.context and response.context.get("form")
    errors = (form.errors, getattr(form, "material_forms", None) and form.material_forms.errors) if form else response.content[:300]
    assert response.status_code == 302, (response.status_code, errors)


def rendered_formset(formset):
    """The values a browser would post back for a formset exactly as the page renders it."""
    data = {f"{formset.prefix}-{name}": formset.management_form[name].value()
            for name in formset.management_form.fields}
    for form in formset.forms:
        for name in form.fields:
            value = form[name].value()
            if value not in (None, "") and not form.fields[name].disabled:
                data[form.add_prefix(name)] = value
    return data


def seed():
    """Create the fixed bookings dataset. Returns path placeholders and the users screens sign in as."""
    from django.contrib.auth import get_user_model
    from django.test import Client
    from core.models import School
    from scheduling.experience_demo.inventory_setup import seed_inventory
    from scheduling.experience_demo.material_samples import seed_reservations
    from scheduling import reservations
    from scheduling.experience_demo.workshop_setup import seed_workshops
    from scheduling.models import (InventoryCatalog, Offering, PartyRequest, Reservation, SchedulingMembership,
                                   SchedulingProfile, Session, StockLevel)

    config = BOOKING_DEMOS[SLUG]
    with fixed_identifiers():
        school = School.objects.create(
            slug=SLUG, display_name=CONFIGS[SLUG]["school"]["display_name"], website_url=f"https://{SLUG}.example.test",
            plan="pro", logo_url=config["logo"], is_demo=True, feature_flags={"booking_experience_demo": True})
        School.objects.filter(pk=school.pk).update(created_at=ago(200))
        users = {}
        for username, first, last, _ in PEOPLE:
            user = get_user_model().objects.create_user(
                username=username, email=f"{username}@example.test", password="fixture-password",
                first_name=first, last_name=last, is_staff=True)
            get_user_model().objects.filter(pk=user.pk).update(date_joined=ago(300), last_login=ago(1))
            users[username] = user
        # The booking calendar is on, as Plushie has it; the dashboard still opens on the overview.
        profile = SchedulingProfile.objects.create(school=school, enabled=True, capabilities=config["capabilities"],
                                                   native_reservations_enabled=True, calendar_enabled=True)
        for username, _, _, role in PEOPLE:
            SchedulingMembership.objects.create(profile=profile, user=users[username], role=role)
        owner = users["stitch.owner"]

        seed_workshops(profile, config)
        seed_inventory(profile, config, owner)
        seed_reservations(profile, owner, config)

        first_location = profile.locations.order_by("pk").first()
        offering = Offering.objects.get(location=first_location, name="Plushie-making workshop")
        client = Client()
        party_inquiry(client, offering, organizer="Dana Brooks", email="dana.brooks@example.test", days=12,
                      guests=["Ruby", "Leo", "Iris", "Finn", "Maya", "Owen"],
                      notes="Birthday group; two guests have nut allergies.")
        party_inquiry(client, offering, organizer="Lee Park", email="lee.park@example.test", days=19,
                      guests=["Ana", "Ben", "Cleo", "Dev", "Eli", "Fay", "Gus", "Hal"],
                      notes="Team outing, prefers the afternoon.")

        parties = list(PartyRequest.objects.filter(offering=offering).order_by("pk"))
        # The second inquiry is reviewed by staff, booked and its deposit paid: the balance stays due.
        reviewed = parties[1]
        review_party(owner, reviewed.public_id, first_location.rooms.first().pk)
        party_booking = reservations.create_reservation(owner, SLUG, "party", reviewed.public_id)
        reservations.settle_offline(owner, SLUG, party_booking.public_id, key=uuid.uuid4(), kind="payment",
                                    amount_cents=15000, reference="Deposit by card in studio")

        # A saved message: its editor (scheduling/email_template_form.html) shares the token list with school admin.
        from core.models import SchoolEmailTemplate
        saved_message = SchoolEmailTemplate.objects.create(
            school=school, purpose="bookings", name="Party prep checklist", subject="Getting ready for your party",
            body="<p>Hi {{customer_name}},</p><p>Here is what to bring to your party on {{booking_date}}.</p>")

        workshop_bookings = Reservation.objects.filter(profile=profile, workshop_request__session__offering=offering)
        by_name = {item.snapshot["name"]: item for item in workshop_bookings}
        package = offering.party_packages.first() or offering.party_packages.create(
            name="Studio celebration", participant_limit=8, total=350, deposit=100, duration_minutes=90)
        catalog = InventoryCatalog.objects.get(profile=profile)
    return {
        "bookings": SLUG,
        "room": first_location.rooms.first().pk,
        "package": package.pk,
        "design": catalog.choice_groups.filter(tracks_stock=True).first().options.first().pk,
        "variant": catalog.items.first().pk,
        "location": first_location.pk,
        "offering": offering.pk,
        "session": Session.objects.filter(offering=offering).order_by("starts_at").first().pk,
        "catalog": catalog.pk,
        "stock": StockLevel.objects.filter(location=first_location).order_by("pk").first().pk,
        "reservation_paid": by_name["Jordan Miller"].public_id,
        "booked_session": by_name["Jordan Miller"].workshop_request.session_id,
        "participant_paid": by_name["Jordan Miller"].workshop_request.participants.order_by("pk").first().pk,
        "reservation_prepared": by_name["Alex Chen"].public_id,
        "reservation_closed": by_name["Sam Rivera"].public_id,
        "party_pending": parties[0].public_id,
        "template": saved_message.pk,
        "reservation_party": party_booking.public_id,
        "users": {"bookings_owner": owner, "bookings_scheduler": users["stitch.scheduler"]},
    }

def review_party(owner, public_id, room_id):

    from django.test import Client
    from django.urls import reverse
    from scheduling.models import PartyRequest

    reviewed = PartyRequest.objects.get(public_id=public_id)
    staff = Client()
    staff.force_login(owner)
    detail = reverse("scheduling:party_detail", kwargs={"school_slug": SLUG, "public_id": reviewed.public_id})
    page = staff.get(detail)
    assert page.status_code == 200, page.status_code
    materials = page.context["form"].material_forms
    response = staff.post(detail, {
        **(rendered_formset(materials) if materials is not None else {}),
        "revision": str(reviewed.revision), "status": "reviewed", "room": str(room_id),
        "duration_minutes": "120", "proposed_total": "640.00", "proposed_deposit": "150.00",
        "preparation_notes": "Set up eight stations by the window."})
    form = response.context and response.context.get("form")
    assert response.status_code == 302, (response.status_code, form and (form.errors, form.material_forms.errors))


def prepare_payments(placeholders, owner):
    """Add fictional provider evidence only after the normal booking captures."""
    from core.payments.models import LedgerEntry, PaymentAccount, PaymentAttempt
    from core.payments.service import totals
    from scheduling import reservations, terminal_payments
    from scheduling.models import PartyRequest, Reservation, SquareTerminal

    inquiry = PartyRequest.objects.get(public_id=placeholders["party_pending"])
    if inquiry.status != "reviewed":
        review_party(owner, inquiry.public_id, placeholders["room"])
    # The unpaid statement displays its reservation UUID.
    with fixed_identifiers(seed=20261111):
        unpaid = reservations.create_reservation(owner, SLUG, "party", inquiry.public_id, staff_managed=True)
    placeholders.update(unpaid=unpaid.public_id, unpaid_order=unpaid.order_id)

    for key, provider in (("reservation_prepared", "stripe"), ("reservation_party", "square")):
        item = Reservation.objects.get(public_id=placeholders[key])
        order = item.order
        account = PaymentAccount.objects.create(
            school=order.school, provider=provider, reference="fixture-" + provider,
            location_reference="fixture-studio" if provider == "square" else "",
            scope="platform_demo", enabled=True)
        order.account = account
        order.merchant_reference = account.reference
        order.save(update_fields=["account", "merchant_reference"])
        entry = LedgerEntry.objects.create(
            order=order, school=order.school, environment="test", key=uuid.uuid4(),
            kind="payment", channel=provider, amount_cents=2500, reference="fixture-" + provider + "-12345678")
        PaymentAttempt.objects.create(
            order=order, account=account, amount_cents=entry.amount_cents, state="paid",
            provider_intent="fixture-" + provider + "-12345678", entry=entry,
            expires_at=FIXED_NOW + timedelta(minutes=15))
        if provider == "square":
            for counter in ("Front desk", "Workshop"):
                SquareTerminal.objects.create(
                    location_id=placeholders["location"], account=account, name=counter,
                    device_id="fixture-" + counter.lower().replace(" ", "-"), status="paired", simulation=True)
            amounts = totals(order)
            cash = terminal_payments.record(owner, SLUG, item.public_id, {
                "key": uuid.uuid4(), "amount": "20", "method": "cash", "confirm": True,
                "paid_on": terminal_payments.studio_today(item),
                "expected_balance": amounts["outstanding_cents"], "expected_total": amounts["total_cents"],
            })
            placeholders["cash_id"] = cash.pk


def payment_in_progress(placeholders, owner, state):
    from core.payments.models import Refund
    from scheduling.models import Reservation

    item = Reservation.objects.get(public_id=placeholders["reservation_party"])
    item.order.attempts.filter(state__in=["open", "unknown"]).update(state="expired", terminal_status="CANCELED")
    if state in ("pending", "unknown"):
        item.order.attempts.create(
            account=item.order.account, state="open" if state == "pending" else "unknown",
            amount_cents=2000, collection_method="terminal", requested_by=owner,
            device_reference="fixture-front-desk", terminal_status="PENDING" if state == "pending" else "",
            terminal_checkout_id="fixture_checkout" if state == "pending" else None, submitted_at=FIXED_NOW,
            expires_at=FIXED_NOW + timedelta(minutes=10))
    else:
        Refund.objects.create(attempt=item.order.attempts.get(state="paid"), actor=owner, key=uuid.uuid4(),
                              amount_cents=1000, state="pending", reason="One fewer guest")


def prepare_communications(placeholders):
    """Opt in only for the final group, leaving plain-template callers intact."""
    from django.db import transaction
    from scheduling.booking_email_templates import seed_defaults
    from scheduling.message_models import BookingMessage
    from scheduling.models import Reservation

    booking = Reservation.objects.select_related("profile__school").get(public_id=placeholders["reservation_paid"])
    booking.profile.notification_preferences = {"booking_canceled": False, "booking_updated": True}
    booking.profile.save(update_fields=["notification_preferences"])
    school = booking.profile.school
    school.feature_flags = {**school.feature_flags, "enable_email_branding": True}
    school.use_email_branding = True
    school.save(update_fields=["feature_flags", "use_email_branding"])
    with transaction.atomic():
        seed_defaults(booking.profile)
    inactive = school.email_templates.get(purpose="bookings", booking_event="workshop_confirmation")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    placeholders["inactive_event"] = inactive.pk
    BookingMessage.objects.create(
        profile=booking.profile, reservation=booking, recipient="jordan@example.test",
        event_key="visual-failed", group_key="visual-failed", subject="Workshop details",
        body="We look forward to seeing you at the workshop.", state="failed", result_code="not_accepted")
