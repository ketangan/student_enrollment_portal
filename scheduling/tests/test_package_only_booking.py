from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.urls import reverse

from core.payments.models import PaymentOrder
from scheduling import booking_policies, party_policy, staff_parties
from scheduling.models import PartyPackage, PartyRequest, Reservation, Session
from scheduling.party_forms import PartyInquiryForm, PartyPackageForm
from scheduling.tests.test_parties import party_offering, begin, send
from scheduling.tests.test_party_packages import package, direct_party, package_data

pytestmark = pytest.mark.django_db


@pytest.fixture
def policy(monkeypatch):
    value = {"packages_only": True, "default_extra_participants": 2, "default_extra_price": "65.00"}
    monkeypatch.setattr(party_policy, "load_school_config", lambda slug:
        SimpleNamespace(raw={"scheduling": {"party_booking": value}}))
    return value


def staff_data(member, slot, **changes):
    data = QueryDict(mutable=True)
    data.update({"request_token": staff_parties.token_for(member.user, member.profile, slot.package.offering),
        "offering": str(slot.package.offering_id), "package": str(slot.package_id), "party_slot": str(slot.pk),
        "organizer_name": "Phone guest", "organizer_email": "phone@example.com", "occasion": "Birthday",
        "group_size": "6", "participant_estimate": "7-9 guests", "age_range": "7-9", **changes})
    return data


def test_approval_package_reuses_review_without_payment(client, package, policy, booking_member):
    from scheduling.tests.test_parties import review_data
    from scheduling.reservations import create_reservation
    policy["allow_approval_packages"] = True
    data = package_data(client, package)
    response = send(client, package.offering, data)
    assert response.status_code == 302 and "/party-received/" in response.url
    item = PartyRequest.objects.get()
    assert item.status == "pending" and item.package_id == package.pk
    assert item.starts_at and item.ends_at and item.proposed_total == package.total
    assert not Reservation.objects.exists() and not PaymentOrder.objects.exists()
    assert send(client, package.offering, data).status_code == 302
    assert PartyRequest.objects.count() == 1
    client.force_login(booking_member.user)
    kwargs = {"school_slug": booking_member.profile.school.slug}
    assert client.get(reverse("scheduling:parties", kwargs=kwargs)).status_code == 200
    detail = reverse("scheduling:party_detail", kwargs={**kwargs, "public_id": item.public_id})
    assert client.get(detail).status_code == 200
    assert client.post(detail, review_data(item)).status_code == 302
    item.refresh_from_db()
    assert item.status == "reviewed"
    assert not Reservation.objects.exists() and not PaymentOrder.objects.exists()
    booking_member.profile.native_reservations_enabled = True
    booking_member.profile.save(update_fields=["native_reservations_enabled"])
    reservation = create_reservation(booking_member.user, booking_member.profile.school.slug,
        "party", item.public_id, 40000, 10000, source_revision=item.revision,
        online=False, staff_managed=True)
    assert reservation.state == "confirmed"
    assert reservation.order.total_cents == 40000 and reservation.order.deposit_cents == 10000
    assert not reservation.order.entries.exists()


def test_approval_package_requires_preferred_time(client, package, policy):
    policy["allow_approval_packages"] = True
    data = package_data(client, package)
    data["starts_at"] = ""
    response = send(client, package.offering, data)
    assert response.status_code == 400
    assert "starts_at" in response.context["form"].errors
    assert not PartyRequest.objects.exists()


def test_staff_approval_package_does_not_reserve_or_charge(client, direct_party, policy, booking_member):
    policy["allow_approval_packages"] = True
    package = direct_party.package
    package.booking_mode = "review"
    package.save(update_fields=["booking_mode"])
    data = staff_data(booking_member, direct_party, party_slot="",
        starts_at=(direct_party.starts_at + timedelta(days=2)).isoformat())
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    assert item, form.errors
    assert item.status == "pending" and item.package_id == package.pk
    assert not Reservation.objects.exists() and not PaymentOrder.objects.exists()
    repeated, _ = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    assert repeated.pk == item.pk


