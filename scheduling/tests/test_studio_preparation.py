from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from scheduling.access import require_location_access
from scheduling.models import Camp, Reservation, SchedulingMembership, SchedulingProfile, Session
from scheduling.studio_preparation import summary
from .test_inventory import stock, reserve, confirm, url
from .test_camps import camp, register
from .test_reservations import inventory, party_request, reserve as reserve_party, path
from .test_location_access import two_locations

pytestmark = pytest.mark.django_db


def query(item, **changes):
    reservation = item if isinstance(item, Reservation) else item.reservation
    source = reservation.workshop_request or reservation.party_request or reservation.camp_registration
    offering = (source.session.offering if reservation.workshop_request_id else
        source.camp.offering if reservation.camp_registration_id else source.offering)
    day = timezone.localtime(item.starts_at, ZoneInfo(offering.location.timezone_name)).date()
    return {"date": day.isoformat(), "period": "week", **changes}


def test_read_only_roster_material_totals_and_constant_queries(stock):
    s = stock
    item = reserve(s); confirm(s, item)
    item.workshop_request.purchaser_phone = "3105550199"
    item.workshop_request.purchaser_email = "prep@example.invalid"
    item.workshop_request.save(update_fields=["purchaser_phone", "purchaser_email"])
    endpoint = url(s, "studio_preparation")
    response = s.client.get(endpoint, query(item))
    assert response.status_code == 200
    assert b'href="tel:3105550199"' in response.content
    assert b'href="mailto:prep@example.invalid"' in response.content
    assert b'class="prep-contact-links"' in response.content
    assert b"Child" in response.content and b"Cat" in response.content and b"Blue" in response.content
    assert response.context["studios"][0]["totals"][0]["quantity"] == 1
    assert b"Still to pull" not in response.content
    assert b"prep-materials" not in response.content
    assert response.context["location_action"] == endpoint
    profile, _ = require_location_access(s.user, s.school.slug, capability="reservations")
    with CaptureQueriesContext(connection) as first:
        summary(profile, [s.location], item.starts_at.date() - timedelta(days=1), 7)
    other = reserve(s); confirm(s, other)
    with CaptureQueriesContext(connection) as second:
        result = summary(profile, [s.location], item.starts_at.date() - timedelta(days=1), 7)
    assert len(first) == len(second) <= 7
    assert len(result[0]["entries"]) == 2 and result[0]["totals"][0]["quantity"] == 2
    item.refresh_from_db()
    item.prepared_at = timezone.now(); item.save(update_fields=["prepared_at"])
    result = s.client.get(endpoint, query(item)).context["studios"]
    assert result[0]["totals"][0]["quantity"] == 1
    assert len(result[0]["entries"]) == 2
    assert s.client.post(endpoint, {}).status_code == 405
    s.level.refresh_from_db()
    assert s.level.on_hand == 5


@pytest.mark.parametrize("state", ["held", "canceled", "review", "completed"])
def test_only_confirmed_bookings(stock, state):
    item = reserve(stock)
    Reservation.objects.filter(pk=item.pk).update(state=state)
    assert not stock.client.get(url(stock, "studio_preparation"), query(item)).context["studios"]


@pytest.mark.parametrize("hour, minute, day_counts", [(10, 0, [3]), (23, 30, [1, 2])])
def test_overlapping_half_hour_starts_stay_in_separate_ordered_groups(stock, hour, minute, day_counts):
    s = stock
    zone = ZoneInfo(s.location.timezone_name)
    day = timezone.localdate(timezone=zone) + timedelta(days=30)
    day += timedelta(days=(7 - day.weekday()) % 7)
    s.session.starts_at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    s.session.ends_at = s.session.starts_at + timedelta(hours=1)
    s.session.save(update_fields=["starts_at", "ends_at"])
    first = reserve(s); confirm(s, first)
    original = s.session
    items = [first]
    for minutes in (30, 60):
        s.session = Session.objects.create(offering=s.offering, room=s.room,
            starts_at=original.starts_at + timedelta(minutes=minutes),
            ends_at=original.ends_at + timedelta(minutes=minutes), capacity=10, is_published=True)
        item = reserve(s); confirm(s, item)
        items.append(item)
    page = s.client.get(url(s, "studio_preparation"), query(first))
    days = page.context["studios"][0]["days"]
    assert [len(day["slots"]) for day in days] == day_counts
    slots = [slot for day in days for slot in day["slots"]]
    assert [[entry["item"].pk for entry in slot["entries"]] for slot in slots] == [[item.pk] for item in items]
    assert [slot["start"] for slot in slots] == [item.starts_at for item in items]


