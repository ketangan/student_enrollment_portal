"""3a: the Forms catalog is a school-scoped operational setting, not an entitlement."""
from io import StringIO

import pytest
import yaml
from django.core import mail
from django.core.management import call_command, CommandError
from django.urls import reverse

from core.models import SchoolProgram, SchoolSession, Submission
from core.services.capacity import get_capacity_summary
from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory
from core.views_school_common import _build_lead_prefill_data

pytestmark = pytest.mark.django_db


@pytest.fixture
def write_config(settings, tmp_path):
    # Use the real loader so a lazily imported command never retains a mock.
    settings.BASE_DIR = tmp_path
    directory = tmp_path / "configs" / "schools"
    directory.mkdir(parents=True)

    def save(raw):
        path = directory / (raw["school"]["slug"] + ".yaml")
        path.write_text(yaml.safe_dump(raw), encoding="utf-8")

    return save


@pytest.fixture
def catalog(client, write_config):
    school = SchoolFactory(plan="custom", program_field_key="course",
                           feature_flags={"email_notifications_enabled": False})
    raw = {
        "school": {"slug": school.slug, "display_name": school.display_name},
        "admin": {"require_enrollment_approval": True},
        "form": {"sections": [{"title": "Application", "fields": [
            {"key": "course", "type": "select", "label": "Course", "required": True},
        ]}]},
    }
    write_config(raw)
    client.force_login(SchoolAdminMembershipFactory(school=school, role="editor").user)
    program = SchoolProgram.objects.create(school=school, code="art", name="Art", capacity=2,
                                           auto_enroll=True, waitlist_enabled=True)
    return school, raw, program


@pytest.mark.parametrize("forged", [False, True])
def test_review_wins_on_every_settings_writer(client, catalog, write_config, forged):
    school, raw, program = catalog
    program.auto_enroll = program.waitlist_enabled = not forged
    program.save()
    pending = Submission.objects.create(school=school, program=program, status="New")
    flags = {"auto_enroll": "1", "waitlist_enabled": "1"} if forged else {}
    form = {"capacity": "3", **flags}
    args = [school.slug, program.pk]
    assert client.post(reverse("school_program_create", args=[school.slug]),
                       {"name": "Dance", **form}).status_code == 302
    assert client.post(reverse("school_program_edit", args=args), {"name": "Art", **form}).status_code == 302
    assert client.post(reverse("school_session_create", args=args), {"name": "Fall", **form}).status_code == 302
    session = program.sessions.get()
    assert not session.auto_enroll and not session.waitlist_enabled
    session.auto_enroll = session.waitlist_enabled = not forged
    session.save()
    assert client.post(reverse("school_session_edit", args=[*args, session.pk]),
                       {"name": "Winter", "code": session.code, **form}).status_code == 302
    assert client.post(reverse("school_session_generate", args=args), {
        "start_date": "2030-01-07", "end_date": "2030-01-14", "time_label": "2 PM",
        "day_of_week": "0", **form,
    }).status_code == 302
    for item in (session, program):
        item.refresh_from_db()
        assert item.auto_enroll == item.waitlist_enabled == (not forged)
    assert program.capacity == 3
    assert program.sessions.count() == 3
    assert not program.sessions.exclude(pk=session.pk).filter(auto_enroll=True).exists()
    assert not school.programs.get(name="Dance").auto_enroll
    assert not mail.outbox
    pending.refresh_from_db()
    assert pending.status == "New"
    raw["admin"]["require_enrollment_approval"] = False
    write_config(raw)
    assert b'id_auto_enroll' in client.get(reverse("school_session_edit", args=[*args, session.pk])).content
    assert b'id_auto_enroll' not in client.get(reverse("school_program_edit", args=args)).content


def test_forms_warning_obeys_actual_visibility_and_session_rules(client, catalog):
    school, raw, program = catalog
    school.unified_program_catalog = True
    school.save()
    url = reverse("school_settings", args=[school.slug]) + "?tab=forms"
    def warning():
        return client.get(url).context["programs_no_active_warning"]
    assert not warning()
    program.public_forms_enabled = False
    program.save()
    assert warning()
    program.public_forms_enabled = True
    program.form_keys = ["other"]
    program.save()
    assert warning()
    program.form_keys = []
    program.save()
    cohort = SchoolSession.objects.create(program=program, name="Winter", is_active=False)
    assert warning()
    cohort.is_active = True
    cohort.save()
    assert not warning()