def test_mixed_package_policy_keeps_direct_checkout(client, direct_party, policy):
    policy["allow_approval_packages"] = True
    data = package_data(client, direct_party.package)
    data.update(party_slot=direct_party.pk, starts_at="")
    response = send(client, direct_party.package.offering, data)
    assert response.status_code == 302 and "/pay/" in response.url
    assert Reservation.objects.count() == PaymentOrder.objects.count() == 1


def test_package_editor_preserves_approval_choice(package, policy, booking_member):
    policy["allow_approval_packages"] = True
    form = PartyPackageForm(instance=package, profile=booking_member.profile)
    assert not form.fields["booking_mode"].disabled
    assert form["booking_mode"].value() == "review"


def test_approval_policy_requires_boolean(policy):
    policy["allow_approval_packages"] = "yes"
    with pytest.raises(ValidationError, match="allow_approval_packages"):
        party_policy.party_policy(SimpleNamespace(slug="test"))


@pytest.fixture
def acknowledgments(monkeypatch):
    value = {"revision": "policy-v1", "waiver": "A signed guardian waiver is required.",
        "attendance": "One seat per participant, with {observers} observers.",
        "policy": "I accept the booking policy."}
    monkeypatch.setattr(booking_policies, "load_school_config", lambda slug:
        SimpleNamespace(raw={"scheduling": {"booking_policies": {
            "source_url": "https://example.com/policy", "party_acknowledgments": value}}}))
    return value


@pytest.mark.parametrize("forged_consent", [False, True])
def test_staff_booking_leaves_customer_acknowledgments_outstanding(
        booking_member, direct_party, policy, acknowledgments, client, forged_consent):
    from scheduling.customer_edits import party_initial
    data = staff_data(booking_member, direct_party)
    if forged_consent:
        data.update({f"{kind}_acknowledged": "on" for kind in ("waiver", "attendance", "policy")})
    client.force_login(booking_member.user)
    url = reverse("scheduling:staff_party_create", kwargs={"school_slug": booking_member.profile.school.slug})
    page = client.get(url, {"offering": direct_party.package.offering_id})
    assert page.status_code == 200
    assert page.context["form"].acknowledgment_fields == []
    response = client.post(url, data)
    assert response.status_code == 302
    item = PartyRequest.objects.get()
    reservation = item.reservation
    assert response.url.endswith(f"/reservations/{reservation.public_id}/")
    assert reservation.state == "confirmed" and reservation.snapshot["staff_managed"]
    assert reservation.order.total_cents == 49500 and not reservation.order.entries.exists()
    record = item.offering_snapshot["acknowledgments"]
    assert record["revision"] == "policy-v1" and record["source_url"] == "https://example.com/policy"
    assert "accepted_at" not in record
    assert all(value["accepted"] is False for value in record["items"].values())
    assert record["items"]["attendance"]["text"] == acknowledgments["attendance"].replace(
        "{observers}", str(direct_party.package.included_observers))
    assert all(party_initial(reservation)[f"{kind}_acknowledged"] is False for kind in record["items"])
    assert client.post(url, data).status_code == 302
    assert PartyRequest.objects.count() == Reservation.objects.count() == PaymentOrder.objects.count() == 1
    item.refresh_from_db()
    assert item.offering_snapshot["acknowledgments"] == record


def test_customer_acknowledgments_still_required_and_recorded(client, direct_party, policy, acknowledgments):
    data = package_data(client, direct_party.package)
    data["party_slot"] = direct_party.pk
    assert send(client, direct_party.package.offering, data).status_code == 400
    assert not PartyRequest.objects.exists() and not PaymentOrder.objects.exists()
    for kind in ("waiver", "attendance", "policy"):
        data[f"{kind}_acknowledged"] = "on"
    assert send(client, direct_party.package.offering, data).status_code == 302
    record = PartyRequest.objects.get().offering_snapshot["acknowledgments"]
    assert record["accepted_at"] and all(value["accepted"] for value in record["items"].values())


def test_staff_required_field_errors_remain_actionable(client, booking_member, direct_party, policy, acknowledgments):
    client.force_login(booking_member.user)
    url = reverse("scheduling:staff_party_create", kwargs={"school_slug": booking_member.profile.school.slug})
    response = client.post(url, staff_data(booking_member, direct_party, organizer_email="invalid"))
    assert response.status_code == 400
    assert set(response.context["form"].errors) == {"organizer_email"}
    assert b"Enter a valid email address" in response.content
    assert not Reservation.objects.exists()


