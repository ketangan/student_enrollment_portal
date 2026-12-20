"""The same program decision must follow staff, public and converted applications."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.core import mail
from django.db import connection, connections, transaction
from django.urls import reverse

from core.models import AdminAuditLog, Lead, SchoolProgram, SchoolSession, Submission
from core.services.admissions_workflow import APPLICATION_SUBMITTED, with_admissions_status
from core.services.config_loader import SchoolConfig
from core.services.programs import apply_auto_enrollment
from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def intake(monkeypatch, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    school = SchoolFactory(plan="pro", program_field_key="course",
                           automatic_email_preferences={"draft_link": True},
                           feature_flags={"email_notifications_enabled": False})
    config = SchoolConfig({
        "school": {"slug": school.slug, "display_name": school.display_name},
        "admin": {"require_enrollment_approval": True},
        "form": {"sections": [{"title": "Apply", "fields": [
            {"key": "course", "label": "Course", "type": "select", "required": True},
            {"key": "email", "label": "Email", "type": "email", "required": True},
        ]}]},
    })
    monkeypatch.setattr("core.views_school_submissions._safe_load_school_config", lambda slug: config)
    monkeypatch.setattr("core.views_public.load_school_config", lambda slug: config)
    return school, config.raw


@pytest.mark.parametrize("route", ["staff", "public", "converted", "multi", "multi-paused"])
@pytest.mark.parametrize("session_level", [False, True], ids=["program", "session"])
@pytest.mark.parametrize("approval,full,waitlist,expected", [
    (True, False, True, "New"),
    (True, True, True, "New"),
    (False, False, True, "Enrolled"),
    (False, True, True, "Waitlisted"),
    (False, True, False, "New"),
])
def test_placement(client, intake, route, session_level, approval, full, waitlist, expected):
    school, raw = intake
    raw["admin"]["require_enrollment_approval"] = approval
    program = SchoolProgram.objects.create(school=school, code="music", name="Music",
                                           capacity=1, auto_enroll=not session_level,
                                           waitlist_enabled=waitlist)
    session = None
    if session_level:
        session = SchoolSession.objects.create(program=program, code="fall", name="Fall",
                                               capacity=1, auto_enroll=True, waitlist_enabled=waitlist)
    if full:
        Submission.objects.create(school=school, program=program, session=session, status="Enrolled")
    pending = Submission.objects.create(school=school, program=program, session=session)
    data = {"course": f"session:{session.pk}" if session else "program:music",
            "email": "family@example.test"}
    if route == "staff":
        client.force_login(SchoolAdminMembershipFactory(school=school, role="editor").user)
        response = client.post(reverse("school_submission_create", args=[school.slug]), data)
    elif route in ("multi", "multi-paused"):
        if route == "multi":
            school.feature_flags["email_notifications_enabled"] = True
            school.save(update_fields=["feature_flags"])
        raw["forms"] = {
            "course": {"form": raw.pop("form")},
            "finish": {"form": {"sections": [{"title": "Finish", "fields": [
                {"key": "name", "label": "Name", "type": "text"},
            ]}]}},
        }
        step = client.post(reverse("apply_form", args=[school.slug, "course"]), data)
        assert step.status_code == 302
        assert len(mail.outbox) == int(route == "multi")
        if route == "multi":
            assert mail.outbox[0].to == [data["email"]]
            # Pause between steps: the draft must still complete without further email.
            school.feature_flags["email_notifications_enabled"] = False
            school.save(update_fields=["feature_flags"])
        assert not Submission.objects.filter(school=school, data__email=data["email"]).exists()
        response = client.post(reverse("apply_form", args=[school.slug, "finish"]), {"name": "Test"})
    else:
        if route == "converted":
            lead = LeadFactory(school=school, email=data["email"])
        response = client.post(reverse("apply", args=[school.slug]), data)
    assert response.status_code == 302
    created = Submission.objects.get(school=school, data__email=data["email"])
    assert (created.program, created.session, created.status) == (program, session, expected)
    pending.refresh_from_db()
    assert pending.status == "New"
    assert AdminAuditLog.objects.filter(
        object_id=str(created.pk), extra__name__in=["auto_enrolled", "auto_waitlisted"],
    ).count() == int(expected != "New")
    if route == "converted":
        linked = with_admissions_status(Lead.objects.filter(pk=lead.pk), raw).get()
        assert linked.converted_submission_id == created.pk
        if approval:
            assert linked.admissions_status == APPLICATION_SUBMITTED
    if route != "staff":
        success = client.get(response.url)
        assert success.context["on_waitlist"] == (expected == "Waitlisted")
        if expected == "Waitlisted":
            assert success.context["waitlist_message"]
    assert len(mail.outbox) == (1 if route == "multi" else 0)


def test_multi_uses_the_program_step_for_placement_and_staff_edits(client, intake):
    school, raw = intake
    raw["admin"]["require_enrollment_approval"] = False
    raw["forms"] = {
        "course": {"form": raw.pop("form")},
        "finish": {"form": {"sections": [{"title": "Finish", "fields": [
            {"key": "name", "label": "Name", "type": "text"},
        ]}]}},
    }
    music = SchoolProgram.objects.create(school=school, name="Music", code="music",
                                         auto_enroll=True, form_keys=["course"])
    SchoolProgram.objects.create(school=school, name="Other", code="other", form_keys=["finish"])
    data = {"email": "family@example.test", "course": "program:music"}
    assert client.post(reverse("apply_form", args=[school.slug, "course"]), data).status_code == 302
    assert client.post(reverse("apply_form", args=[school.slug, "finish"]), {"name": "Test"}).status_code == 302
    created = Submission.objects.get(school=school)
    assert (created.form_key, created.program, created.status) == ("multi", music, "Enrolled")
    client.force_login(SchoolAdminMembershipFactory(school=school, role="editor").user)
    url = reverse("school_submission_edit", args=[school.slug, created.pk])
    page = client.get(url).content
    assert b"program:music" in page and b"program:other" not in page
    assert client.post(url, {**data, "course": "program:other"}).status_code == 200
    created.refresh_from_db()
    assert created.program == music and not mail.outbox


def test_approval_precedes_legacy_capacity_notice(client, intake):
    school, raw = intake
    SchoolProgram.objects.create(school=school, name="Music", code="music", auto_enroll=True)
    raw["leads"] = {"program_field_key": "course"}
    raw["capacity"] = {"programs": {"program:music": 1}}
    response = client.post(reverse("apply", args=[school.slug]),
                           {"course": "program:music", "email": "family@example.test"})
    assert Submission.objects.get(school=school).status == "New"
    assert not client.get(response.url).context["on_waitlist"]


def test_pending_receipt_is_private_to_the_submitting_school(client, intake, monkeypatch):
    school, raw = intake
    raw["admin"]["require_enrollment_approval"] = False
    other = SchoolFactory(plan="pro")
    configs = {school.slug: SchoolConfig(raw), other.slug: SchoolConfig({
        "school": {"slug": other.slug, "display_name": other.display_name},
    })}
    monkeypatch.setattr("core.views_public.load_school_config", configs.get)
    program = SchoolProgram.objects.create(school=school, name="Music", code="music",
                                           capacity=1, auto_enroll=True, waitlist_enabled=True)
    Submission.objects.create(school=school, program=program, status="Enrolled")
    response = client.post(reverse("apply", args=[school.slug]),
                           {"course": "program:music", "email": "family@example.test"})
    unrelated = client.get(reverse("apply_success", args=[other.slug]))
    assert not unrelated.context["on_waitlist"]
    assert not unrelated.context["submission_public_id"]
    receipt = client.get(response.url)
    assert receipt.context["on_waitlist"]
    assert receipt.context["submission_public_id"] == Submission.objects.get(status="Waitlisted").public_id
    assert not client.get(response.url).context["on_waitlist"]


@pytest.mark.parametrize("archived", ["program", "session", "parent"])
def test_staff_cannot_auto_place_into_inactive_options(client, intake, archived):
    school, raw = intake
    raw["admin"]["require_enrollment_approval"] = False
    program = SchoolProgram.objects.create(school=school, name="Music", code="music",
                                           auto_enroll=True, is_active=archived == "session")
    choice = "program:music"
    if archived != "program":
        session = SchoolSession.objects.create(program=program, name="Fall", code="fall",
                                               auto_enroll=True, is_active=archived == "parent")
        choice = f"session:{session.pk}"
    client.force_login(SchoolAdminMembershipFactory(school=school, role="editor").user)
    response = client.post(reverse("school_submission_create", args=[school.slug]),
                           {"course": choice, "email": "family@example.test"})
    assert response.status_code == 302
    assert Submission.objects.get(school=school).status == "New"
    assert not mail.outbox


@pytest.mark.parametrize("case", ["retry", "reviewed", "switched_off", "session_required", "missing_config"])
def test_placement_rechecks_decision(intake, case):
    school, raw = intake
    raw["admin"]["require_enrollment_approval"] = False
    program = SchoolProgram.objects.create(school=school, name="Music", code="music",
                                           capacity=1, auto_enroll=True, waitlist_enabled=True)
    submission = Submission.objects.create(school=school, program=program)
    if case == "retry":
        apply_auto_enrollment(school, submission, program, config_raw=raw)
    elif case == "reviewed":
        Submission.objects.filter(pk=submission.pk).update(status="Declined")
    elif case == "switched_off":
        SchoolProgram.objects.filter(pk=program.pk).update(auto_enroll=False)
    elif case == "session_required":
        SchoolSession.objects.create(program=program, name="Fall", code="fall")
    elif case == "missing_config":
        raw = None
    apply_auto_enrollment(school, submission, program, config_raw=raw)
    submission.refresh_from_db()
    assert submission.status == {"retry": "Enrolled", "reviewed": "Declined"}.get(case, "New")
    assert AdminAuditLog.objects.filter(extra__name__in=["auto_enrolled", "auto_waitlisted"]).count() == (
        1 if case == "retry" else 0
    )


@pytest.mark.parametrize("case", ["program", "session", "same_submission"])
def test_concurrent_last_seat(transactional_db, case):
    assert connection.vendor == "postgresql"
    school = SchoolFactory(program_field_key="course")
    program = SchoolProgram.objects.create(school=school, name="Music", code="music", capacity=1,
                                           auto_enroll=case != "session", waitlist_enabled=True)
    session = None
    if case == "session":
        session = SchoolSession.objects.create(program=program, name="Fall", code="fall", capacity=1,
                                               auto_enroll=True, waitlist_enabled=True)
    count = 1 if case == "same_submission" else 4
    ids = [Submission.objects.create(school=school, program=program, session=session).pk
           for _ in range(count)]
    attempts = ids * 2 if case == "same_submission" else ids
    ready = Barrier(len(attempts), timeout=10)

    def place(pk):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid(), txid_current()")
                    identity = cursor.fetchone()
                # Every worker reads its pending copy before any worker can place it.
                row = Submission.objects.select_related("school", "program", "session").get(pk=pk)
                ready.wait()
                apply_auto_enrollment(row.school, row, row.program, session=row.session, config_raw={})
                return identity
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(attempts)) as pool:
        workers = list(pool.map(place, attempts))
    assert len({pid for pid, _ in workers}) == len(attempts)
    assert len({txid for _, txid in workers}) == len(attempts)

    rows = Submission.objects.filter(pk__in=ids)
    winner = rows.get(status="Enrolled")
    assert rows.filter(status="Waitlisted").count() == count - 1
    audits = AdminAuditLog.objects.filter(
        model_label="core.submission", object_id__in=[str(pk) for pk in ids],
        extra__name__in=["auto_enrolled", "auto_waitlisted"],
    )
    assert audits.count() == count
    assert audits.get(extra__name="auto_enrolled").object_id == str(winner.pk)