def test_forms_retains_display_order_then_name(client, catalog):
    school, _, program = catalog
    SchoolProgram.objects.create(school=school, code="music", name="Music", display_order=1)
    SchoolProgram.objects.create(school=school, code="acting", name="Acting")
    SchoolProgram.objects.create(school=school, code="voice", name="Voice")
    page = client.get(reverse("school_settings", args=[school.slug]) + "?tab=forms")
    assert list(page.context["programs_summary"]) == ["acting", program.code, "voice", "music"]


def test_session_capacity_and_query_count(catalog, django_assert_num_queries):
    school, raw, program = catalog
    raw["capacity"] = {"programs": {"art": 2000}}
    for i in range(6):
        cohort = SchoolSession.objects.create(program=program, name=str(i), code=str(i), capacity=1)
        SchoolProgram.objects.create(school=school, name=str(i), code=str(i), capacity=3)
    for status in ("New", "Waitlisted", "Archived", "Enrolled"):
        Submission.objects.create(school=school, program=program, session=cohort, status=status)
    with django_assert_num_queries(2):
        summary = get_capacity_summary(school, raw)
    assert len(summary) == 12 and "art" not in summary
    row = summary[f"session:{cohort.pk}"]
    assert (row["current"], row["max"], row["at_capacity"]) == (1, 1, True)


def test_catalog_overrides_yaml_for_prefill_and_filter(client, catalog):
    school, raw, program = catalog
    raw["program_field_key"] = "wrong"
    lead = LeadFactory(school=school, interested_in_value="art")
    assert _build_lead_prefill_data(lead, raw)["course"] == "program:art"
    raw.pop("program_field_key")
    assert client.get(reverse("school_submissions", args=[school.slug])).context["show_program_filter"]


@pytest.mark.parametrize("session_level", [False, True])
def test_capacity_override_is_for_real_moves_only(client, catalog, session_level):
    school, raw, program = catalog
    old = SchoolProgram.objects.create(school=school, code="old", name="Old", is_active=False)
    moved = Submission.objects.create(school=school, program=old, status="Enrolled", data={"course": "old"})
    url = reverse("school_submission_edit", args=[school.slug, moved.pk])
    assert b'value="program:old"' not in client.get(url).content
    assert client.post(url, {"course": "program:old", "internal_notes": "review"}).status_code == 302
    moved.refresh_from_db()
    assert moved.program == old and moved.data["course"] == "old"
    # Even a forged override cannot link to a different tenant.
    foreign = SchoolProgram.objects.create(school=SchoolFactory(), name="Other", code="other")
    other = SchoolSession.objects.create(program=foreign, name="Fall", code="fall")
    assert client.post(url, {"course": f"session:{other.pk}", "capacity_override": "1"}).status_code == 200
    moved.refresh_from_db()
    assert moved.program == old and moved.session is None
    cohort = SchoolSession.objects.create(program=program, name="June", capacity=2) if session_level else None
    for _ in range(2):
        Submission.objects.create(school=school, program=program, session=cohort, status="Enrolled")
    choice = f"session:{cohort.pk}" if cohort else "program:art"
    check = client.post(url, {"course": choice})
    assert check.context["capacity_override_pending"]
    assert check.context["capacity_conflict_current"] == 2
    moved.refresh_from_db()
    assert moved.program == old
    assert client.post(url, {"course": choice, "capacity_override": "1"}).status_code == 302
    moved.refresh_from_db()
    assert (moved.program, moved.session, moved.status) == (program, cohort, "Enrolled")


@pytest.mark.parametrize("closed", ["program", "session", "parent", "public"])
def test_closing_intake_does_not_block_staff_reassignment(client, catalog, closed):
    school, _, program = catalog
    school.unified_program_catalog = True
    school.save()
    old = SchoolProgram.objects.create(school=school, code="old", name="Old")
    item = Submission.objects.create(school=school, program=old, status="New", data={"course": "program:old"})
    url = reverse("school_submission_edit", args=[school.slug, item.pk])
    cohort = None
    if closed in ("session", "parent"):
        cohort = SchoolSession.objects.create(program=program, name="June", code="june")
    choice = f"session:{cohort.pk}" if cohort else "program:art"
    assert choice.encode() in client.get(url).content
    if closed == "session":
        cohort.is_active = False
        cohort.save()
    elif closed == "public":
        program.public_forms_enabled = False
        program.save()
    else:
        program.is_active = False
        program.save()
    # A fresh form no longer offers this choice. An editor with the form open
    # can still finish the move without triggering automatic placement.
    assert choice.encode() not in client.get(url).content
    assert client.post(url, {"course": choice}).status_code == 302
    item.refresh_from_db()
    assert (item.program, item.session, item.status) == (program, cohort, "New")
    assert item.data["course"] == choice and not mail.outbox


