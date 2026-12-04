from datetime import date, datetime, time, timedelta, timezone as utc
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.http import QueryDict
from django.urls import reverse

from scheduling import lessons
from scheduling.capabilities import validate_capabilities
from scheduling.forms import WorkshopSessionForm
from scheduling.group_lessons import validate_class_closure
from scheduling.lesson_forms import SeriesForm
from scheduling.lesson_models import LessonClosure, LessonTeacher
from scheduling.models import Location, Offering, Session
from scheduling.reservations import ensure_session_capacity
from scheduling.tests.test_lessons import music, book, preview
from scheduling.tests.test_reservations import reserve, workshop_request
from scheduling.setup import set_publication
from scheduling.workshop_schedule import creation_plan

pytestmark = pytest.mark.django_db


def group(m, *, hour=10, room=None, published=True):
    offering = Offering.objects.create(location=m['location'], name='Piano ensemble', is_published=True)
    start = datetime(2030, 1, 7, hour, tzinfo=ZoneInfo(m['location'].timezone_name)).astimezone(utc.utc)
    return Session(offering=offering, teacher=m['teacher'], lesson_service=m['service'], room=room,
        starts_at=start, ends_at=start + timedelta(minutes=30), capacity=4, is_published=published)


def test_class_has_one_session_and_reuses_seat_limit(music, monkeypatch):
    item = group(music)
    item.full_clean()
    item.save()
    assert Session.objects.filter(teacher=music['teacher']).count() == 1
    assert item.capacity == 4
    assert item.teacher_snapshot == {'buffer_minutes': 5, 'travel_minutes': 30}
    monkeypatch.setattr('scheduling.reservations.session_places_taken', lambda *args: 3)
    booking = SimpleNamespace(pk=None, quantity=1, snapshot={})
    ensure_session_capacity(booking, item, item.starts_at, item.ends_at, None)
    booking.quantity = 2
    with pytest.raises(ValidationError, match='not enough places'):
        ensure_session_capacity(booking, item, item.starts_at, item.ends_at, None)


def test_class_blocks_private_and_trial_slot_planning_even_in_another_room(music):
    item = group(music)
    item.full_clean()
    item.save()
    rows, _ = preview(music)
    assert rows[0]['state'] == 'conflict'
    assert 'group class' in rows[0]['reason']
    form = SeriesForm(music['data'], profile=music['profile'])
    assert form.is_valid()
    data = {**form.cleaned_data, 'student': None}
    assert lessons.SlotCalendar(data, item.starts_at, item.ends_at).conflict(data, item.starts_at, item.ends_at)
    item.canceled_at = datetime(2030, 1, 1, tzinfo=utc.utc)
    item.is_published = False
    item.save()
    assert preview(music)[0][0]['state'] == 'scheduled'


def test_private_lessons_block_class_and_teacher_gap(music):
    book(music)
    item = group(music)
    with pytest.raises(ValidationError, match='Teacher already scheduled'):
        item.full_clean()
    item.starts_at += timedelta(minutes=32)
    item.ends_at += timedelta(minutes=32)
    with pytest.raises(ValidationError, match='required gap'):
        item.full_clean()
    item.starts_at += timedelta(minutes=3)
    item.ends_at += timedelta(minutes=3)
    item.full_clean()


def test_class_blocks_other_classes_and_allows_capacity_only_edit(music):
    first = group(music)
    first.full_clean()
    first.save()
    other = group(music)
    with pytest.raises(ValidationError, match='group class'):
        other.full_clean()
    first.capacity = 3
    first.full_clean()
    first.save()


def test_group_setup_requires_capability_teacher_pair_and_qualification(music):
    item = group(music)
    item.teacher = LessonTeacher.objects.create(profile=music['profile'], name='Other instrument')
    with pytest.raises(ValidationError, match='offers this lesson'):
        item.full_clean()
    item.teacher = music['teacher']
    item.lesson_service = None
    with pytest.raises(ValidationError):
        item.full_clean()
    music['profile'].capabilities.remove('group_lessons')
    music['profile'].save()
    item.lesson_service = music['service']
    with pytest.raises(ValidationError, match='not enabled'):
        item.full_clean()
    form = WorkshopSessionForm(offering=item.offering)
    assert 'teacher' not in form.fields and 'lesson_service' not in form.fields
    with pytest.raises(ValidationError, match='requires'):
        validate_capabilities(['lessons', 'group_lessons'])