@pytest.mark.parametrize("field,value", [("package", ""), ("package", "999999"), ("party_slot", ""), ("party_slot", "999999")])
def test_public_cannot_fall_back_to_custom(client, direct_party, policy, field, value):
    data = package_data(client, direct_party.package)
    data["party_slot"] = direct_party.pk
    data[field] = value
    assert send(client, direct_party.package.offering, data).status_code == 400
    assert not PartyRequest.objects.exists() and not PaymentOrder.objects.exists()


def test_review_and_missing_packages_fail_closed(client, package, policy):
    data = package_data(client, package)
    assert send(client, package.offering, data).status_code == 400
    package.delete()
    form = PartyInquiryForm(data, offering=package.offering)
    assert form.package_mode and form.fields["package"].required
    assert not form.is_valid() and "package" in form.errors
    assert not PartyRequest.objects.exists()


def test_public_package_uses_exact_count_and_ignores_custom_fields(client, direct_party, policy):
    data = package_data(client, direct_party.package)
    data.update(party_slot=direct_party.pk, participant_estimate="7-9 guests", proposed_total="1",
                starts_at="bad", duration_minutes="5", space="studio")
    assert send(client, direct_party.package.offering, data).status_code == 302
    reservation = Reservation.objects.get()
    assert reservation.quantity == 6 and reservation.order.total_cents == 49500
    assert reservation.starts_at == direct_party.starts_at
    assert reservation.ends_at - reservation.starts_at == timedelta(minutes=90)
    assert reservation.snapshot["participant_estimate"] == "7-9 guests"
    assert reservation.snapshot["space"] == "exclusive"
    assert send(client, direct_party.package.offering, data).status_code == 302
    assert Reservation.objects.count() == 1


def test_staff_uses_same_package_and_time_and_retry_preserves_snapshot(booking_member, direct_party, policy, client):
    data = staff_data(booking_member, direct_party, proposed_total="1", starts_at="bad", duration_minutes="1", space="studio")
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    assert form.is_valid(), form.errors
    reservation = item.reservation
    assert reservation.quantity == 6 and reservation.order.total_cents == 49500
    assert reservation.state == "confirmed" and reservation.snapshot["staff_managed"]
    assert reservation.starts_at == direct_party.starts_at
    assert not reservation.order.entries.exists()
    direct_party.package.total = Decimal("500")
    direct_party.package.save()
    direct_party.is_published = False
    direct_party.save()
    repeated, _ = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    assert repeated.pk == item.pk and Reservation.objects.count() == 1
    reservation.order.refresh_from_db()
    assert reservation.order.total_cents == 49500
    changed = data.copy()
    changed["group_size"] = "5"
    rejected, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug, changed)
    assert rejected is None and "already saved" in str(form.errors)
    client.force_login(booking_member.user)
    url = reverse("scheduling:staff_party_create", kwargs={"school_slug": booking_member.profile.school.slug})
    assert client.post(url, data).url.endswith(f"/reservations/{reservation.public_id}/")


def test_staff_party_calendar_return_preserves_context_and_existing_writer(booking_member, direct_party, policy, client):
    member = booking_member
    member.profile.calendar_enabled = True
    member.profile.save(update_fields=["calendar_enabled"])
    client.force_login(member.user)
    kwargs = {"school_slug": member.profile.school.slug}
    calendar = reverse("scheduling:workspace", kwargs=kwargs) + "?view=calendar&range=week&date=2026-12-01"
    path = reverse("scheduling:staff_party_create", kwargs=kwargs) + "?" + urlencode({"calendar": calendar})
    response = client.get(path + "&" + urlencode({"offering": direct_party.package.offering_id}))
    assert response.context["calendar_return"] == calendar
    data = staff_data(member, direct_party)
    saved = client.post(path, data)
    assert saved.status_code == 302 and saved.url == calendar
    assert client.post(path, data).url == calendar
    assert Reservation.objects.count() == 1
    reservation = Reservation.objects.get()
    assert reservation.order.total_cents == 49500 and not reservation.order.entries.exists()