@pytest.mark.parametrize("params", [{"date": "bad"}, {"date": "9999-12-31"}, {"period": "year"}, {"location": "9999999"}])
def test_invalid_filters_never_broaden_results(stock, params):
    item = reserve(stock); confirm(stock, item)
    response = stock.client.get(url(stock, "studio_preparation"), query(item, **params))
    assert response.status_code == 200 and not response.context["studios"]


def test_default_dates_empty_and_feature_guard(stock):
    endpoint = url(stock, "studio_preparation")
    assert b"No confirmed bookings" in stock.client.get(endpoint).content
    stock.profile.capabilities = []; stock.profile.save()
    assert stock.client.get(endpoint).status_code == 404
    stock.client.logout()
    assert stock.client.get(endpoint).status_code == 302


def test_plain_post_preserves_roster_filters_without_redirecting_elsewhere(stock):
    from urllib.parse import urlencode, urlsplit, parse_qs
    s = stock
    item = reserve(s)
    confirm(s, item)
    response = s.client.get(url(s, 'studio_preparation'), query(item, location=s.location.pk))
    entry = response.context['studios'][0]['entries'][0]
    assert parse_qs(urlsplit(entry['action_url']).query)['date'] == [query(item)['date']]
    params = {**query(item, location=s.location.pk), 'completed': '1', 'hide_prepared': '1',
        'next': 'https://example.invalid/', 'edit': 'stale'}
    endpoint = url(s, 'studio_preparation_update', public_id=item.public_id)
    person = item.workshop_request.participants.get()
    response = s.client.post(endpoint + '?' + urlencode(params), {
        'action': 'ready', 'participant': str(person.pk), 'edit_revision': entry['revision']})
    assert response.status_code == 302
    destination = urlsplit(response['Location'])
    assert not destination.netloc and destination.path == url(s, 'studio_preparation')
    assert parse_qs(destination.query) == {key: [str(value)] for key, value in params.items()
        if key not in {'next', 'edit'}}


def test_other_school_cannot_read_roster(stock):
    from core.models import School
    s = stock
    item = reserve(s); confirm(s, item)
    school = School.objects.create(slug="separate-studio")
    profile = SchedulingProfile.objects.create(school=school, enabled=True, capabilities=["reservations"])
    target = url(s, "studio_preparation").replace(s.school.slug, school.slug)
    assert s.client.get(target).status_code == 404
    SchedulingMembership.objects.create(profile=profile, user=s.user, role="viewer")
    assert b"Child" not in s.client.get(target, query(item)).content


def test_used_materials_and_saved_units(stock):
    s = stock
    item = reserve(s); confirm(s, item)
    item.snapshot["materials"] = [{"material_id": s.material.pk, "name": "Saved fabric", "unit": "pieces"}]
    item.save(update_fields=["snapshot"])
    response = s.client.get(url(s, "studio_preparation"), query(item))
    assert response.context["studios"][0]["totals"][0]["name"] == "Saved fabric"
    item.stock_allocations.update(consumed_at=timezone.now())
    response = s.client.get(url(s, "studio_preparation"), query(item))
    assert b"Materials used" in response.content and not response.context["studios"][0]["totals"]


