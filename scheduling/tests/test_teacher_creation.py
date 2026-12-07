from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import QueryDict

from core.models import School, SchoolProgram
from core.payments.models import PaymentOrder
from scheduling import appointments
from scheduling.appointment_forms import OfferForm
from scheduling.appointment_models import LessonBookingOffer
from scheduling.group_lessons import configure_teacher_fields
from scheduling.lesson_change_forms import RescheduleForm
from scheduling.lesson_forms import SeriesForm
from scheduling.lesson_models import LessonAvailability, LessonTeacher
from scheduling.models import Location, SchedulingProfile
from scheduling.teacher_creation import create_teacher
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog
from scheduling.tests.test_appointments import offer, offer_data
from scheduling.tests.test_group_classes import group

pytestmark = pytest.mark.django_db


def teacher_data(school, catalog, **overrides):
    values = dict(name='Morgan Ellis', email='morgan@example.invalid', programs=[str(catalog.pk)],
        formats=['private', 'trial'], weekdays=['0', '2'], location=str(school.location.pk),
        effective_date='2030-01-07', effective_until='2030-05-31',
        start_0='15:00', end_0='20:00', start_2='14:00', end_2='18:00')
    values.update(overrides)
    data = QueryDict('', mutable=True)
    for key, value in values.items():
        data.setlist(key, value if isinstance(value, list) else [value])
    return data


def test_new_teacher_page_saves_all_fields_without_side_effects(school_workspace, catalog, mailoutbox):
    s = school_workspace
    route = url(s, 'lesson_setup_new', kind='teachers')
    page = s.client.get(route)
    assert page.status_code == 200 and b'data-teacher-create' in page.content
    assert b'data-inline-editor' not in page.content
    assert page.context['form']['formats'].value() == []
    assert page.context['hours']['weekdays'].value() is None
    assert b'Copy Monday' in page.content and b'Ends on' in page.content
    assert page.content.count(b'data-time-handle=') == 14
    assert b'type="time"' in page.content and b'min="480" max="1320"' in page.content
    assert b'<span>8 am</span>' in page.content and b'<span>10 pm</span>' in page.content
    assert b'America/Los_Angeles</p>' not in page.content
    users = get_user_model().objects.count()
    response = s.client.post(route, dict(teacher_data(s, catalog).lists()))
    assert response.status_code == 302
    teacher = LessonTeacher.objects.get(profile=s.profile, name='Morgan Ellis')
    assert teacher.email == 'morgan@example.invalid' and teacher.login_user_id is None
    assert teacher.allows_private and teacher.allows_trial and not teacher.allows_group
    assert list(teacher.services.values_list('program_id', flat=True)) == [catalog.pk]
    windows = list(teacher.availability.order_by('weekday'))
    assert [w.weekday for w in windows] == [0, 2]
    assert str(windows[0].effective_from) == '2030-01-07'
    assert str(windows[0].effective_until) == '2030-05-31'
    assert str(windows[0].start_time) == '15:00:00'
    assert not LessonBookingOffer.objects.exists() and not PaymentOrder.objects.exists()
    assert get_user_model().objects.count() == users and not mailoutbox
    assert s.client.post(route, dict(teacher_data(s, catalog).lists())).status_code == 400
    assert LessonTeacher.objects.filter(name='Morgan Ellis').count() == 1
    assert teacher.availability.count() == 2


def test_exact_hours_outside_visual_example_are_preserved(school_workspace, catalog):
    s = school_workspace
    response = s.client.post(url(s, 'lesson_setup_new', kind='teachers'),
        dict(teacher_data(s, catalog, start_0='00:15', end_0='23:45').lists()))
    assert response.status_code == 302
    window = LessonTeacher.objects.get(name='Morgan Ellis').availability.get(weekday=0)
    assert str(window.start_time) == '00:15:00'
    assert str(window.end_time) == '23:45:00'


@pytest.mark.parametrize('changes', [dict(email='bad'), dict(formats=[]), dict(formats=['unknown']),
    dict(programs=[]), dict(end_2='13:00'), dict(effective_until='2030-01-01'),
    dict(effective_date='2029-01-01'), dict(start_0=''), dict(weekdays=[])])
