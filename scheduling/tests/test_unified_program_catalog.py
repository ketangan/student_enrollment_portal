from datetime import date, timedelta

import pytest
from django.http import Http404

from core.models import School, SchoolProgram
from core.services.programs import get_program_options, has_enrollment_options
from scheduling import appointments, lessons
from scheduling.appointment_forms import OfferForm
from scheduling.lesson_forms import SeriesForm
from scheduling.program_catalog import adapter, services
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_appointments import offer, offer_data

pytestmark = pytest.mark.django_db


@pytest.fixture
def catalog(music):
    school = music['profile'].school
    school.unified_program_catalog = True
    school.save(update_fields=['unified_program_catalog'])
    program = SchoolProgram.objects.create(school=school, code='piano', name='Piano Lessons')
    music['service'].program = program
    music['service'].save(update_fields=['program'])
    music['data']['duration_minutes'] = '60'
    return program


def test_one_program_supports_hour_lessons_and_half_hour_trials(music, catalog, offer):
    series = book(music)
    occurrence = series.occurrences.first()
    assert occurrence.ends_at - occurrence.starts_at == timedelta(hours=1)
    assert series.snapshot['service'] == catalog.name
    assert series.snapshot['duration_minutes'] == 60
    offer.duration_minutes = 30
    offer.save()
    rows = appointments.day_slots(offer, date(2030, 1, 8))
    assert rows and all(r['ends_at'] - r['starts_at'] == timedelta(minutes=30) for r in rows)
    assert music['service'].duration_minutes == 30


def test_rename_and_archive_preserve_existing_schedule(music, catalog):
    series = book(music)
    snapshot = dict(series.snapshot)
    before = list(series.occurrences.values_list('starts_at', 'ends_at', 'state'))
    catalog.name = 'Piano Studio'
    catalog.save()
    form = SeriesForm(profile=music['profile'])
    assert 'Piano Studio' in str(form['service'])
    catalog.is_active = False
    catalog.save()
    assert not services(music['profile']).exists()
    series.refresh_from_db()
    assert series.snapshot == snapshot
    assert list(series.occurrences.values_list('starts_at', 'ends_at', 'state')) == before


def test_program_visibility_and_teacher_assignment_are_independent(music, catalog):
    program = SchoolProgram.objects.create(school=catalog.school, code='voice', name='Voice', public_forms_enabled=False)
    assert 'voice' not in {p['value'] for p in get_program_options(catalog.school)}
    item = adapter(music['profile'], program)
    assert item.program == program
    assert not item.lessonteacher_set.exists()
    assert not appointments.offers(music['profile']).exists()
    assert adapter(music['profile'], program).pk == item.pk
    catalog.public_forms_enabled = False
    catalog.save()
    assert not has_enrollment_options(catalog.school)


def test_teacher_form_reuses_programs_and_blocks_legacy_editor(music, catalog):
    form = lessons.setup_form(music['profile'], 'teachers', pk=music['teacher'].pk)
    assert 'programs' in form.fields and 'services' not in form.fields
    assert form.initial['programs'] == [catalog.pk]
    assert 'Piano Lessons' in str(form['programs'])
    with pytest.raises(Http404):
        lessons.setup_form(music['profile'], 'services', pk=music['service'].pk)


def test_foreign_programs_and_unassigned_teachers_are_not_accepted(music, catalog):
    other = School.objects.create(slug='other-catalog')
    foreign = SchoolProgram.objects.create(school=other, code='voice', name='Voice')
    from django.core.exceptions import ValidationError
    with pytest.raises(ValidationError):
        adapter(music['profile'], foreign)
    music['teacher'].services.clear()
    form = SeriesForm(music['data'], profile=music['profile'])
    assert not form.is_valid() and 'teacher' in form.errors


def test_trial_duration_is_explicit_and_archived_program_unavailable(music, catalog, offer):
    form = OfferForm(offer_data(offer, duration_minutes='30'), profile=music['profile'])
    assert form.is_valid(), form.errors
    saved = form.save()
    assert saved.duration_minutes == 30
    catalog.is_active = False
    catalog.save()
    assert not appointments.offers(music['profile']).exists()


def test_legacy_school_retains_service_editor_and_duration(music):
    assert 'duration_minutes' not in SeriesForm(profile=music['profile']).fields
    assert 'name' in lessons.setup_form(music['profile'], 'services').fields
    assert not music['profile'].school.unified_program_catalog


def test_teacher_save_adds_program_and_preserves_archived_assignments(music, catalog):
    catalog.is_active = False
    catalog.save()
    voice = SchoolProgram.objects.create(school=catalog.school, code='voice', name='Voice', public_forms_enabled=False)
    initial = lessons.setup_form(music['profile'], 'teachers', pk=music['teacher'].pk)
    form = lessons.setup_form(music['profile'], 'teachers', pk=music['teacher'].pk,
        data={'name': music['teacher'].name, 'programs': [voice.pk], 'formats': ['private', 'trial', 'group'], 'buffer_minutes': 0,
              'travel_minutes': 0, 'is_active': 'on', 'edit_revision': initial['edit_revision'].value()})
    assert form.is_valid(), form.errors
    teacher = form.save()
    assert set(teacher.services.values_list('program_id', flat=True)) == {catalog.pk, voice.pk}