@pytest.mark.parametrize("role", ["owner", "scheduler", "viewer"])
def test_location_permissions(two_locations, booking_member, client, role):
    mine, other, item, forbidden, party = two_locations
    Reservation.objects.filter(pk__in=[item.pk, forbidden.pk, party.pk]).update(state="confirmed")
    booking_member.role = role; booking_member.save()
    client.force_login(booking_member.user)
    endpoint = path(booking_member, "studio_preparation")
    response = client.get(endpoint, query(item))
    assert len(response.context["studios"]) == 1
    assert b"Private other" not in response.content
    assert not client.get(endpoint, query(item, location=other[1].location_id)).context["studios"]
    booking_member.is_active = False; booking_member.save()
    assert client.get(endpoint).status_code == 404


def test_local_midnight_and_day_week_boundaries(stock):
    s = stock
    s.location.timezone_name = "America/Los_Angeles"; s.location.save()
    item = reserve(s); confirm(s, item)
    local = datetime(2026, 11, 1, 23, 30, tzinfo=ZoneInfo(s.location.timezone_name))
    Reservation.objects.filter(pk=item.pk).update(starts_at=local, ends_at=local + timedelta(hours=1))
    endpoint = url(s, "studio_preparation")
    params = {"date": "2026-11-01", "period": "day", "location": s.location.pk}
    assert len(s.client.get(endpoint, params).context["studios"]) == 1
    assert not s.client.get(endpoint, {**params, "date": "2026-11-02"}).context["studios"]
    assert not s.client.get(endpoint, {**params, "date": "2026-10-25", "period": "week"}).context["studios"]
    assert len(s.client.get(endpoint, {**params, "date": "2026-10-26", "period": "week"}).context["studios"]) == 1


def test_camp_middle_date_and_party_details(camp, inventory, booking_member, client):
    registration = register(camp)
    item = registration.reservation
    Reservation.objects.filter(pk=item.pk).update(state="confirmed")
    dates = list(item.occurrences.all())
    client.force_login(booking_member.user)
    endpoint = path(booking_member, "studio_preparation")
    response = client.get(endpoint, query(dates[1], period="day"))
    entries = response.context["studios"][0]["entries"]
    assert len(entries) == 1 and entries[0]["starts_at"] == dates[1].starts_at
    assert b"Camper 0" in response.content
    response = client.get(endpoint, query(item))
    assert len(response.context["studios"][0]["entries"]) == 3
    party = reserve_party(booking_member, party_request(inventory, start=item.ends_at + timedelta(days=1)))
    Reservation.objects.filter(pk=party.pk).update(state="confirmed")
    response = client.get(endpoint, query(party, period="day"))
    assert response.context["studios"][0]["entries"][0]["item"].pk == party.pk
    assert b"Participant details not provided" in response.content


def test_camp_materials_are_counted_once_across_the_week(stock):
    s = stock
    second = Session.objects.create(offering=s.offering, room=s.room,
        starts_at=s.session.starts_at + timedelta(days=1), ends_at=s.session.ends_at + timedelta(days=1),
        capacity=10, is_published=True)
    camp = Camp.objects.create(offering=s.offering, name="Two-day camp", price=10, is_open=True)
    camp.sessions.set([s.session, second])
    item = register(camp, count=1).reservation
    confirm(s, item)
    response = s.client.get(url(s, "studio_preparation"), query(item))
    studio = response.context["studios"][0]
    assert len(studio["entries"]) == 2
    assert studio["totals"][0]["quantity"] == item.stock_allocations.get().quantity == 1