def test_invalid_creation_preserves_fields_without_partial_teacher(school_workspace, catalog, changes):
    s = school_workspace
    before = (LessonTeacher.objects.count(), LessonAvailability.objects.count())
    response = s.client.post(url(s, 'lesson_setup_new', kind='teachers'), dict(teacher_data(s, catalog, **changes).lists()))
    assert response.status_code == 400
    assert response.context['form']['name'].value() == 'Morgan Ellis'
    assert (LessonTeacher.objects.count(), LessonAvailability.objects.count()) == before


def test_foreign_program_and_location_rejected(school_workspace, catalog):
    s = school_workspace
    other = School.objects.create(slug='foreign-teacher-school')
    foreign = SchoolProgram.objects.create(school=other, code='piano', name='Piano')
    profile = SchedulingProfile.objects.create(school=other)
    place = Location.objects.create(profile=profile, name='Other studio')
    Location.objects.create(profile=s.profile, name='Second studio')
    form, hours = create_teacher(s.user, s.slug, teacher_data(s, catalog,
        programs=[str(foreign.pk)], location=str(place.pk)))
    assert 'programs' in form.errors and 'location' in hours.errors
    assert not LessonTeacher.objects.filter(name='Morgan Ellis').exists()


def test_audit_failure_rolls_back_teacher_assignments_and_hours(school_workspace, catalog):
    s = school_workspace
    before = (LessonTeacher.objects.count(), LessonAvailability.objects.count())
    with patch('scheduling.teacher_creation.audit', side_effect=RuntimeError('audit unavailable')):
        with pytest.raises(RuntimeError):
            create_teacher(s.user, s.slug, teacher_data(s, catalog))
    assert (LessonTeacher.objects.count(), LessonAvailability.objects.count()) == before


def test_permissions_and_legacy_page_are_preserved(school_workspace):
    s = school_workspace
    route = url(s, 'lesson_setup_new', kind='teachers')
    page = s.client.get(route)
    assert page.status_code == 200 and b'data-teacher-create' not in page.content
    assert 'formats' not in page.context['form'].fields
    s.profile.school.unified_program_catalog = True
    s.profile.school.save(update_fields=['unified_program_catalog'])
    s.member.role = 'viewer'
    s.member.save(update_fields=['role'])
    assert s.client.get(route).status_code == 404
    assert s.client.post(route, {}).status_code == 404


def test_format_filtering_and_backend_validation(music, catalog, offer):
    from django import forms
    m = music
    teacher = m['teacher']
    teacher.allows_private = teacher.allows_trial = teacher.allows_group = False
    teacher.save()
    regular = SeriesForm(m['data'], profile=m['profile'])
    assert not regular.is_valid() and 'teacher' in regular.errors
    trial = OfferForm(offer_data(offer, duration_minutes=30), profile=m['profile'])
    assert not trial.is_valid()
    assert not trial.fields['teacher'].queryset.exists()
    assert not appointments.offers(m['profile']).exists()
    form = forms.Form()
    configure_teacher_fields(form, m['profile'])
    assert not form.fields['teacher'].queryset.exists()
    with pytest.raises(ValidationError, match='group format'):
        group(m).full_clean()
    # Defaults and unaffected schools retain the old eligibility rules.
    m['profile'].school.unified_program_catalog = False
    m['profile'].school.save(update_fields=['unified_program_catalog'])
    assert SeriesForm(m['data'], profile=m['profile']).is_valid()
    assert appointments.offers(m['profile']).exists()


def test_format_change_keeps_existing_lessons_and_reschedule_teacher(music, catalog):
    m = music
    series = book(m)
    occurrence = series.occurrences.first()
    before = list(series.occurrences.values())
    m['teacher'].allows_private = False
    m['teacher'].save()
    alternative = LessonTeacher.objects.create(profile=m['profile'], name='Trial only', allows_private=False)
    alternative.services.add(m['service'])
    form = RescheduleForm(occurrence=occurrence)
    assert m['teacher'] in form.fields['teacher'].queryset
    assert alternative not in form.fields['teacher'].queryset
    assert list(series.occurrences.values()) == before
