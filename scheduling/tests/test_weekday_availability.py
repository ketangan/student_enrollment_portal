from datetime import date

import pytest
from django.http import Http404

from scheduling.lessons import setup_form, save_lesson_setup
from scheduling.lesson_models import LessonAvailability
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url

pytestmark = pytest.mark.django_db


def data(s, **changes):
    return {'teacher': s.teacher.pk, 'location': s.location.pk,
            'effective_date': '2030-01-02', 'effective_until': '2030-02-28',
            'weekdays': ['0', '2'], 'start_0': '09:00', 'end_0': '12:00',
            'start_2': '14:00', 'end_2': '17:00', **changes}


def test_multi_weekday_hours_use_shared_layout_and_save_atomically(school_workspace):
    s = school_workspace
    LessonAvailability.objects.filter(teacher=s.teacher).delete()
    response = s.client.get(url(s, 'lesson_setup_new', kind='availability'), {'teacher': s.teacher.pk})
    assert response.status_code == 200
    assert 'scheduling/weekday_choices.html' in [t.name for t in response.templates]
    assert b'data-availability-hours' in response.content
    form = save_lesson_setup(s.user, s.slug, 'availability', data(s))
    assert form.is_valid(), form.errors
    rows = list(LessonAvailability.objects.filter(teacher=s.teacher))
    assert [r.weekday for r in rows] == [0, 2]
    assert [r.start_time.hour for r in rows] == [9, 14]
    assert all(r.effective_from == date(2030, 1, 2) and r.effective_until == date(2030, 2, 28) for r in rows)


@pytest.mark.parametrize('changes', [dict(weekdays=[]), dict(weekdays=['7']),
    dict(end_0='08:00'), dict(start_2=''), dict(effective_until='2030-01-01'),
    dict(effective_until=''), dict(teacher=99999), dict(location=99999), dict(effective_date='2030-01-01')])
def test_invalid_batch_changes_nothing(school_workspace, changes):
    s = school_workspace
    before = list(LessonAvailability.objects.values())
    form = save_lesson_setup(s.user, s.slug, 'availability', data(s, **changes))
    assert form.errors
    assert list(LessonAvailability.objects.values()) == before


def test_later_overlap_rolls_back_earlier_weekday(school_workspace):
    s = school_workspace
    LessonAvailability.objects.filter(teacher=s.teacher).exclude(weekday=2).delete()
    before = list(LessonAvailability.objects.values())
    form = save_lesson_setup(s.user, s.slug, 'availability', data(s))
    assert 'overlaps' in str(form.errors)
    assert list(LessonAvailability.objects.values()) == before


def test_edit_keeps_history_and_rejects_stale_or_stranded_lessons(school_workspace):
    s = school_workspace
    book(vars(s))
    item = LessonAvailability.objects.get(teacher=s.teacher, weekday=0)
    revision = setup_form(s.profile, 'availability', pk=item.pk)['edit_revision'].value()
    invalid = data(s, edit_revision=revision, end_0='09:30')
    assert 'Existing lessons' in str(save_lesson_setup(s.user, s.slug, 'availability', invalid, item.pk).errors)
    good = data(s, edit_revision=revision)
    saved = save_lesson_setup(s.user, s.slug, 'availability', good, item.pk)
    assert saved.is_valid(), saved.errors
    item.refresh_from_db()
    assert item.effective_until == date(2030, 1, 1)
    assert LessonAvailability.objects.filter(teacher=s.teacher, weekday=0, effective_from=date(2030, 1, 2)).exists()
    stale = save_lesson_setup(s.user, s.slug, 'availability', good, item.pk)
    assert 'changed' in str(stale.errors)


def test_availability_writer_requires_editor_and_preserves_legacy_form(school_workspace):
    s = school_workspace
    s.member.role = 'viewer'
    s.member.save(update_fields=['role'])
    with pytest.raises(Http404):
        save_lesson_setup(s.user, s.slug, 'availability', data(s))
    s.policy['simplified'] = False
    assert 'weekdays' not in setup_form(s.profile, 'availability').fields


def test_held_trial_is_protected_when_hours_change(school_workspace):
    from datetime import timedelta
    from django.utils import timezone
    from scheduling.appointment_models import LessonBooking, LessonBookingOffer
    s = school_workspace
    series = book(vars(s))
    # book() returns the series; an unexpired checkout still reserves this time.
    series.occurrences.update(state='held')
    offer = LessonBookingOffer.objects.create(profile=s.profile, teacher=s.teacher,
        service=s.service, location=s.location, title='Trial')
    LessonBooking.objects.create(series=series, offer=offer, contact_name='Parent',
        contact_email='parent@example.invalid', browser_hash='test', hold_until=timezone.now()+timedelta(minutes=15))
    item = LessonAvailability.objects.get(teacher=s.teacher, weekday=0)
    revision = setup_form(s.profile, 'availability', pk=item.pk)['edit_revision'].value()
    result = save_lesson_setup(s.user, s.slug, 'availability', data(s, edit_revision=revision, end_0='09:30'), item.pk)
    assert 'Existing lessons' in str(result.errors)