def test_calendar_party_editor_prefills_available_time_and_saves_once(booking_member, direct_party, policy, client):
    member = booking_member
    member.profile.calendar_enabled = True
    member.profile.save(update_fields=["calendar_enabled"])
    client.force_login(member.user)
    path = reverse("scheduling:staff_party_create", kwargs={"school_slug": member.profile.school.slug})
    params = {"offering": direct_party.package.offering_id, "starts_at": direct_party.starts_at.isoformat()}
    response = client.get(path, params, HTTP_X_CALENDAR_EDITOR="1")
    assert response.status_code == 200 and response.context["calendar_editor"]
    assert response.context["form"].initial["party_slot"] == direct_party.pk
    assert response.context["form"].slot_capacity[str(direct_party.pk)] == direct_party.package.room.capacity
    assert b"data-calendar-editor" in response.content
    assert b"compact-party-editor" in response.content
    assert b"data-calendar-close" in response.content
    listing = client.get(reverse("scheduling:reservations", kwargs={"school_slug": member.profile.school.slug}))
    assert b'data-calendar-new="party"' in listing.content
    assert listing.context["party_create_choices"][0]["createUrl"] == path + f"?offering={direct_party.package.offering_id}"
    params["starts_at"] = (direct_party.starts_at + timedelta(minutes=15)).isoformat()
    unavailable = client.get(path, params, HTTP_X_CALENDAR_EDITOR="1")
    assert b"No party is offered at the selected time" in unavailable.content
    assert not unavailable.context["form"].initial.get("party_slot")
    params["starts_at"] = "invalid"
    assert client.get(path, params, HTTP_X_CALENDAR_EDITOR="1").status_code == 200
    data = staff_data(member, direct_party)
    for _ in range(2):
        saved = client.post(path, data, HTTP_X_CALENDAR_EDITOR="1")
        assert saved.status_code == 200 and saved.json() == {"saved": True}
    assert Reservation.objects.count() == 1
    assert Reservation.objects.get().order.total_cents == 49500
    member.profile.calendar_enabled = False
    member.profile.save(update_fields=["calendar_enabled"])
    assert client.get(path, params, HTTP_X_CALENDAR_EDITOR="1").status_code == 404


def test_party_remaining_places_use_peak_overlap_and_bounded_queries(booking_member, direct_party, policy, django_assert_num_queries):
    from scheduling.reservations import party_slot_remaining
    from scheduling.models import PartySlot
    direct_party.package.space = "shared"
    direct_party.package.save(update_fields=["space"])
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug,
        staff_data(booking_member, direct_party, group_size="2"))
    assert item, form.errors
    reservation = item.reservation
    reservation.ends_at = reservation.starts_at + timedelta(minutes=30)
    reservation.save(update_fields=["ends_at"])
    later = PartySlot.objects.create(package=direct_party.package, starts_at=reservation.ends_at)
    with django_assert_num_queries(2):
        remaining = party_slot_remaining(PartySlot.objects.filter(pk__in=[direct_party.pk, later.pk]))
    assert remaining[str(direct_party.pk)] == direct_party.package.room.capacity - 2
    assert remaining[str(later.pk)] == direct_party.package.room.capacity
    assert party_slot_remaining(PartySlot.objects.none()) == {}


@pytest.mark.parametrize("changes", [{"package": ""}, {"party_slot": ""}, {"offering": "999999"}, {"request_token": "bad"}])
def test_staff_rejects_custom_or_invalid_booking(booking_member, direct_party, policy, changes):
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug,
        staff_data(booking_member, direct_party, **changes))
    assert item is None and form.errors
    assert not PartyRequest.objects.exists() and not PaymentOrder.objects.exists()


