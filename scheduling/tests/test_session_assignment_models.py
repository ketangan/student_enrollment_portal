import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from core.models import School, Submission
from scheduling.lesson_forms import SeriesForm
from scheduling.lesson_models import LessonHousehold, LessonSeries, LessonStudent, LessonTeacher
from scheduling.lessons import capacity_lessons, slot_conflict
from scheduling.models import SchedulingProfile
from scheduling.session_claim_models import TrialSessionClaim
from scheduling.student_enrollment_models import LessonStudentEnrollment
from scheduling.teacher_formats import series_format
from scheduling.tests.test_lessons import book, music  # noqa: F401

pytestmark = pytest.mark.django_db


def open_trial(m):
    series = book(m)
    series.student = None
    series.session_format = "trial"
    series.save(update_fields=["student", "session_format"])
    return series


def claim(item, student, **extra):
    return TrialSessionClaim.objects.create(occurrence=item, student=student,
        submission_key=uuid.uuid4(), submission_digest="a" * 64,
        hold_until=timezone.now() + timedelta(minutes=15), **extra)


def test_trial_students_are_independent_and_series_is_unassigned(music):
    series = open_trial(music)
    first, second, third = list(series.occurrences.all())
    sibling = LessonStudent.objects.create(household=music["family"], name="Other student")
    first.student = music["student"]
    second.student = sibling
    for item in (first, second):
        item.full_clean()
        item.save(update_fields=["student"])
    assert first.assigned_student == music["student"]
    assert second.assigned_student == sibling
    assert third.assigned_student is None
    series.refresh_from_db()
    assert series.student is None
    assert series_format(series) == "trial"


def test_private_series_keeps_one_student_and_legacy_forms_require_it(music):
    series = book(music)
    assert series.session_format == ""
    assert series_format(series) == "private"
    assert all(item.assigned_student == music["student"] for item in series.occurrences.all())
    series.session_format = "private"
    series.save(update_fields=["session_format"])
    first = series.occurrences.first()
    first.student = music["student"]
    with pytest.raises(ValidationError, match="series"):
        first.full_clean()
    assert not SeriesForm({**music["data"], "student": ""}, profile=music["profile"]).is_valid()


def test_trial_series_rejects_shared_student_and_invalid_format(music):
    series = book(music)
    for changes in ({"session_format": "trial"}, {"session_format": "unknown"}):
        with pytest.raises(IntegrityError), transaction.atomic():
            LessonSeries.objects.filter(pk=series.pk).update(**changes)


def test_open_occurrences_still_reserve_teacher_and_room(music):
    series = open_trial(music)
    item = series.occurrences.first()
    data = {key: music[key] for key in ("teacher", "service", "room", "location")}
    data["student"] = None
    assert capacity_lessons().filter(pk=item.pk).exists()
    assert "Teacher" in slot_conflict(data, item.starts_at, item.ends_at)
    assert slot_conflict(data, item.starts_at, item.ends_at, exclude_ids=[item.pk]) == ""


def test_trial_assignment_blocks_students_across_other_teachers(music):
    item = open_trial(music).occurrences.first()
    item.student = music["student"]
    item.save(update_fields=["student"])
    teacher = LessonTeacher.objects.create(profile=music["profile"], name="Another teacher")
    data = dict(teacher=teacher, student=music["student"], room=None,
        location=music["location"], service=music["service"])
    assert "Student" in slot_conflict(data, item.starts_at, item.ends_at)


def test_only_one_active_claim_per_occurrence_and_expiry_keeps_history(music):
    series = open_trial(music)
    first, second, _ = list(series.occurrences.all())
    original = claim(first, music["student"])
    with pytest.raises(IntegrityError), transaction.atomic():
        claim(first, music["student"])
    assert claim(second, music["student"]).pk != original.pk
    original.state = "released"
    original.save(update_fields=["state"])
    replacement = claim(first, music["student"])
    assert first.trial_claims.count() == 2
    with pytest.raises(IntegrityError), transaction.atomic():
        TrialSessionClaim.objects.filter(pk=original.pk).update(state="confirmed")
    replacement.refresh_from_db()
    assert replacement.state == "held"


def test_claim_constraints_and_no_private_claim(music):
    private = book(music).occurrences.first()
    candidate = TrialSessionClaim(occurrence=private, student=music["student"])
    with pytest.raises(ValidationError, match="explicit trial"):
        candidate.clean()
    series = private.series
    series.student = None
    series.session_format = "trial"
    series.save()
    item = claim(private, music["student"])
    for changes in ({"state": "bogus"}, {"hold_until": None}):
        with pytest.raises(IntegrityError), transaction.atomic():
            TrialSessionClaim.objects.filter(pk=item.pk).update(**changes)


def test_student_links_and_assignments_cannot_cross_schools(music):
    school = School.objects.create(slug="different-session-school")
    profile = SchedulingProfile.objects.create(school=school)
    family = LessonHousehold.objects.create(profile=profile, name="Family", email="same@example.invalid")
    foreign = LessonStudent.objects.create(household=family, name=music["student"].name)
    item = open_trial(music).occurrences.first()
    item.student = foreign
    with pytest.raises(ValidationError, match="workspace"):
        item.clean()
    with pytest.raises(ValidationError, match="workspace"):
        TrialSessionClaim(occurrence=item, student=foreign).clean()
    submission = Submission.objects.create(school=school)
    with pytest.raises(ValidationError, match="same school"):
        LessonStudentEnrollment(student=music["student"], submission=submission).clean()


def test_explicit_enrollment_link_does_not_merge_siblings(music):
    submission = Submission.objects.create(school=music["profile"].school)
    sibling = LessonStudent.objects.create(household=music["family"], name=music["student"].name)
    link = LessonStudentEnrollment(student=music["student"], submission=submission,
        verified_by=music["user"])
    link.full_clean()
    link.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        LessonStudentEnrollment.objects.create(student=sibling, submission=submission)
    assert sibling.enrollment_links.count() == 0


@pytest.mark.django_db(transaction=True)
def test_competing_claims_have_one_winner(music):
    item = open_trial(music).occurrences.first()

    def run(_):
        close_old_connections()
        try:
            with transaction.atomic():
                return claim(item, music["student"]).pk
        except IntegrityError:
            return None
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert sum(value is not None for value in results) == 1
    assert item.trial_claims.count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_additive_migrations_preserve_existing_assignments(music):
    series = book(music)
    snapshot, student_id = series.snapshot, series.student_id
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([("scheduling", "0073_room_programs")])
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        series.refresh_from_db()
        assert series.student_id == student_id
        assert series.snapshot == snapshot
        assert series.session_format == ""
        assert series.occurrences.count() == 3
        assert not series.occurrences.filter(student__isnull=False).exists()
        assert not TrialSessionClaim.objects.exists()
        assert not LessonStudentEnrollment.objects.exists()
    finally:
        MigrationExecutor(connection).migrate(latest)