def test_staff_move_rejects_invalid_destinations_even_with_override(client, catalog):
    school, _, old = catalog
    item = Submission.objects.create(school=school, program=old, status="New", data={"course": "program:art"})
    url = reverse("school_submission_edit", args=[school.slug, item.pk])
    SchoolProgram.objects.create(school=SchoolFactory(), code="foreign", name="Foreign")
    deleted = SchoolProgram.objects.create(school=school, code="deleted", name="Deleted", is_deleted=True)
    cohort = SchoolSession.objects.create(program=deleted, name="June", code="june")
    for choice in ("program:missing", "program:foreign", "program:deleted", f"session:{cohort.pk}"):
        response = client.post(url, {"course": choice, "capacity_override": "1"})
        assert response.status_code == 200 and b"Choose a valid program or session." in response.content
        item.refresh_from_db()
        assert (item.program, item.session, item.data["course"]) == (old, None, "program:art")


def test_comparison_holds_mismatches_and_never_changes_data(catalog, write_config):
    school, raw, program = catalog
    raw["capacity"] = {"programs": {"art": 3}}
    raw["leads"] = {"program_field_key": "course"}

    def compare():
        write_config(raw)
        output = StringIO()
        call_command("compare_program_capacity", school=school.slug, stdout=output)
        return output.getvalue()
    with pytest.raises(CommandError, match="limit"):
        compare()
    program.refresh_from_db()
    assert program.capacity == 2
    raw["capacity"]["programs"]["art"] = 2
    pending = Submission.objects.create(school=school, data={"course": "program:art"}, status="New")
    with pytest.raises(CommandError, match="unlinked"):
        compare()
    pending.refresh_from_db()
    assert pending.program is None
    pending.program = program
    pending.save()
    assert "art | 1/2 | 0/2" in compare()
    raw["leads"]["program_field_key"] = "another_key"
    with pytest.raises(CommandError, match="field mismatch"):
        compare()
    raw["leads"]["program_field_key"] = "course"
    pending.data = {"course": "not-this-program"}
    pending.save()
    with pytest.raises(CommandError, match="mismatched"):
        compare()
    assert school.programs.count() == 1


def test_seed_preview_matches_only_known_program_codes(catalog, write_config):
    school, raw, program = catalog
    raw["form"]["sections"][0]["fields"][0]["options"] = [{"value": "art", "label": "Art"}]
    write_config(raw)
    for answer in ("art", "program:art", "session:1", "program:unknown"):
        Submission.objects.create(school=school, data={"course": answer})
    output = StringIO()
    call_command("seed_school_programs_from_yaml", school=school.slug, dry_run=True,
                 backfill_submissions=True, stdout=output)
    assert "2 matched, 2 no match" in output.getvalue()
    assert not Submission.objects.filter(school=school, program=program).exists()


def test_seed_refuses_unrelated_field_or_rebinding(catalog, write_config):
    school, raw, program = catalog
    with pytest.raises(CommandError, match="replace"):
        call_command("seed_school_programs_from_yaml", school=school.slug, field_key="other", dry_run=True)
    school.program_field_key = ""
    school.save()
    raw["form"]["sections"][0]["fields"] = [
        {"key": "payment_method", "type": "select", "options": [{"value": "cash"}]},
    ]
    write_config(raw)
    with pytest.raises(CommandError, match="determine"):
        call_command("seed_school_programs_from_yaml", school=school.slug, dry_run=True)


@pytest.mark.parametrize("role", ["viewer", "other_school"])
def test_catalog_post_requires_local_editor(client, catalog, role):
    school, _, program = catalog
    member = SchoolAdminMembershipFactory(school=school if role == "viewer" else SchoolFactory(),
                                          role="viewer" if role == "viewer" else "owner")
    client.force_login(member.user)
    response = client.post(reverse("school_program_edit", args=[school.slug, program.pk]),
                           {"name": "Changed", "capacity": "1"})
    assert response.status_code == 404
    program.refresh_from_db()
    assert program.name == "Art" and program.capacity == 2