def test_staff_stale_quote_and_conflict_roll_back(booking_member, direct_party, policy, client):
    data = staff_data(booking_member, direct_party)
    direct_party.package.total = Decimal("500")
    direct_party.package.save()
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    assert item is None and "changed" in str(form.errors)
    first = staff_data(booking_member, direct_party)
    item, _ = staff_parties.create(booking_member.user, booking_member.profile.school.slug, first)
    client.force_login(booking_member.user)
    url = reverse("scheduling:staff_party_create", kwargs={"school_slug": booking_member.profile.school.slug})
    response = client.post(url, staff_data(booking_member, direct_party))
    assert response.status_code == 400
    assert PartyRequest.objects.count() == Reservation.objects.count() == PaymentOrder.objects.count() == 1


def test_new_defaults_do_not_change_existing_packages(booking_member, package, policy):
    new = PartyPackageForm(profile=booking_member.profile)
    assert new.initial["additional_participant_limit"] == 2
    assert new.initial["additional_participant_price"] == Decimal("65")
    assert new.initial["booking_mode"] == "direct" and new.fields["booking_mode"].disabled
    old = PartyPackageForm(profile=booking_member.profile, instance=package)
    assert old.initial["additional_participant_limit"] == 0
    assert old.initial["additional_participant_price"] == 0
    package.refresh_from_db()
    assert package.total == 450 and package.booking_mode == "review"
    data = {"offering": package.offering_id, "name": "New", "participant_limit": 6, "duration_minutes": 90,
            "total": "450", "space": "exclusive", "save_action": "publish"}
    form = PartyPackageForm(data, profile=booking_member.profile)
    assert not form.is_valid() and {"room", "tax_rate"} <= form.errors.keys()
    data["save_action"] = "draft"
    form = PartyPackageForm(data, profile=booking_member.profile)
    assert form.is_valid(), form.errors
    saved = form.save()
    assert not saved.is_published and saved.booking_mode == "direct"
    assert saved.additional_participant_limit == 2 and saved.additional_participant_price == 65


def test_policy_change_invalidates_public_form(client, direct_party, policy):
    data = package_data(client, direct_party.package)
    data.update(party_slot=direct_party.pk)
    policy["packages_only"] = False
    assert send(client, direct_party.package.offering, data).status_code == 400
    assert not Reservation.objects.exists()


def test_studio_block_masks_party_slots_and_workshop_rows(booking_member, direct_party, policy, monkeypatch):
    from scheduling.experience.service import session_rows
    from scheduling import requests
    package = direct_party.package
    package.space = "studio"
    package.save()
    package.offering.price_per_participant = 65
    package.offering.save(update_fields=["price_per_participant"])
    item, _ = staff_parties.create(booking_member.user, booking_member.profile.school.slug, staff_data(booking_member, direct_party))
    form = PartyInquiryForm(offering=package.offering)
    assert not form.fields["party_slot"].queryset.exists()
    # Simulate a stale published session overlapping a newly blocked studio.
    session = Session.objects.create(offering=package.offering, room=package.room, starts_at=direct_party.starts_at,
        ends_at=item.ends_at, capacity=12, is_published=True)
    later = Session.objects.create(offering=package.offering, room=package.room, starts_at=item.ends_at,
        ends_at=item.ends_at + timedelta(hours=1), capacity=12, is_published=True)
    def published_session(session, catalog, *, require_intake):
        assert require_intake is True
        return True

    monkeypatch.setattr(requests, "accepts_reservations", published_session)
    rows = {row["id"]: row for row in session_rows(booking_member.profile)}
    assert rows[session.pk]["places"] == 0 and rows[later.pk]["places"] == 12
    item.reservation.state = "canceled"
    item.reservation.save()
    assert not PartyInquiryForm(offering=package.offering).fields["party_slot"].queryset.exists()
    session.is_published = False
    session.save(update_fields=["is_published"])
    assert PartyInquiryForm(offering=package.offering).fields["party_slot"].queryset.exists()


def test_staff_and_customer_pages_exclude_custom_controls(client, booking_member, direct_party, policy):
    offering = direct_party.package.offering
    page = client.get(reverse("scheduling:party_inquiry", kwargs={"school_slug": booking_member.profile.school.slug, "pk": offering.pk}))
    assert page.status_code == 200 and b"Custom group / request a quote" not in page.content
    client.force_login(booking_member.user)
    page = client.get(reverse("scheduling:staff_party_create", kwargs={"school_slug": booking_member.profile.school.slug}), {"offering": offering.pk})
    assert page.status_code == 200 and b'id="party-submit">Save</button>' in page.content
    assert b'name="duration_minutes"' not in page.content
    assert b"Package summary" not in page.content
    assert b'name="participant_estimate"' not in page.content
    assert b'name="group_size"' in page.content
    assert "participant_estimate" not in page.context["form"].fields