def test_reservation_returns_to_same_preparation_dates(stock):
    from urllib.parse import urlencode
    s = stock
    item = reserve(s); confirm(s, item)
    back = url(s, "studio_preparation") + "?" + urlencode(query(item, location=s.location.pk))
    endpoint = url(s, "reservation_preparation", public_id=item.public_id)
    response = s.client.get(endpoint, {"prep": back})
    assert response.context["preparation_return"] == back
    assert b"Back to Studio Prep" in response.content
    assert all("prep=" in tab["url"] for tab in response.context["booking_navigation"]["section"]["tabs"])
    for unsafe in ("https://outside.invalid/", "//outside.invalid/", "/bookings/another-school/preparation/", "x" * 2049):
        response = s.client.get(endpoint, {"prep": unsafe})
        assert "preparation_return" not in response.context
        assert b"Back to Studio Prep" not in response.content


@pytest.mark.parametrize("period", ["day", "week", "month"])
def test_print_report_notes_filters_and_read_only(stock, period):
    s = stock
    item = reserve(s); confirm(s, item)
    item.notes.create(actor=s.user, body="Keep this note <script>safe</script>")
    params = query(item, period=period, print="1", location=s.location.pk)
    response = s.client.get(url(s, "studio_preparation"), params)
    assert response.status_code == 200
    assert "scheduling/studio_preparation_print.html" in [t.name for t in response.templates]
    assert b"Keep this note &lt;script&gt;safe&lt;/script&gt;" in response.content
    assert b'data-print-ready="true"' in response.content
    assert b'materials-summary' not in response.content
    assert b'writing-lines' in response.content if period == "day" else b'writing-lines' not in response.content
    if period == "month":
        assert response.context["print_start"].day == 1
        assert b'month-overview' in response.content
    assert not s.client.get(url(s, "studio_preparation"), {**params, "offering": "none"}).context["studios"]
    assert len(s.client.get(url(s, "studio_preparation"), {**params, "offering": s.offering.pk}).context["studios"]) == 1
    assert s.client.get(url(s, "studio_preparation"), {**params, "location": "999999"}).status_code == 400
    s.level.refresh_from_db()
    assert s.level.on_hand == 5


def test_print_month_boundaries_and_completed_materials(stock):
    s = stock
    item = reserve(s); confirm(s, item)
    zone = ZoneInfo("America/Los_Angeles")
    s.location.timezone_name = str(zone); s.location.save()
    Reservation.objects.filter(pk=item.pk).update(starts_at=datetime(2028, 2, 29, 23, 30, tzinfo=zone),
        ends_at=datetime(2028, 3, 1, 0, 30, tzinfo=zone), state="completed")
    params = {"date": "2028-02-15", "period": "month", "print": "1", "completed": "1"}
    response = s.client.get(url(s, "studio_preparation"), params)
    assert response.context["print_end"].day == 29
    assert len(response.context["studios"][0]["entries"]) == 1
    assert not response.context["studios"][0]["totals"]
    assert not s.client.get(url(s, "studio_preparation"), {**params, "date": "2028-03-01"}).context["studios"]
    assert not s.client.get(url(s, "studio_preparation"), {**params, "completed": "0"}).context["studios"]


def test_week_print_link_preserves_scope_and_excludes_other_week(stock):
    from urllib.parse import urlparse, parse_qs
    s = stock
    item = reserve(s); confirm(s, item)
    other = reserve(s); confirm(s, other)
    Reservation.objects.filter(pk=other.pk).update(starts_at=item.starts_at + timedelta(days=7),
        ends_at=item.ends_at + timedelta(days=7))
    endpoint = url(s, "studio_preparation")
    response = s.client.get(endpoint, query(item, location=s.location.pk, offering=s.offering.pk,
        hide_prepared="1", completed="1", edit="stale", staff="stale"))
    link = response.context["print_url"]
    params = parse_qs(urlparse(link).query)
    assert params == {"date": [query(item)["date"]], "period": ["week"], "location": [str(s.location.pk)],
        "offering": [str(s.offering.pk)], "hide_prepared": ["1"], "completed": ["1"], "print": ["1"]}
    printed = s.client.get(link)
    assert printed.status_code == 200
    assert [entry["item"].pk for entry in printed.context["studios"][0]["entries"]] == [item.pk]
    assert b'aria-label="Print selected week"' in response.content