def test_group_checks_school_scope_room_capacity_availability_and_closures(music):
    item = group(music, room=music['room'])
    item.capacity = 5
    with pytest.raises(ValidationError, match='at most 4'):
        item.full_clean()
    item.capacity = 4
    music['teacher'].availability.all().delete()
    with pytest.raises(ValidationError, match='outside'):
        item.full_clean()


def test_teacher_time_off_cannot_displace_class(music):
    item = group(music)
    item.full_clean()
    item.save()
    closure = LessonClosure(location=music['location'], teacher=music['teacher'],
        first_date=item.starts_at.date(), last_date=item.starts_at.date(), reason='Away')
    with pytest.raises(ValidationError, match='Group classes'):
        validate_class_closure(closure, item.starts_at, item.ends_at)


def test_recurrence_reuses_session_writer_with_capacity_and_teacher(music):
    item = group(music)
    local = item.starts_at.astimezone(ZoneInfo(music['location'].timezone_name))
    rows = creation_plan(item.offering, dict(first_date=local.date(), last_date=local.date() + timedelta(days=7),
        weekday=local.weekday(), interval=1, start_time=local.time(), duration_minutes=30,
        capacity=4, room=None, teacher=music['teacher'], lesson_service=music['service']))
    assert len(rows) == 2
    assert all(row.capacity == 4 and row.teacher == music['teacher'] for row in rows)
    assert rows[0].series_id == rows[1].series_id


def test_real_reservations_cannot_overbook_or_shrink_below_booked_seats(music):
    m = music
    m['profile'].native_reservations_enabled = True
    m['profile'].save()
    item = group(m)
    item.full_clean()
    item.save()
    inventory = (m['profile'], item.offering, None, item)
    first = reserve(m['member'], workshop_request(inventory, count=3))
    assert first.quantity == 3
    with pytest.raises(ValidationError, match='not enough places'):
        reserve(m['member'], workshop_request(inventory, count=2))
    item.capacity = 2
    with pytest.raises(ValidationError, match='active reserved places'):
        item.full_clean()


def test_group_staff_booking_reuses_roster_without_inventory_and_retries_once(music, client):
    from scheduling import staff_workshops
    from scheduling.models import Reservation
    m = music
    m['profile'].native_reservations_enabled = m['profile'].calendar_enabled = True
    m['profile'].save()
    m['profile'].school.is_demo = True
    m['profile'].school.save()
    item = group(m)
    item.offering.price_per_participant = 30
    item.offering.save()
    item.full_clean()
    item.save()
    assert staff_workshops.booking_available(m['profile'], item.offering)
    body = QueryDict(mutable=True)
    body.update(request_token=staff_workshops.token_for(m['user'], m['profile'], item.offering, session=item.pk),
        session=str(item.pk), quantity='2', purchaser_name='Alex Chen', purchaser_email='alex@example.invalid')
    booking, form = staff_workshops.create(m['user'], m['slug'], item.offering_id, body)
    assert not form.errors
    assert booking.quantity == 2 and booking.order.total_cents == 6000
    assert not booking.workshop_request.participants.filter(selections_deferred=True).exists()
    repeated, _ = staff_workshops.create(m['user'], m['slug'], item.offering_id, body)
    assert repeated.pk == booking.pk and Reservation.objects.count() == 1
    client.force_login(m['user'])
    response = client.get(reverse('scheduling:calendar_detail', kwargs={
        'school_slug': m['slug'], 'kind': 'session', 'pk': item.pk}))
    assert response.status_code == 200
    data = response.json()
    assert data['category'] == 'Group class' and data['teacher'] == m['teacher'].name
    assert data['summary']['booked'] == 2 and data['summary']['open'] == 2
    assert data['booking_url'] and data['reservations'][0]['name'] == 'Alex Chen'
    item.teacher = item.lesson_service = None
    with pytest.raises(ValidationError, match='cannot be removed'):
        item.full_clean()
    m['profile'].capabilities.remove('group_lessons')
    m['profile'].save()
    assert not staff_workshops.booking_available(m['profile'], item.offering)