def test_staff_count_is_authoritative_and_ignores_legacy_estimate(booking_member, direct_party, policy):
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug,
        staff_data(booking_member, direct_party, participant_estimate="not even a range"))
    assert item is not None, form.errors
    assert item.group_size == item.reservation.quantity == 6
    assert item.participant_estimate == ""
    assert item.reservation.snapshot["participant_estimate"] == ""


@pytest.mark.django_db(transaction=True)
def test_concurrent_staff_package_booking_retries_create_one_order(booking_member, direct_party, policy):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections
    data = staff_data(booking_member, direct_party)
    barrier = Barrier(2)

    def submit():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
            assert item is not None, form.errors
            return item.pk
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: submit(), range(2)))
    assert results[0] == results[1]
    assert Reservation.objects.count() == PaymentOrder.objects.count() == PartyRequest.objects.count() == 1


def test_staff_time_labels_use_location_timezone(booking_member, direct_party, policy):
    from zoneinfo import ZoneInfo
    from django.utils import timezone
    location = direct_party.package.offering.location
    location.timezone_name = "America/New_York"
    location.save()
    form = staff_parties.StaffPartyForm(profile=booking_member.profile, initial={"offering": direct_party.package.offering_id})
    label = form.fields["party_slot"].label_from_instance(direct_party)
    assert label == timezone.localtime(direct_party.starts_at, ZoneInfo("America/New_York")).strftime("%a, %b %d, %Y at %I:%M %p %Z")


def test_public_start_retry_survives_package_unpublishing(client, direct_party, policy):
    data = package_data(client, direct_party.package)
    data["party_slot"] = direct_party.pk
    url = reverse("scheduling:party_start", kwargs={"school_slug": direct_party.package.offering.location.profile.school.slug})
    url += f"?offering={direct_party.package.offering_id}"
    assert client.post(url, data).status_code == 302
    direct_party.package.is_published = False
    direct_party.package.save()
    assert client.post(url, data).status_code == 302
    assert Reservation.objects.count() == 1


def test_reassigned_staff_cannot_retrieve_previous_booking(booking_member, direct_party, policy):
    data = staff_data(booking_member, direct_party)
    staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    booking_member.all_locations = False
    booking_member.save()
    booking_member.locations.clear()
    item, form = staff_parties.create(booking_member.user, booking_member.profile.school.slug, data)
    assert item is None and form.errors
    assert Reservation.objects.count() == 1


@pytest.mark.parametrize("value", [None, [], {"packages_only": "yes"},
    {"maximum_participants": 0}, {"maximum_participants": True},
    {"default_extra_price": "invalid"}, {"default_extra_price": "NaN"},
    {"default_extra_price": "Infinity"}, {"default_extra_price": "-1"},
    {"default_extra_price": "1.001"}, {"default_extra_participants": -1}])
def test_invalid_party_policy_fails_closed(monkeypatch, value):
    monkeypatch.setattr(party_policy, "load_school_config", lambda slug:
        SimpleNamespace(raw={"scheduling": {"party_booking": value}}))
    with pytest.raises(ValidationError):
        party_policy.party_policy(SimpleNamespace(slug="policy-test"))


def test_staff_late_booking_failure_preserves_form(client, booking_member, direct_party, policy, monkeypatch):
    def unavailable(*args, **kwargs):
        raise ValidationError("Payment account is unavailable.")
    monkeypatch.setattr(staff_parties, "reserve_package", unavailable)
    client.force_login(booking_member.user)
    path = reverse("scheduling:staff_party_create", kwargs={"school_slug": booking_member.profile.school.slug})
    response = client.post(path, staff_data(booking_member, direct_party))
    assert response.status_code == 400
    assert b"Payment account is unavailable" in response.content
    assert response.context["form"]["organizer_name"].value() == "Phone guest"
    assert not PartyRequest.objects.exists()
