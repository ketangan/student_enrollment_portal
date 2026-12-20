import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import School, SchoolProgram, Submission
from scheduling.lesson_models import LessonStudent
from scheduling.session_students import student_choices, editor_student_choices
from scheduling.student_enrollment_models import LessonStudentEnrollment
from scheduling.tests.test_lessons import music  # noqa: F401

pytestmark = pytest.mark.django_db


def enroll(m, program, student=None, status="Enrolled"):
    student = student or m["student"]
    submission = Submission.objects.create(school=m["profile"].school, program=program, status=status)
    LessonStudentEnrollment.objects.create(student=student, submission=submission, verified_by=m["user"])
    return submission


def program(m, code="piano"):
    return SchoolProgram.objects.create(school=m["profile"].school, code=code, name=code.title())


def test_only_selected_program_enrollments_with_name_and_email(music):
    piano, violin = program(music), program(music, "violin")
    assert student_choices(music["profile"], piano)["count"] == 0
    enroll(music, piano)
    assert student_choices(music["profile"], violin)["count"] == 0
    result = student_choices(music["profile"], piano)
    assert result["students"] == [{"id": music["student"].pk, "name": "Riley", "email": "family@example.invalid"}]
    for query in ("rIl", "family@", "Riley family"):
        assert student_choices(music["profile"], piano, query=query)["count"] == 1
    assert student_choices(music["profile"], piano, query="missing")["count"] == 0


def test_shared_email_and_name_do_not_merge_or_grant_enrollment(music):
    piano = program(music)
    sibling = LessonStudent.objects.create(household=music["family"], name=music["student"].name)
    enroll(music, piano)
    assert student_choices(music["profile"], piano)["count"] == 1
    enroll(music, piano, sibling)
    result = student_choices(music["profile"], piano)
    assert result["count"] == 2
    assert {s["id"] for s in result["students"]} == {sibling.pk, music["student"].pk}


@pytest.mark.parametrize("status", ["New", "Archived", "Declined", "Waitlisted"])
def test_non_enrolled_records_are_not_choices(music, status):
    piano = program(music)
    enroll(music, piano, status=status)
    assert student_choices(music["profile"], piano)["count"] == 0


def test_repeat_enrollments_are_deduplicated_and_queries_bounded(music):
    piano = program(music)
    enroll(music, piano)
    enroll(music, piano)
    for n in range(30):
        student = LessonStudent.objects.create(household=music["family"], name=f"Student {n:02}")
        enroll(music, piano, student)
    with CaptureQueriesContext(connection) as queries:
        result = student_choices(music["profile"], piano)
    assert len(queries) <= 2
    assert result["count"] == 31 and len(result["students"]) == 25
    second = student_choices(music["profile"], piano, page=result["next_page"])
    assert len(second["students"]) == 6 and second["next_page"] is None


def test_foreign_program_and_forged_link_are_not_exposed(music):
    school = School.objects.create(slug="other-student-picker")
    foreign = SchoolProgram.objects.create(school=school, code="piano", name="Piano")
    with pytest.raises(ValidationError):
        student_choices(music["profile"], foreign)
    piano = program(music)
    submission = Submission.objects.create(school=school, program=piano, status="Enrolled")
    LessonStudentEnrollment.objects.create(student=music["student"], submission=submission)
    assert student_choices(music["profile"], piano)["count"] == 0


@pytest.mark.parametrize("kwargs", [{"page": 0}, {"page": True}, {"page": 100}, {"query": "a" * 101}])
def test_invalid_search_is_rejected(music, kwargs):
    with pytest.raises(ValidationError):
        student_choices(music["profile"], program(music), **kwargs)


def test_editor_lists_unlinked_enrolled_applications_without_merging_names(music):
    piano, violin = program(music), program(music, 'violin')
    enroll(music, piano)
    for _ in range(2):
        Submission.objects.create(school=music['profile'].school, program=piano, status='Enrolled',
            data={'student_name':'Riley', 'parent_email':'family@example.invalid'})
    Submission.objects.create(school=music['profile'].school, program=violin, status='Enrolled',
        data={'student_name':'Other Program'})
    Submission.objects.create(school=music['profile'].school, program=piano, status='Waitlisted',
        data={'student_name':'Waiting'})
    result = editor_student_choices(music['profile'], piano, directory=False, query='Riley family')
    assert result['count'] == 3
    assert len({row.get('enrollment') for row in result['students'] if row.get('enrollment')}) == 2
    assert not LessonStudentEnrollment.objects.exclude(student=music['student']).exists()
    foreign = School.objects.create(slug='foreign-editor-students')
    Submission.objects.create(school=foreign, program=piano, status='Enrolled', data={'student_name':'Leak'})
    assert editor_student_choices(music['profile'], piano, directory=False)['count'] == 3
    with pytest.raises(ValidationError):
        editor_student_choices(music['profile'], SchoolProgram.objects.create(school=foreign, code='x', name='X'), directory=False)


def test_editor_paginates_across_linked_and_unlinked_results(music):
    piano = program(music)
    enroll(music, piano)
    for index in range(30):
        Submission.objects.create(school=music['profile'].school, program=piano, status='Enrolled',
            data={'student_name':f'Student {index}', 'parent_email':'family@example.invalid'})
    with CaptureQueriesContext(connection) as queries:
        first = editor_student_choices(music['profile'], piano, directory=False)
    assert len(queries) <= 4
    second = editor_student_choices(music['profile'], piano, directory=False, page=2)
    assert first['count'] == 31 and len(first['students']) == 25 and len(second['students']) == 6
    first_ids = {row.get('enrollment') for row in first['students'] if row.get('enrollment')}
    assert not first_ids.intersection(row.get('enrollment') for row in second['students'])
    assert editor_student_choices(music['profile'], piano, directory=False, query='Student 29')['count'] == 1