@pytest.mark.django_db(transaction=True)
def test_private_and_group_class_compete_for_same_teacher_without_same_room(music):
    m = music
    _, token = preview(m)
    item = group(m, published=False)
    item.full_clean()
    item.save()

    def attempt(kind):
        close_old_connections()
        try:
            if kind == 'private':
                lessons.create_series(m['user'], m['slug'], m['data'], token)
            else:
                set_publication(m['user'], m['slug'], 'sessions', item.pk, True)
            return True
        except ValidationError:
            return False
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(attempt, ['private', 'class'])).count(True) == 1


def test_empty_draft_does_not_reserve_teacher_but_draft_with_booking_does(music):
    item = group(music, published=False); item.full_clean(); item.save()
    assert preview(music)[0][0]['state'] == 'scheduled'
    music['profile'].native_reservations_enabled = True; music['profile'].save()
    item.is_published = True; item.save()
    reserve(music['member'], workshop_request((music['profile'], item.offering, None, item), count=1))
    item.is_published = False; item.save()
    assert preview(music)[0][0]['state'] == 'conflict'


def test_teacher_gap_snapshot_and_cross_location_travel_are_preserved(music):
    m = music
    item = group(m); item.full_clean(); item.save()
    m['teacher'].buffer_minutes = m['teacher'].travel_minutes = 0; m['teacher'].save()
    other_location = Location.objects.create(profile=m['profile'], name='Second studio')
    from scheduling.group_lessons import class_conflict
    assert class_conflict(m['teacher'], m['location'], item.ends_at+timedelta(minutes=4), item.ends_at+timedelta(minutes=34), [item])
    assert not class_conflict(m['teacher'], m['location'], item.ends_at+timedelta(minutes=5), item.ends_at+timedelta(minutes=35), [item])
    assert class_conflict(m['teacher'], other_location, item.ends_at+timedelta(minutes=29), item.ends_at+timedelta(minutes=59), [item])
    assert not class_conflict(m['teacher'], other_location, item.ends_at+timedelta(minutes=30), item.ends_at+timedelta(minutes=60), [item])


@pytest.mark.parametrize('day,clock', [(date(2030,3,10),time(2,30)), (date(2030,11,3),time(1,30))])
def test_group_recurrence_rejects_nonexistent_and_ambiguous_local_times(music, day, clock):
    music['location'].timezone_name = 'America/Los_Angeles'; music['location'].save()
    item = group(music)
    with pytest.raises(ValidationError):
        creation_plan(item.offering, dict(first_date=day, last_date=day, weekday=day.weekday(), interval=1,
            start_time=clock, duration_minutes=30, capacity=4, room=None,
            teacher=music['teacher'], lesson_service=music['service']))


def test_late_recurrence_conflict_rejects_plan_without_saving_partial_sessions(music):
    item = group(music); item.starts_at += timedelta(days=7); item.ends_at += timedelta(days=7)
    item.full_clean(); item.save()
    before = Session.objects.count()
    first = item.starts_at.astimezone(ZoneInfo(music['location'].timezone_name)) - timedelta(days=7)
    with pytest.raises(ValidationError, match='Jan 14, 2030:.*already starts'):
        creation_plan(item.offering, dict(first_date=first.date(), last_date=first.date()+timedelta(days=14),
            weekday=first.weekday(), interval=1, start_time=first.time(), duration_minutes=30,
            capacity=4, room=None, teacher=music['teacher'], lesson_service=music['service']))
    assert Session.objects.count() == before


@pytest.mark.django_db(transaction=True)
def test_two_group_bookings_compete_for_last_seat(music):
    m = music
    m['profile'].native_reservations_enabled = True; m['profile'].save()
    item = group(m); item.full_clean(); item.save()
    inventory = (m['profile'], item.offering, None, item)
    reserve(m['member'], workshop_request(inventory, count=3))
    requests = [workshop_request(inventory, count=1) for _ in range(2)]
    def attempt(source):
        close_old_connections()
        try:
            reserve(m['member'], source)
            return True
        except ValidationError:
            return False
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(attempt, requests)).count(True) == 1
    from scheduling.reservations import session_places_taken
    assert session_places_taken(item) == 4