def test_print_link_freezes_saved_location_and_default_week(stock):
    from urllib.parse import urlparse, parse_qs
    s = stock
    endpoint = url(s, "studio_preparation")
    s.client.get(endpoint, {"location": s.location.pk})
    page = s.client.get(endpoint)
    params = parse_qs(urlparse(page.context["print_url"]).query)
    assert params["location"] == [str(s.location.pk)]
    assert params["date"] == [page.context["print_start"].isoformat()]
    assert params["period"] == ["week"]
    s.client.get(endpoint, {"location": ""})
    assert s.client.get(page.context["print_url"]).context["selected_location"].pk == s.location.pk


def test_print_hide_prepared_filters_individual_rows_and_whole_bookings(stock):
    from scheduling.participant_preparation import apply, rows_for
    s = stock
    item = reserve(s, quantity=2); confirm(s, item)
    people = rows_for(item)
    apply(item, s.user, people[0]["key"], True)
    endpoint = url(s, "studio_preparation")
    params = query(item, print="1", hide_prepared="1")
    page = s.client.get(endpoint, params)
    assert len(page.context["studios"][0]["entries"][0]["print_rows"]) == 1
    assert not page.context["studios"][0]["entries"][0]["print_rows"][0]["prepared"]
    assert len(s.client.get(endpoint, {**params, "hide_prepared": "0"}).context["studios"][0]["entries"][0]["print_rows"]) == 2
    item.refresh_from_db()
    apply(item, s.user, people[1]["key"], True)
    assert not s.client.get(endpoint, params).context["studios"]


def test_print_location_scope_and_all_location_pages(two_locations, booking_member, client):
    mine, other, item, forbidden, party = two_locations
    Reservation.objects.filter(pk__in=[item.pk, forbidden.pk, party.pk]).update(state="confirmed")
    client.force_login(booking_member.user)
    endpoint = path(booking_member, "studio_preparation")
    params = query(item, print="1")
    response = client.get(endpoint, params)
    assert len(response.context["studios"]) == 1
    assert b"Private other" not in response.content
    assert client.get(endpoint, {**params, "location": other[1].location_id}).status_code == 400
    booking_member.user.is_superuser = True; booking_member.user.save()
    response = client.get(endpoint, params)
    assert len(response.context["studios"]) == 2
    assert response.content.count(b'class="studio-sheet"') == 2


def test_print_deferred_participants_have_write_in_columns(stock):
    s = stock
    item = reserve(s); confirm(s, item)
    item.workshop_request.participants.update(selections=[], selections_deferred=True)
    response = s.client.get(url(s, "studio_preparation"), query(item, print="1", period="day"))
    entry = response.context["studios"][0]["entries"][0]
    assert "Selection status" not in entry["print_columns"]
    assert len(entry["print_rows"]) == item.quantity
    assert all(not value for row in entry["print_rows"] for value in row["values"])


def test_preparation_materials_list_by_displayed_name_whatever_the_query_order():
    from types import SimpleNamespace
    from scheduling.reservation_workspace import preparation_materials

    def row(pk, material_id, name):
        material = SimpleNamespace(name=name, unit="m")
        return SimpleNamespace(pk=pk, level=SimpleNamespace(material_id=material_id, material=material))

    rows = [row(1, 10, "safety eyes"), row(2, 11, "Rust fleece"), row(3, 12, "Cream fleece"), row(4, 13, "Zed")]
    # The frozen reservation name wins over the catalog name, for display and for order.
    item = SimpleNamespace(prep_allocations=rows, snapshot={"materials": [{"material_id": 13, "name": "Alpaca yarn"}]})
    names = [a.material_name for a in preparation_materials(item)]
    assert names == ["Alpaca yarn", "Cream fleece", "Rust fleece", "safety eyes"]
    item.prep_allocations = list(reversed(rows))
    assert [a.material_name for a in preparation_materials(item)] == names
