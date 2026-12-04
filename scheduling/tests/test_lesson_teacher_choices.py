import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import School
from scheduling.lesson_forms import SeriesForm
from scheduling.lesson_models import LessonTeacher, LessonService, LessonStudent, LessonHousehold
from scheduling.models import SchedulingProfile
from scheduling.tests.test_lessons import music

pytestmark = pytest.mark.django_db


def test_student_labels_do_not_repeat_identical_contact_names():
    household = LessonHousehold(name=" Avery Morgan ")
    student = LessonStudent(name="Avery Morgan", household=household)
    assert str(student) == "Avery Morgan"
    household.name = "AVERY MORGAN"
    assert str(student) == "Avery Morgan"
    household.name = "Jamie Morgan"
    assert str(student) == "Avery Morgan (contact: Jamie Morgan)"


def test_teacher_options_reuse_assignments_and_exclude_other_schools(music):
    m = music
    service = LessonService.objects.create(profile=m['profile'], name='Violin', duration_minutes=30)
    m['teacher'].services.add(service)
    LessonTeacher.objects.create(profile=m['profile'], name='Inactive', is_active=False)
    school = School.objects.create(slug='foreign-music', display_name='Foreign school')
    profile = SchedulingProfile.objects.create(school=school)
    LessonTeacher.objects.create(profile=profile, name='Foreign teacher')
    form = SeriesForm(profile=m['profile'])
    html = str(form['teacher'])
    assert 'data-service-teacher' in html
    assert f'data-services="{m["service"].pk} {service.pk}"' in html
    assert 'Foreign teacher' not in html and 'Inactive' not in html
    assert 'data-lesson-service' in str(form['service'])


def test_teacher_choices_do_not_add_per_teacher_queries(music):
    m = music

    def render_count():
        form = SeriesForm(profile=m['profile'])
        with CaptureQueriesContext(connection) as queries:
            str(form['teacher'])
        return len(queries)

    before = render_count()
    for index in range(8):
        teacher = LessonTeacher.objects.create(profile=m['profile'], name=f'Teacher {index}')
        teacher.services.add(m['service'])
    assert render_count() == before


def test_server_rejects_forged_unqualified_selection_and_retains_valid_values(music):
    m = music
    wrong = LessonTeacher.objects.create(profile=m['profile'], name='Other instrument')
    form = SeriesForm({**m['data'], 'teacher': wrong.pk}, profile=m['profile'])
    assert not form.is_valid()
    assert form.errors['teacher'] == ['Choose a teacher who offers this lesson type.']
    valid = SeriesForm(m['data'], profile=m['profile'])
    assert valid.is_valid(), valid.errors
    assert valid['teacher'].value() == str(m['teacher'].pk)
