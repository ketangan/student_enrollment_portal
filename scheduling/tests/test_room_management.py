from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.models import School, SchoolProgram
from scheduling import lessons
from scheduling.appointment_forms import OfferForm
from scheduling.appointment_models import LessonBookingOffer
from scheduling.lesson_forms import SeriesForm
from scheduling.models import Room, Location, SchedulingProfile, Session, Offering
from scheduling.room_management import impact, review_state, remove
from scheduling.room_policy import policy, validate_room
from scheduling.setup import build_form, save_setup
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


@pytest.fixture
def rooms(school_workspace, catalog):
    s = school_workspace
    s.config.raw['scheduling']['rooms'] = dict(enabled=True, opens='08:00', closes='22:00')
    s.policy['schedule_sections'] = True
    return s


def data(s, **changes):
    return dict(name='Recital Hall', location=s.location.pk, capacity=20, equipment='Piano, chairs',
        programs=[s.service.program_id], **changes)


def test_create_edit_existing_writer_and_dedicated_page(rooms):
    s = rooms
    page = s.client.get(url(s, 'room_new'))
    assert page.status_code == 200 and b'room-form-page' in page.content
    assert page.context['booking_navigation']['section']['key'] == 'scheduling'
    assert b'Max students' in page.content and b'Equipment' in page.content
    result = s.client.post(url(s, 'room_new'), data(s))
    assert result.status_code == 302
    room = Room.objects.get(name='Recital Hall')
    assert list(room.programs.values_list('pk', flat=True)) == [s.service.program_id]
    form = build_form(s.profile, 'rooms', pk=room.pk)
    result = s.client.post(url(s, 'room_edit', pk=room.pk), {**data(s), 'name':'Hall', 'edit_revision':form['edit_revision'].value()})
    assert result.status_code == 302
    room.refresh_from_db()
    assert room.name == 'Hall' and room.equipment == 'Piano, chairs'


def test_foreign_program_location_invalid_capacity_and_stale_edit(rooms):
    s = rooms
    other = School.objects.create(slug='rooms-foreign')
    foreign = SchoolProgram.objects.create(school=other, code='voice', name='Voice')
    for changes in [{'programs':[foreign.pk]}, {'capacity':0}, {'programs':[]}, {'name':''}]:
        form = save_setup(s.user, s.slug, 'rooms', {**data(s), **changes})
        assert not form.is_valid()
    token = build_form(s.profile, 'rooms', pk=s.room.pk)['edit_revision'].value()
    s.room.equipment = 'Changed elsewhere'
    s.room.save()
    form = save_setup(s.user, s.slug, 'rooms', {**data(s), 'edit_revision':token}, s.room.pk)
    assert 'edit_revision' in form.errors


def test_program_filter_and_server_validation_for_new_lessons(rooms):
    s = rooms
    violin = SchoolProgram.objects.create(school=s.profile.school, code='violin', name='Violin')
    s.room.programs.add(violin)
    form = SeriesForm(s.data, profile=s.profile)
    assert form.is_valid(), form.errors
    rows = lessons.plan_series(form.cleaned_data)
    assert rows and all(row['state'] != 'scheduled' for row in rows)
    assert 'data-program-room' in str(form['room'])
    with pytest.raises(ValidationError, match='set up'):
        validate_room(s.profile, s.room, s.service)
    s.room.programs.clear()
    validate_room(s.profile, s.room, s.service)
    s.room.programs.add(s.service.program)
    with pytest.raises(ValidationError, match='capacity'):
        validate_room(s.profile, s.room, s.service, 5)


def test_room_hours_restrict_new_slots_not_saved_history(rooms):
    s = rooms
    series = book(vars(s))
    history = list(series.occurrences.values())
    form = SeriesForm({**s.data, 'start_time':'07:00'}, profile=s.profile)
    assert form.is_valid()
    rows = lessons.plan_series(form.cleaned_data)
    assert rows and all(row['state'] != 'scheduled' for row in rows)
    assert list(series.occurrences.values()) == history
    s.config.raw['scheduling']['rooms']['enabled'] = False
    assert all(row['state'] == 'scheduled' for row in lessons.plan_series(form.cleaned_data))


