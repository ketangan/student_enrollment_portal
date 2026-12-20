"""Scheduling-led classes must work without an application or an admissions role."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections
from django.http import Http404
from django.test.utils import CaptureQueriesContext

from core.models import School, SchoolAdminMembership, Submission
from scheduling import group_session_editor as groups
from scheduling.lesson_models import LessonHousehold, LessonStudent
from scheduling.models import RequestParticipant, Reservation, SchedulingProfile, Session
from scheduling.student_enrollment_models import LessonStudentEnrollment
from scheduling.tests.test_group_session_editor import values
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


@pytest.fixture
def studio(school_workspace, catalog):
    s = school_workspace
    for key in ("optional_features", "teacher_self_service", "direct_enrollment", "enrollment_linking"):
        s.policy.pop(key, None)
    s.config.raw.pop("form")
    s.config.raw["scheduling"]["workflows"] = {
        "class_setup": "schedule", "group_roster": "directory", "session_editor": True, "optional_features": ["family_management"],
    }
    s.profile.native_reservations_enabled = s.profile.calendar_enabled = True
    s.profile.save()
    s.teacher.allows_group = True
    s.teacher.save()
    SchoolAdminMembership.objects.filter(school=catalog.school, user=s.user).delete()
    s.user.is_staff = False
    s.user.save(update_fields=["is_staff"])
    s.endpoint = url(s, "session_editor_new", session_format="group")
    s.query = {"mode": "students", "service": s.service.pk}
    return s


def test_directory_series_edit_remove_and_history(studio, mailoutbox):
    s = studio
    assert s.client.get(url(s, "lesson_setup"), {"section": "students"}).status_code == 200
    assert b"Class roster" in s.client.get(s.endpoint).content
    student = f"s:{s.student.pk}"
    result = s.client.get(s.endpoint, {**s.query, "q": "Ril family@"}).json()
    assert result["students"] == [{"id": s.student.pk, "name": s.student.name, "email": s.family.email}]
    assert not s.client.get(s.endpoint, {**s.query, "roster": json.dumps([student])}).json()["count"]
    payload = values(s, roster=json.dumps([student]), repeats="weekly", weekdays=["0"])
    assert s.client.post(s.endpoint, payload).json()["saved"]
    assert s.client.post(s.endpoint, payload).json()["saved"]
    first, middle, last = Session.objects.order_by("starts_at")
    assert first.series_id and first.series_id == middle.series_id == last.series_id
    second = LessonStudent.objects.create(household=s.family, name="Sibling")
    edit = url(s, "session_editor_edit", session_format="group", pk=middle.pk)
    assert s.client.post(edit, values(s, middle, roster=json.dumps([f"s:{second.pk}"]))).json()["saved"]
    assert middle.reservations.get(state="canceled").workshop_request.purchaser_name == s.student.name
    assert middle.reservations.get(state="confirmed").workshop_request.purchaser_name == second.name
    for other in (first, last):
        assert other.reservations.get().state == "confirmed"
        assert groups.roster(s.profile, other)[0]["key"] == student
    assert RequestParticipant.objects.filter(student=s.student).count() == 3
    assert not Submission.objects.exists() and not LessonStudentEnrollment.objects.exists()
    assert not Session.objects.filter(is_published=True).exists() and not mailoutbox


def test_no_application_lookup_including_forged_fields(studio):
    s = studio
    secret = Submission.objects.create(school=s.profile.school, program=s.service.program,
        status="Enrolled", data={"student_name": "Admissions Only", "email": "private@example.invalid"})
    with CaptureQueriesContext(connection) as queries:
        results = s.client.get(s.endpoint, {**s.query, "q": "Admissions"}).json()
        assert not results["count"]
        for attempt in ({"roster": json.dumps([f"e:{secret.pk}"])}, {"enrollment": secret.pk}, {"student": s.student.pk}):
            payload = values(s, **attempt)
            result = s.client.post(s.endpoint, payload)
            assert result.status_code == 400 and b"Admissions Only" not in result.content
            with pytest.raises(ValidationError):
                groups.save(s.user, s.slug, payload)
            for mode in ("validate", "options"):
                response = s.client.get(s.endpoint, {**payload.dict(), "mode": mode})
                assert response.status_code == 200 and b"private@example.invalid" not in response.content
    assert not any('"core_submission"' in q["sql"] for q in queries)
    assert not Session.objects.exists()
    secret.refresh_from_db()
    assert secret.status == "Enrolled"


@pytest.mark.parametrize("canceled", [True, False])
def test_read_only_directory_roster(studio, canceled):
    from datetime import timedelta
    from django.utils import timezone

    s = studio
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f"s:{s.student.pk}"])))
    item = Session.objects.get()
    if canceled:
        item.canceled_at = timezone.now()
    else:
        item.starts_at = timezone.now() - timedelta(days=1)
        item.ends_at = item.starts_at + timedelta(minutes=30)
    item.save()
    route = url(s, "session_editor_edit", session_format="group", pk=item.pk)
    response = s.client.get(route)
    assert response.status_code == 200 and response.context["read_only"]
    assert s.student.name in response.content.decode() and b"data-save-session" not in response.content
    assert s.client.post(route, values(s, item)).status_code == 400
    assert s.client.get(route, s.query).status_code == 400


def test_mixed_authority_and_revocation(studio):
    s = studio
    s.user.is_staff = True
    s.user.save()
    member = SchoolAdminMembership.objects.create(school=s.profile.school, user=s.user, role="editor")
    enrolled = Submission.objects.create(school=s.profile.school, program=s.service.program, status="Enrolled",
        data={"student_first_name": "Casey", "guardian_email": "casey@example.invalid"})
    # The directory and unlinked applications must never become one ambiguous list.
    workflow = s.config.raw["scheduling"]["workflows"]
    assert s.client.get(s.endpoint, s.query).json()["count"] == 1
    payload = values(s, roster=json.dumps([f"e:{enrolled.pk}"]))
    assert s.client.post(s.endpoint, payload).status_code == 400
    workflow.pop("group_roster")
    results = s.client.get(s.endpoint, s.query).json()
    assert results["count"] == 1 and results["students"][0]["enrollment"] == enrolled.pk
    assert s.client.post(s.endpoint, values(s, roster=json.dumps([f"s:{s.student.pk}"]))).status_code == 400
    member.role = "viewer"
    member.save()
    assert s.client.get(s.endpoint, s.query).status_code == 404
    assert s.client.post(s.endpoint, payload).status_code == 404
    member.role = "editor"
    member.save()
    assert s.client.post(s.endpoint, payload).json()["saved"]
    assert Reservation.objects.count() == 1
    assert LessonStudentEnrollment.objects.get().submission_id == enrolled.pk
    assert s.client.get(s.endpoint, s.query).json()["count"] == 1


def test_directory_is_explicit_even_for_superusers(studio):
    s = studio
    s.user.is_superuser = s.user.is_staff = True
    s.user.save()
    workflow = s.config.raw["scheduling"]["workflows"]
    assert s.client.get(s.endpoint, s.query).json()["count"] == 1
    workflow.pop("group_roster")
    workflow.pop("optional_features")
    assert not s.client.get(s.endpoint, s.query).json()["count"]


@pytest.mark.parametrize("restriction", ["location", "viewer", "scheduler", "paused", "disabled", "directory_off"])
def test_recheck_permissions_on_post_and_search(studio, restriction):
    s = studio
    payload = values(s, roster=json.dumps([f"s:{s.student.pk}"]))
    if restriction == "directory_off":
        s.config.raw["scheduling"]["workflows"]["optional_features"] = []
    elif restriction == "disabled":
        s.profile.enabled = False
        s.profile.save()
    elif restriction == "location":
        s.member.all_locations = False
        s.member.locations.add(s.location)
    elif restriction == "paused":
        s.member.is_active = False
    else:
        s.member.role = restriction
    s.member.save()
    if restriction in {"viewer", "scheduler", "location", "directory_off"}:
        calendar = s.client.get(url(s, "school_schedule"), {"view": "calendar"})
        assert calendar.status_code == 200
        assert not calendar.context["journey_features"]["group_editor"]
        assert s.endpoint not in calendar.content.decode()
    assert s.client.get(s.endpoint, s.query).status_code == 404
    assert s.client.post(s.endpoint, payload).status_code == 404
    with pytest.raises(Http404):
        groups.save(s.user, s.slug, payload)
    assert not Session.objects.exists()


def test_completed_booking_cannot_be_removed(studio):
    s = studio
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f"s:{s.student.pk}"])))
    session = Session.objects.get()
    booking = session.reservations.get()
    booking.state = Reservation.State.COMPLETED
    booking.save()
    assert groups.roster(s.profile, session)[0]["protected"]
    with pytest.raises(ValidationError, match="cancellation"):
        groups.save(s.user, s.slug, values(s, session), session.pk)
    assert session.reservations.get().state == Reservation.State.COMPLETED
    assert RequestParticipant.objects.get().student == s.student


def test_invalid_roster_keys_rejected_on_search_and_save(studio):
    s = studio
    for key in ("e:bad", "s:0", "s:" + "9" * 30, "s:2.5", f"s:{2**63}"):
        roster = json.dumps([key])
        assert s.client.get(s.endpoint, {**s.query, "roster": roster}).status_code == 400
        assert s.client.post(s.endpoint, values(s, roster=roster)).status_code == 400
    # A reservation ID is valid only for a booking already on this class.
    assert s.client.post(s.endpoint, values(s, roster=json.dumps(["r:1"]))).status_code == 400
    assert not Session.objects.exists()


def test_foreign_duplicate_and_full_roster_rejected(studio):
    s = studio
    foreign = SchedulingProfile.objects.create(school=School.objects.create(slug="another-studio"))
    family = LessonHousehold.objects.create(profile=foreign, name="Other", email="other@example.invalid")
    stranger = LessonStudent.objects.create(household=family, name="Foreign")
    sibling = LessonStudent.objects.create(household=s.family, name=s.student.name)
    assert s.client.get(s.endpoint, s.query).json()["count"] == 2
    for ids, places in (([stranger.pk], 3), ([s.student.pk, s.student.pk], 3), ([s.student.pk, sibling.pk], 1)):
        roster = json.dumps([f"s:{pk}" for pk in ids])
        assert s.client.post(s.endpoint, values(s, capacity=places, roster=roster)).status_code == 400
    assert not Session.objects.exists()
    assert s.client.post(s.endpoint, values(s, capacity=2, roster=roster)).json()["saved"]
    assert Reservation.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_edits_for_last_place_reject_stale_save(studio):
    s = studio
    groups.save(s.user, s.slug, values(s, capacity=1))
    session = Session.objects.get()
    sibling = LessonStudent.objects.create(household=s.family, name="Sibling")
    payloads = [values(s, session, capacity=1, roster=json.dumps([f"s:{p.pk}"])) for p in (s.student, sibling)]
    ready = Barrier(2, timeout=15)

    def save(payload):
        close_old_connections()
        try:
            ready.wait()
            return groups.save(s.user, s.slug, payload, session.pk)[0]["saved"]
        except ValidationError:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(save, payloads)).count(True) == 1
    assert session.reservations.get().state == "confirmed"
    assert not Submission.objects.exists()
