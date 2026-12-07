from datetime import date, time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import School
from scheduling.appointment_models import LessonBookingOffer
from scheduling.lesson_models import LessonAvailability, LessonClosure, LessonTeacher
from scheduling.models import SchedulingProfile
from scheduling.teacher_dashboard import merged_minutes
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


def test_dashboard_filters_details_and_existing_edit_route(school_workspace, catalog):
    s = school_workspace
    page = s.client.get(url(s, 'lesson_setup'))
    assert page.status_code == 200
    assert page.context['teacher_selected']['teacher'].pk == s.teacher.pk
    assert b'Teaches' in page.content and b'Next open trial slot' in page.content
    assert b'data-inline-edit' not in page.content
    assert catalog.name.encode() in page.content
    filtered = s.client.get(url(s, 'lesson_setup'), {'program': catalog.pk, 'q': 'alex'})
    assert len(filtered.context['teacher_cards']) == 1
    empty = s.client.get(url(s, 'lesson_setup'), {'q': 'no matching teacher'})
    assert empty.context['teacher_selected'] is None
    assert all(item['count'] == 0 for item in empty.context['program_filters'])
    assert b'No teachers match' in empty.content
    assert s.client.get(url(s, 'lesson_setup'), {'program': 99999}).status_code == 404


def test_weekly_hours_closures_and_real_sessions(school_workspace, catalog):
    s = school_workspace
    s.teacher.availability.all().update(start_time=time(9), end_time=time(12))
    book(vars(s))
    LessonClosure.objects.create(location=s.location, teacher=s.teacher,
        first_date=date(2030, 1, 8), last_date=date(2030, 1, 8), reason='Away')
    page = s.client.get(url(s, 'lesson_setup'), {'week': '2030-01-07'})
    assert page.context['teacher_selected']['working_hours'] == 18
    assert len(page.context['teacher_events']) == 1
    assert page.context['teacher_events'][0]['person'] == s.student.name
    assert page.context['teacher_events'][0]['style'] == 'lesson'
    assert b'Away' in page.content
    assert merged_minutes([(0, 60), (30, 90), (90, 120)]) == 120


def test_next_trial_uses_public_planner_and_closures(school_workspace, catalog, monkeypatch):
    s = school_workspace
    monkeypatch.setattr('scheduling.teacher_dashboard.self_booking_enabled', lambda school: True)
    s.teacher.availability.all().update(start_time=time(9), end_time=time(12))
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, room=s.room, title='Trial', published=True, public_trials=True,
        notice_hours=24, duration_minutes=30)
    page = s.client.get(url(s, 'lesson_setup'))
    assert page.context['next_trial']['offer'] == offer
    assert page.context['next_trial']['local_start'].date() == date(2030, 1, 2)
    LessonClosure.objects.create(location=s.location, teacher=s.teacher,
        first_date=date(2030, 1, 2), last_date=date(2030, 1, 7), reason='Away')
    assert s.client.get(url(s, 'lesson_setup')).context['next_trial'] is None
    offer.published = False
    offer.save()
    assert s.client.get(url(s, 'lesson_setup')).context['next_trial'] is None


def test_dashboard_query_count_does_not_grow_with_teachers(school_workspace, catalog):
    s = school_workspace
    def count():
        with CaptureQueriesContext(connection) as queries:
            assert s.client.get(url(s, 'lesson_setup')).status_code == 200
        return len(queries)
    before = count()
    for n in range(8):
        teacher = LessonTeacher.objects.create(profile=s.profile, name=f'Z Teacher {n}')
        teacher.services.add(s.service)
        LessonAvailability.objects.create(teacher=teacher, location=s.location, weekday=0,
            start_time=time(9), end_time=time(12))
    assert count() == before


def test_dashboard_permissions_isolation_and_invalid_filters(school_workspace, catalog):
    s = school_workspace
    other = LessonTeacher.objects.create(name='Hidden', profile=SchedulingProfile.objects.create(
        school=School.objects.create(slug='other-dashboard')))
    assert s.client.get(url(s, 'lesson_setup'), {'teacher': other.pk}).status_code == 404
    page = s.client.get(url(s, 'lesson_setup'), {'week': 'invalid'})
    assert not page.context['teacher_cards']
    s.member.role = 'viewer'
    s.member.save()
    page = s.client.get(url(s, 'lesson_setup'))
    assert b'Add teacher' not in page.content and b'Add time off' not in page.content
    assert s.client.get(url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk)).status_code == 404


def test_disabled_catalog_keeps_existing_overview(school_workspace):
    s = school_workspace
    page = s.client.get(url(s, 'lesson_setup'), {'view': 'list'})
    assert b'teachers-layout' not in page.content
    assert b'data-inline-edit' in page.content


def test_trial_and_group_use_existing_agenda_details(school_workspace, catalog):
    from scheduling.appointment_models import LessonBooking
    from scheduling.models import Offering, Session
    s = school_workspace
    series = book(vars(s))
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, title='Trial')
    LessonBooking.objects.create(offer=offer, series=series, contact_name='Parent', contact_email='parent@example.invalid')
    occurrence = series.occurrences.first()
    offering = Offering.objects.create(location=s.location, name='Piano group')
    Session.objects.create(offering=offering, teacher=s.teacher, lesson_service=s.service, starts_at=occurrence.starts_at,
        ends_at=occurrence.ends_at, capacity=4, is_published=True)
    page = s.client.get(url(s, 'lesson_setup'), {'week': '2030-01-07'})
    assert {event['style'] for event in page.context['teacher_events']} == {'trial', 'group'}
    assert page.context['teacher_scheduled_hours'] == 1
    assert all(event['url'] for event in page.context['teacher_events'])


def test_next_trial_honors_teacher_format_and_room_conflicts(school_workspace, catalog, monkeypatch):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from scheduling.models import Offering, Session
    s = school_workspace
    monkeypatch.setattr('scheduling.teacher_dashboard.self_booking_enabled', lambda school: True)
    s.teacher.availability.all().update(start_time=time(9), end_time=time(12))
    LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, room=s.room, title='Trial', published=True, public_trials=True,
        notice_hours=24, duration_minutes=30)
    offering = Offering.objects.create(location=s.location, name='Room in use')
    start = datetime(2030, 1, 2, 9, tzinfo=ZoneInfo(s.location.timezone_name))
    Session.objects.create(offering=offering, room=s.room, starts_at=start,
        ends_at=start + timedelta(hours=3), capacity=4, is_published=True)
    page = s.client.get(url(s, 'lesson_setup'))
    assert page.context['next_trial']['local_start'].date() == date(2030, 1, 3)
    s.teacher.allows_trial = False
    s.teacher.save()
    assert s.client.get(url(s, 'lesson_setup')).context['next_trial'] is None


def test_cached_slot_snapshot_matches_existing_day_planner(school_workspace, catalog):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from scheduling.appointments import day_slots, slot_data
    from scheduling.lessons import SlotCalendar
    s = school_workspace
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, room=s.room, title='Trial', notice_hours=24)
    book(vars(s))
    start = datetime(2030, 1, 2, tzinfo=ZoneInfo(s.location.timezone_name))
    snapshot = SlotCalendar(slot_data(offer), start, start + timedelta(days=7))
    for offset in (0, 5, 6):
        day = (start + timedelta(days=offset)).date()
        assert day_slots(offer, day, calendar=snapshot) == day_slots(offer, day)
