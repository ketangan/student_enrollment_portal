from datetime import date

import pytest
from core.models import SchoolProgram
from scheduling import appointments
from scheduling.appointment_models import LessonBookingOffer
from scheduling.lesson_models import LessonAvailability, LessonOccurrence, LessonTeacher
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_appointments import offer_data

pytestmark = pytest.mark.django_db


def configure_open_sessions(school, enabled):
    workflows = {key: school.policy.pop(key) for key in
                 ('teacher_self_service', 'direct_enrollment', 'enrollment_linking', 'optional_features')}
    workflows['open_trial_booking'] = enabled
    school.config.raw['scheduling']['workflows'] = workflows


@pytest.fixture
def trial_settings(school_workspace):
    school = school_workspace
    school.profile.school.unified_program_catalog = True
    school.profile.school.save(update_fields=['unified_program_catalog'])
    program = SchoolProgram.objects.create(school=school.profile.school, code='piano', name='Piano')
    school.service.program = program
    school.service.save(update_fields=['program'])
    offer = LessonBookingOffer.objects.create(profile=school.profile, title='Piano trial',
        service=school.service, teacher=school.teacher, location=school.location, room=school.room,
        duration_minutes=30, fee_cents=3000, published=True, public_trials=True, family_booking=True)
    return school, offer


def test_trial_editor_moves_into_schedule_without_changing_records(trial_settings):
    school, offer = trial_settings
    before = list(LessonBookingOffer.objects.values())
    schedule = url(school, 'school_schedule')
    page = school.client.get(schedule)
    assert page.status_code == 200
    assert page.context['schedule_trial_settings']
    assert not page.context['trial_settings_open']
    assert b'data-inline-target="#schedule-trials"' in page.content
    assert b'30 min' in page.content and b'$30.00' in page.content
    legacy = school.client.get(url(school, 'lesson_booking_setup'))
    assert legacy.status_code == 302 and legacy.url == schedule + '?trials=1#trial-settings'
    assert school.client.get(legacy.url).context['trial_settings_open']
    teachers = school.client.get(url(school, 'lesson_setup'))
    assert b'Trial booking' not in teachers.content
    assert url(school, 'lesson_booking_setup').encode() not in teachers.content
    assert list(LessonBookingOffer.objects.values()) == before


@pytest.mark.parametrize('open_sessions', [False, True])
def test_inline_save_preserves_availability_publication_and_hidden_options(trial_settings, open_sessions):
    school, offer = trial_settings
    configure_open_sessions(school, open_sessions)
    edit = url(school, 'lesson_booking_offer_edit', pk=offer.pk)
    if open_sessions:
        assert school.client.get(edit).status_code == 404
        assert school.client.post(edit, offer_data(offer)).status_code == 404
        return
    initial = school.client.get(edit).context['form']
    assert 'family_booking' not in initial.fields
    available = list(LessonAvailability.objects.values())
    occurrences = list(LessonOccurrence.objects.values())
    slots = appointments.day_slots(offer, date(2030, 1, 8))
    response = school.client.post(edit, offer_data(offer, duration_minutes=30,
        edit_revision=initial['edit_revision'].value()))
    assert response.status_code == 302
    assert response.url == url(school, 'school_schedule') + ('' if open_sessions else '?trials=1#trial-settings')
    offer.refresh_from_db()
    assert offer.family_booking and offer.public_trials and offer.published
    assert offer.fee_cents == 3000 and offer.lesson_duration == 30
    assert list(LessonAvailability.objects.values()) == available
    assert list(LessonOccurrence.objects.values()) == occurrences
    assert appointments.day_slots(offer, date(2030, 1, 8)) == slots


def test_open_session_calendar_omits_settings_but_preserves_offer_records(trial_settings):
    school, offer = trial_settings
    configure_open_sessions(school, True)
    before = list(LessonBookingOffer.objects.values())
    schedule = url(school, 'school_schedule')
    for suffix in ('', '?trials=1#trial-settings', '?view=list'):
        response = school.client.get(schedule + suffix)
        assert response.status_code == 200
        assert 'schedule_trial_settings' not in response.context
        assert 'schedule_trial_offers' not in response.context
        assert b'id="trial-settings"' not in response.content
    assert school.client.get(url(school, 'lesson_booking_setup')).url == schedule
    edit = school.client.get(url(school, 'lesson_booking_offer_edit', pk=offer.pk))
    assert edit.status_code == 404
    assert list(LessonBookingOffer.objects.values()) == before


def test_new_trial_defaults_private_and_bad_teacher_rejected(trial_settings):
    school, offer = trial_settings
    new = url(school, 'lesson_booking_offer_new')
    form = school.client.get(new).context['form']
    assert not form['published'].value() and not form['public_trials'].value()
    assert form['price'].value() == 0
    assert b'data-service-teacher' in school.client.get(new).content
    teacher = LessonTeacher.objects.create(profile=school.profile, name='Other teacher')
    bad = school.client.post(new, offer_data(offer, teacher=teacher.pk, duration_minutes=30))
    assert bad.status_code == 400 and 'teacher' in bad.context['form'].errors
    assert LessonBookingOffer.objects.count() == 1
    data = offer_data(offer, title='Unpublished trial', duration_minutes=30, price='0')
    del data['published'], data['public_trials']
    response = school.client.post(new, data)
    assert response.status_code == 302
    saved = LessonBookingOffer.objects.get(title='Unpublished trial')
    assert not saved.published and not saved.public_trials and not saved.family_booking
    assert saved.fee_cents == 0


def test_settings_require_owner_and_scheduling_enabled(trial_settings):
    school, offer = trial_settings
    school.member.role = 'viewer'
    school.member.save(update_fields=['role'])
    page = school.client.get(url(school, 'school_schedule'))
    assert page.status_code == 200 and 'schedule_trial_settings' not in page.context
    for name, kwargs in [('lesson_booking_setup', {}), ('lesson_booking_offer_new', {}),
                         ('lesson_booking_offer_edit', {'pk': offer.pk})]:
        assert school.client.get(url(school, name, **kwargs)).status_code == 404
    school.profile.enabled = False
    school.profile.save(update_fields=['enabled'])
    assert school.client.get(url(school, 'school_schedule')).status_code == 404


def test_other_schools_keep_existing_booking_setup(school_workspace):
    school = school_workspace
    page = school.client.get(url(school, 'school_schedule'))
    assert page.status_code == 200 and 'schedule_trial_settings' not in page.context
    setup = school.client.get(url(school, 'lesson_booking_setup'))
    assert setup.status_code == 200 and b'Booking offers' in setup.content