def test_trial_configuration_uses_same_room_rules(rooms):
    s = rooms
    violin = SchoolProgram.objects.create(school=s.profile.school, code='violin', name='Violin')
    s.room.programs.add(violin)
    offer = LessonBookingOffer(profile=s.profile, service=s.service, teacher=s.teacher, location=s.location,
        room=s.room, title='Trial')
    with pytest.raises(ValidationError, match='set up'):
        offer.full_clean()
    s.room.programs.set([s.service.program])
    offer.full_clean()
    s.room.is_active = False
    s.room.save()
    with pytest.raises(ValidationError, match='active room'):
        offer.full_clean()


def test_group_room_program_hours_and_capacity(rooms):
    from scheduling.tests.test_group_classes import group
    s = rooms
    violin = SchoolProgram.objects.create(school=s.profile.school, code='strings', name='Strings')
    s.room.programs.add(violin)
    item = group(vars(s), room=s.room)
    with pytest.raises(ValidationError, match='set up'):
        item.full_clean()
    s.room.programs.set([s.service.program])
    item.full_clean()
    item.capacity = 5
    with pytest.raises(ValidationError, match='holds at most'):
        item.full_clean()
    item.capacity = 4
    item.starts_at -= timedelta(hours=3)
    item.ends_at -= timedelta(hours=3)
    with pytest.raises(ValidationError, match='opening hours'):
        item.full_clean()


def test_room_removal_rechecks_future_sessions_and_keeps_history(rooms):
    s = rooms
    form = review_state(s.user, s.slug, s.room.pk)[-1]
    confirmation = {'confirm':'on', 'revision':form['revision'].value()}
    series = book(vars(s))
    state, removed = remove(s.user, s.slug, s.room.pk, confirmation)
    assert not removed and state[3]['count'] == 3
    page = s.client.get(url(s, 'room_delete', pk=s.room.pk))
    assert s.student.name.encode() in page.content
    series.occurrences.update(state='canceled')
    before = list(series.occurrences.values())
    _, removed = remove(s.user, s.slug, s.room.pk, confirmation)
    assert removed
    s.room.refresh_from_db()
    assert not s.room.is_active and list(series.occurrences.values()) == before
    assert not SeriesForm(profile=s.profile).fields['room'].queryset.exists()
    assert s.client.get(url(s, 'school_rooms')).context['room_cards'] == []


def test_published_offer_and_draft_class_block_removal(rooms):
    s = rooms
    offering = Offering.objects.create(location=s.location, name='Ensemble')
    Session.objects.create(offering=offering, room=s.room, starts_at=timezone.now()+timedelta(days=1),
        ends_at=timezone.now()+timedelta(days=1, hours=1), capacity=4)
    LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher, location=s.location,
        room=s.room, title='Piano trial', published=True, public_trials=True)
    assert impact(s.profile, s.room)['count'] == 2


def test_incompatible_program_change_is_blocked_but_equipment_edit_allowed(rooms):
    s = rooms
    series = book(vars(s))
    violin = SchoolProgram.objects.create(school=s.profile.school, code='violin', name='Violin')
    initial = build_form(s.profile, 'rooms', pk=s.room.pk)
    form = save_setup(s.user, s.slug, 'rooms', {**data(s), 'programs':[violin.pk],
        'edit_revision':initial['edit_revision'].value()}, s.room.pk)
    assert not form.is_valid() and 'Upcoming sessions' in str(form.errors)
    form = save_setup(s.user, s.slug, 'rooms', {**data(s), 'edit_revision':initial['edit_revision'].value()}, s.room.pk)
    assert form.is_valid(), form.errors
    assert series.occurrences.filter(state='scheduled').count() == 3


def test_overview_real_data_search_filters_calendar_and_query_scaling(rooms):
    s = rooms
    s.room.programs.add(s.service.program)
    book(vars(s))
    route = url(s, 'school_rooms') + '?week=2030-01-07'
    with CaptureQueriesContext(connection) as small:
        page = s.client.get(route)
    small_query_count = len(small)
    assert small_query_count > 0
    assert page.status_code == 200
    assert page.context['selected']['booked_hours'] == 1
    assert 'View day' not in page.content.decode()
    assert page.context['selected']['open_hours'] == 98
    assert 'room=' in page.context['selected']['schedule_url']
    unassigned = Room.objects.create(location=s.location, name='Unrestricted', capacity=2)
    filtered = s.client.get(url(s, 'school_rooms') + f'?program={s.service.program_id}')
    assert {row['room'].pk for row in filtered.context['room_cards']} == {s.room.pk, unassigned.pk}
    for n in range(12):
        Room.objects.create(location=s.location, name=f'Room {n}', capacity=2)
    with CaptureQueriesContext(connection) as larger:
        assert s.client.get(route).status_code == 200
    assert len(larger) <= small_query_count+2
    assert not s.client.get(url(s, 'school_rooms')+'?q=doesnotexist').context['room_cards']
    assert s.client.get(url(s, 'school_rooms')+'?room=999999').status_code == 404
    assert s.client.get(url(s, 'school_rooms')+'?week=bad').status_code == 404
    page = s.client.get(url(s, 'school_schedule')+f'?room={s.room.pk}&date=2030-01-07')
    assert page.status_code == 200 and 'room' in page.context['schedule_filter'].fields


