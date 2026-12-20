"""Shared student search. Callers authorize each source before querying it."""

from django.core.exceptions import ValidationError
from django.core.paginator import EmptyPage, Paginator
from django.db.models import Exists, OuterRef, Q

from .appointment_models import LessonBooking
from .lesson_models import LessonStudent
from .student_enrollment_models import LessonStudentEnrollment


def linked_student(profile, submission):
    link = LessonStudentEnrollment.objects.filter(submission=submission,
        student__household__profile=profile).select_related("student__household").first()
    if link:
        return link.student
    booking = LessonBooking.objects.filter(Q(offer__isnull=True) | Q(offer__profile=profile), enrollment_submission=submission,
        series__profile=profile
    ).filter(Q(series__student__isnull=False) | Q(claim__student__isnull=False)
    ).select_related("series__student__household", "claim__student__household").first()
    return booking.booked_student if booking else None


def submission_student(submission):
    from types import SimpleNamespace
    from core.models import Submission
    values = submission.data or {}
    email = next((str(values[key]).strip() for key in Submission._SEARCH_EMAIL_KEYS if values.get(key)), "")
    return SimpleNamespace(name=submission.student_display_name(), household=SimpleNamespace(email=email))


def assign_enrollment(profile, submission, user, program):
    """Called inside the session transaction and tenant lock; never match by name/email."""
    from .lesson_models import LessonHousehold
    from core.models import Submission
    submission = Submission.objects.select_for_update().get(pk=submission.pk)
    if (submission.school_id != profile.school_id or submission.status != "Enrolled"
            or submission.program_id != program.pk):
        raise ValidationError("This student is no longer enrolled. Refresh the student list.")
    student = linked_student(profile, submission)
    if student:
        return student
    details = submission_student(submission)
    if not details.name or len(details.name) > 100:
        raise ValidationError("Update the student's name in their application before scheduling.")
    household = LessonHousehold.objects.create(profile=profile, name=details.name,
        email=details.household.email)
    student = LessonStudent.objects.create(household=household, name=details.name)
    LessonStudentEnrollment.objects.create(student=student, submission=submission, verified_by=user)
    return student


def roster_students(profile, program, *, directory):
    if not directory:
        return enrolled_students(profile, program)
    if program.school_id != profile.school_id:
        raise ValidationError("Choose a program in this school.")
    return LessonStudent.objects.filter(household__profile=profile).select_related("household")


def editor_student_choices(profile, program, *, directory, query="", page=1, exclude_students=(), exclude_enrollments=()):
    """Search exactly one roster source. Only admissions can supply unlinked applications."""
    from core.models import Submission
    if not isinstance(query, str) or len(query) > 100 or type(page) is not int or page < 1:
        raise ValidationError("Choose a valid student search and page.")
    linked = roster_students(profile, program, directory=directory).exclude(pk__in=exclude_students)
    for word in query.strip().split():
        linked = linked.filter(Q(name__icontains=word) | Q(household__email__icontains=word))
    unlinked = Submission.objects.none()
    if not directory:
        unlinked = _unlinked_enrollments(profile, program, query, exclude_enrollments)
    linked_count, unlinked_count = linked.count(), unlinked.count()
    total, offset = linked_count + unlinked_count, (page - 1) * 25
    if offset >= total and page != 1:
        raise ValidationError("This student results page no longer exists.")
    rows = [{"id": s.pk, "name": s.name, "email": s.household.email}
            for s in linked.order_by("name", "pk")[offset:offset + 25]]
    start = max(0, offset - linked_count)
    for submission in unlinked.order_by("pk")[start:start + 25 - len(rows)]:
        details = submission_student(submission)
        rows.append({"id": "", "enrollment": submission.pk, "name": details.name,
                     "email": details.household.email})
    return {"count": total, "page": page, "next_page": page + 1 if offset + 25 < total else None, "students": rows}


def _unlinked_enrollments(profile, program, query, exclude_enrollments):
    from core.models import Submission
    links = LessonStudentEnrollment.objects.filter(submission_id=OuterRef("pk"))
    bookings = LessonBooking.objects.filter(enrollment_submission_id=OuterRef("pk")).filter(
        Q(series__student__isnull=False) | Q(claim__student__isnull=False))
    unlinked = Submission.objects.filter(school_id=profile.school_id, program=program, status="Enrolled").exclude(pk__in=exclude_enrollments).alias(
        has_link=Exists(links), has_booking=Exists(bookings)).filter(has_link=False, has_booking=False)
    for word in query.strip().split():
        match = Q()
        for key in ("student_first_name", "first_name", "child_first_name", "student_last_name",
                    "last_name", "child_last_name", "applicant_name", "student_name", *Submission._SEARCH_EMAIL_KEYS):
            match |= Q(**{f"data__{key}__icontains": word})
        unlinked = unlinked.filter(match)
    return unlinked


def enrolled_students(profile, program):
    if program.school_id != profile.school_id:
        raise ValidationError("Choose a program in this school.")
    filters = dict(submission__school_id=profile.school_id,
        submission__program_id=program.pk, submission__status="Enrolled")
    explicit = LessonStudentEnrollment.objects.filter(student_id=OuterRef("pk"), **filters)
    # Existing staff-verified trial/application links are also valid evidence.
    legacy = LessonBooking.objects.filter(
        Q(series__student_id=OuterRef("pk")) | Q(claim__student_id=OuterRef("pk")),
        Q(offer__isnull=True) | Q(offer__profile=profile),
        series__profile=profile,
        enrollment_submission__school_id=profile.school_id,
        enrollment_submission__program_id=program.pk,
        enrollment_submission__status="Enrolled")
    return LessonStudent.objects.filter(household__profile=profile).alias(
        verified_enrollment=Exists(explicit), verified_booking=Exists(legacy)
    ).filter(Q(verified_enrollment=True) | Q(verified_booking=True)).select_related("household")


def student_choices(profile, program, *, query="", page=1):
    if not isinstance(query, str) or len(query) > 100 or type(page) is not int or page < 1:
        raise ValidationError("Choose a valid student search and page.")
    students = enrolled_students(profile, program)
    words = query.strip().split()
    for word in words:
        students = students.filter(Q(name__icontains=word) | Q(household__email__icontains=word))
    paginator = Paginator(students.order_by("name", "pk"), 25)
    try:
        result = paginator.page(page)
    except EmptyPage as exc:
        raise ValidationError("This student results page no longer exists.") from exc
    return {"count": paginator.count, "page": page,
        "next_page": result.next_page_number() if result.has_next() else None,
        "students": [{"id": student.pk, "name": student.name,
                      "email": student.household.email} for student in result]}
