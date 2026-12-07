from datetime import date, time
from html.parser import HTMLParser

import pytest
from django.http import QueryDict

from scheduling.lesson_models import LessonAvailability, LessonTeacher
from scheduling.teacher_creation import creation_forms, create_teacher
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


def edit_data(s, period=None, **changes):
    teacher, hours = creation_forms(s.profile, pk=s.teacher.pk, period=period)
    data = QueryDict('', mutable=True)
    for form in (teacher, hours):
        for field in form:
            value = field.value()
            data.setlist(field.name, [str(v) for v in value] if isinstance(value, (list, tuple)) else
                         ['' if value is None else str(value)])
    for name, value in changes.items():
        data.setlist(name, [str(v) for v in value] if isinstance(value, list) else [str(value)])
    return data


def test_edit_page_prefills_and_uses_full_navigation(school_workspace, catalog):
    s = school_workspace
    response = s.client.get(url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk))
    assert response.status_code == 200
    assert b'data-teacher-create' in response.content and b'Save changes' in response.content
    assert response.context['form']['name'].value() == s.teacher.name
    assert response.context['hours']['start_0'].value() == time(0)
    assert response.context['hours']['effective_until'].value() is None
    assert response.context['form']['formats'].value() == ['private', 'trial', 'group']
    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []

        def handle_starttag(self, tag, attrs):
            if tag == 'a':
                self.links.append(dict(attrs))

    for query in ({'view': 'list'}, {'teacher': s.teacher.pk}):
        parser = Links()
        parser.feed(s.client.get(url(s, 'lesson_setup'), query).content.decode())
        link = next(a for a in parser.links if a.get('href') ==
                    url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk))
        assert 'data-inline-edit' not in link


def test_name_and_formats_edit_does_not_touch_availability(school_workspace, catalog):
    s = school_workspace
    before = list(LessonAvailability.objects.values())
    data = edit_data(s, name='Alex Rivera', email='alex@example.invalid', formats=['trial'])
    response = s.client.post(url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk), dict(data.lists()))
    assert response.status_code == 302
    s.teacher.refresh_from_db()
    assert s.teacher.name == 'Alex Rivera' and s.teacher.email == 'alex@example.invalid'
    assert s.teacher.allows_trial and not s.teacher.allows_private and not s.teacher.allows_group
    assert s.teacher.buffer_minutes == 5 and s.teacher.travel_minutes == 30 and s.teacher.is_active
    assert list(LessonAvailability.objects.values()) == before


def test_hours_edit_reuses_split_history_and_preserves_other_days(school_workspace, catalog):
    s = school_workspace
    original = s.teacher.availability.get(weekday=0)
    others = list(s.teacher.availability.exclude(pk=original.pk).values())
    form, hours = create_teacher(s.user, s.slug, edit_data(s, start_0='07:15', end_0='20:15'), pk=s.teacher.pk)
    assert not form.errors and not hours.errors
    original.refresh_from_db()
    assert original.effective_until == date(2030, 1, 1)
    updated = s.teacher.availability.get(weekday=0, effective_from=date(2030, 1, 2))
    assert updated.start_time == time(7, 15) and updated.end_time == time(20, 15)
    assert updated.effective_until is None
    assert list(s.teacher.availability.exclude(weekday=0).values()) == others


def test_booked_hours_reject_and_roll_back_teacher_and_earlier_window(school_workspace, catalog):
    s = school_workspace
    book(vars(s), {**s.data, 'first_date': '2030-01-08', 'last_date': '2030-01-22'})
    before = list(LessonAvailability.objects.values())
    data = edit_data(s, name='Changed', end_0='20:00', end_1='09:00')
    form, hours = create_teacher(s.user, s.slug, data, pk=s.teacher.pk)
    assert 'Existing lessons' in str(hours.errors)
    s.teacher.refresh_from_db()
    assert s.teacher.name == 'Alex'
    assert list(LessonAvailability.objects.values()) == before


def test_unchecking_day_retires_future_hours_without_erasing_past(school_workspace, catalog):
    s = school_workspace
    form, hours = create_teacher(s.user, s.slug, edit_data(s, weekdays=list(range(1, 7))), pk=s.teacher.pk)
    assert not form.errors and not hours.errors
    monday = s.teacher.availability.get(weekday=0)
    assert monday.effective_until == date(2030, 1, 1)
    assert s.teacher.availability.count() == 7


def test_stale_availability_rejects_whole_edit(school_workspace, catalog):
    s = school_workspace
    data = edit_data(s, name='Changed')
    s.teacher.availability.filter(weekday=0).update(end_time=time(22))
    form, hours = create_teacher(s.user, s.slug, data, pk=s.teacher.pk)
    assert 'availability_revision' in form.errors
    s.teacher.refresh_from_db()
    assert s.teacher.name == 'Alex'


def test_separate_periods_and_split_shifts_remain_separate(school_workspace, catalog):
    s = school_workspace
    s.teacher.availability.all().delete()
    first = LessonAvailability.objects.create(teacher=s.teacher, location=s.location, weekday=0,
        start_time=time(8), end_time=time(10))
    second = LessonAvailability.objects.create(teacher=s.teacher, location=s.location, weekday=0,
        start_time=time(14), end_time=time(18))
    teacher, hours = creation_forms(s.profile, pk=s.teacher.pk, period=str(second.pk))
    assert len(hours.periods) == 2 and hours.initial['start_0'] == time(14)
    assert len({group['label'] for group in hours.periods}) == 2
    form, hours = create_teacher(s.user, s.slug,
        edit_data(s, period=str(second.pk), start_0='15:15'), pk=s.teacher.pk, period=str(second.pk))
    assert not form.errors and not hours.errors
    first.refresh_from_db()
    assert first.start_time == time(8) and first.effective_until is None


def test_edit_permissions_and_cross_school_are_rejected(school_workspace, catalog):
    s = school_workspace
    from scheduling.models import SchedulingProfile
    from core.models import School
    other = LessonTeacher.objects.create(name='Other', profile=SchedulingProfile.objects.create(
        school=School.objects.create(slug='other-edit-school')))
    assert s.client.get(url(s, 'lesson_setup_edit', kind='teachers', pk=other.pk)).status_code == 404
    assert s.client.get(url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk), {'period': 99999}).status_code == 404
    s.member.role = 'viewer'
    s.member.save()
    route = url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk)
    assert s.client.get(route).status_code == 404
    assert s.client.post(route, {}).status_code == 404