def test_permissions_and_disabled_configuration(rooms):
    s = rooms
    s.member.role = 'viewer'
    s.member.save()
    assert s.client.get(url(s, 'school_rooms')).status_code == 200
    for route, kwargs in [('room_new', {}), ('room_edit', {'pk':s.room.pk}), ('room_delete', {'pk':s.room.pk})]:
        assert s.client.get(url(s, route, **kwargs)).status_code == 404
    s.config.raw['scheduling']['rooms']['enabled'] = False
    assert s.client.get(url(s, 'school_rooms')).status_code == 404
    assert 'programs' not in build_form(s.profile, 'rooms').fields
    assert 'data-program-room' not in str(SeriesForm(profile=s.profile)['room'])


def test_foreign_room_cannot_be_read_changed_or_removed(rooms):
    s = rooms
    profile = SchedulingProfile.objects.create(school=School.objects.create(slug='foreign-rooms'), enabled=True)
    location = Location.objects.create(profile=profile, name='Other')
    room = Room.objects.create(location=location, name='Private', capacity=2)
    assert s.client.get(url(s, 'school_rooms') + f'?room={room.pk}').status_code == 404
    assert s.client.get(url(s, 'room_edit', pk=room.pk)).status_code == 404
    assert s.client.post(url(s, 'room_delete', pk=room.pk), {'confirm':'on'}).status_code == 404
    form = build_form(s.profile, 'rooms', data={**data(s), 'location':location.pk})
    # Single-location controls ignore forged location IDs instead of moving rooms.
    assert form.is_valid() and form.cleaned_data['location'] == s.location


def test_removal_rolls_back_on_audit_failure(rooms, monkeypatch):
    s = rooms
    initial = review_state(s.user, s.slug, s.room.pk)[-1]
    def fail(*args, **kwargs):
        raise RuntimeError('audit unavailable')
    monkeypatch.setattr('scheduling.room_management._audit', fail)
    with pytest.raises(RuntimeError):
        remove(s.user, s.slug, s.room.pk, {'confirm':'on', 'revision':initial['revision'].value()})
    s.room.refresh_from_db()
    assert s.room.is_active


@pytest.mark.parametrize('changes', [{'enabled':'yes'}, {'opens':'bad'}, {'closes':'07:00'}, {'surprise':True}])
def test_invalid_configuration(rooms, changes):
    rooms.config.raw['scheduling']['rooms'].update(changes)
    with pytest.raises(ValidationError):
        policy(rooms.profile)


@pytest.mark.parametrize('catalog_enabled', [False, True])
def test_room_activation_does_not_break_shared_pages(rooms, catalog_enabled):
    s = rooms
    s.policy['programs_in_forms'] = True
    school = s.profile.school
    school.unified_program_catalog = catalog_enabled
    school.program_field_key = 'program'
    school.save(update_fields=['unified_program_catalog', 'program_field_key'])
    before = list(s.teacher.services.values_list('pk', flat=True))
    for route in ('school_schedule', 'lesson_setup'):
        page = s.client.get(url(s, route))
        assert page.status_code == 200
        assert page.context['room_management'] is catalog_enabled
    page = s.client.get(url(s, 'school_programs'), follow=True)
    assert page.status_code == 200 and page.context['active_tab'] == 'forms'
    assert s.client.get(url(s, 'school_rooms')).status_code == (200 if catalog_enabled else 404)
    assert list(s.teacher.services.values_list('pk', flat=True)) == before
    school.refresh_from_db()
    assert school.unified_program_catalog is catalog_enabled


def test_pending_room_activation_still_validates_configuration(rooms):
    rooms.profile.school.unified_program_catalog = False
    rooms.config.raw['scheduling']['rooms']['opens'] = 'invalid'
    with pytest.raises(ValidationError, match='opening and closing'):
        policy(rooms.profile)
