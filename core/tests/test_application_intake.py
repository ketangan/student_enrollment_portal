"""Application availability is independent of existing enrollment records."""
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import DraftSubmission, SchoolProgram, SchoolSession, Submission
from core.services.config_loader import SchoolConfig
from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory, SubmissionFactory
from scheduling.models import SchedulingProfile

pytestmark = pytest.mark.django_db


def step(key, kind="text"):
    return {"form": {"sections": [{"fields": [
        {"key": key, "type": kind, "label": "Test", "required": True}
    ]}]}}


@pytest.fixture
def intake(monkeypatch):
    school = SchoolFactory(plan="pro", program_field_key="", feature_flags={
        "multi_form_enabled": True, "waiver_enabled": False, "save_resume_enabled": True,
    })
    SchedulingProfile.objects.create(school=school, enabled=True, capabilities=["workshops", "reservations"])
    config = SchoolConfig({"school": {"slug": school.slug, "display_name": school.display_name}})
    monkeypatch.setattr("core.views_public.load_school_config", lambda slug: config)
    monkeypatch.setattr("core.views_school_common.load_school_config", lambda slug: config)
    monkeypatch.setattr("core.services.config_loader.load_school_config", lambda slug: config)
    monkeypatch.setattr("scheduling.school_navigation.load_school_config", lambda slug: config)
    monkeypatch.setattr("core.views_school_submissions._safe_load_school_config", lambda slug: config)
    return school, config.raw


@pytest.mark.parametrize("prior", [False, True])
def test_closed_intake_blocks_lead_writers_without_touching_history(client, intake, monkeypatch, prior):
    school, raw = intake
    school.feature_flags.update(leads_enabled=True, email_notifications_enabled=True)
    school.save()
    client.force_login(SchoolAdminMembershipFactory(school=school).user)
    lead = LeadFactory(school=school)
    saved = SubmissionFactory(school=school)
    if prior:
        DraftSubmission.objects.create(school=school, lead=lead, data={"name": "Family"},
            payment_quote={"amount": 25}, payment_intent_id="pi_test_pending", token_expires_at=timezone.now())
    drafts = DraftSubmission.objects.filter(school=school)
    before = list(drafts.values())
    send = Mock()
    monkeypatch.setattr("core.views_school_leads.send_resume_link_email", send)
    detail = reverse("school_lead_detail", args=[school.slug, lead.pk])
    response = client.get(detail)
    assert response.status_code == 200 and b"Start Enrollment" not in response.content
    for route in ("school_lead_start_enrollment", "school_lead_resend_resume_link"):
        response = client.post(reverse(route, args=[school.slug, lead.pk]))
        assert response.url == detail
    if prior:
        assert b"This link has expired" in client.get(detail).content
    send.assert_not_called()
    assert list(drafts.values()) == before
    if prior:
        response = client.get(reverse("apply_resume", args=[school.slug, drafts.get().token]))
        assert response.status_code == 200 and b"Start a new application" not in response.content
    lead.converted_submission = saved
    lead.save()
    history = reverse("school_submission_detail", args=[school.slug, saved.pk])
    assert history.encode() in client.get(detail).content
    assert client.get(history).status_code == 200


@pytest.mark.parametrize("payment", [False, True])
def test_existing_lead_can_resume_between_seasons_without_draft_changes(client, intake, monkeypatch, payment):
    school, raw = intake
    school.feature_flags.update(leads_enabled=True, email_notifications_enabled=True)
    school.program_field_key = "program"
    school.save()
    client.force_login(SchoolAdminMembershipFactory(school=school).user)
    lead = LeadFactory(school=school)
    if not payment:
        raw.update(step("name"))
    draft = DraftSubmission.objects.create(
        school=school, lead=lead, data={"name": "Family"}, email=lead.email,
        payment_quote={"amount_cents": 2500} if payment else {},
        payment_intent_id="pi_test_pending" if payment else None,
    )
    before = DraftSubmission.objects.values().get()
    send = Mock(return_value=True)
    provider = Mock(side_effect=AssertionError("Resume must not create a payment"))
    monkeypatch.setattr("core.views_school_leads.send_resume_link_email", send)
    monkeypatch.setattr("core.views_public.create_application_fee_intent", provider)
    args = [school.slug, lead.pk]
    link = reverse("apply_resume", args=[school.slug, draft.token])
    detail = client.get(reverse("school_lead_detail", args=args))
    assert link.encode() in detail.content and b"Resume application" in detail.content
    assert client.post(reverse("school_lead_start_enrollment", args=args)).url == link
    assert client.post(reverse("school_lead_resend_resume_link", args=args)).status_code == 302
    send.assert_called_once()
    assert send.call_args.kwargs["draft"] == draft
    response = client.get(link, follow=True)
    assert response.status_code == 200
    if payment:
        assert reverse("apply_payment", args=[school.slug, draft.token]).encode() in response.content
    else:
        assert b"Family" in response.content
    provider.assert_not_called()
    assert DraftSubmission.objects.values().get() == before


def test_viewer_never_prepares_application_link(client, intake):
    school, raw = intake
    raw.update(step("name"))
    school.feature_flags.update(leads_enabled=True)
    school.save()
    client.force_login(SchoolAdminMembershipFactory(school=school, role="viewer").user)
    lead = LeadFactory(school=school)
    assert client.get(reverse("school_lead_detail", args=[school.slug, lead.pk])).status_code == 200
    assert not DraftSubmission.objects.exists()


def test_program_steps_and_session_publication_control_new_links(client, intake, mailoutbox):
    school, raw = intake
    school.program_field_key = "program"
    school.save()
    raw["forms"] = {"first": step("name"), "second": step("program")}
    program = SchoolProgram.objects.create(school=school, name="Class", code="class", form_keys=["first"])
    path = reverse("apply_form", args=[school.slug, "first"])
    success = reverse("lead_capture_success", args=[school.slug])
    assert b"Apply now" not in client.get(success).content
    for response in (client.get(path + "?embed=1"), client.post(path, {"_action": "save_draft", "name": "Name"})):
        assert response.status_code == 200 and b"No programs are currently available" in response.content
        assert b'<form method="post"' not in response.content
    program.form_keys = []
    program.save()
    session = SchoolSession.objects.create(program=program, name="Fall", is_active=False)
    assert b"Apply now" not in client.get(success).content
    assert b"No programs are currently available" in client.post(path, {"name": "Name"}).content
    assert not DraftSubmission.objects.exists() and not mailoutbox
    session.is_active = True
    session.save()
    assert b"Apply now" in client.get(success).content
    assert client.post(path, {"_action": "save_draft", "name": "Name"}).status_code == 302
    assert DraftSubmission.objects.filter(school=school).count() == 1


def test_invalid_application_definition_does_not_block_booking_pages(client, intake):
    school, raw = intake
    raw.update(form={"sections": [{"fields": [None]}]}, scheduling={"navigation": {
        "layout": "school", "simplified": True, "features": ["workshops"]}})
    for route in ("scheduling:school_public", "scheduling:school_classes"):
        page = client.get(reverse(route, args=[school.slug]))
        assert page.status_code == 200
        assert reverse("apply", args=[school.slug]).encode() not in page.content
        assert reverse("scheduling:school_classes", args=[school.slug]).encode() in page.content


def test_payment_access_expiry_blocks_public_requests_before_intake(client, intake, mailoutbox):
    school, raw = intake
    raw.update(step("name"))
    school.payment_grace_ends_at = timezone.now()
    school.save(update_fields=["payment_grace_ends_at"])
    url = reverse("apply", args=[school.slug])
    assert client.get(url).status_code == 403
    assert client.post(url, {"name": "Not accepted"}).status_code == 403
    assert not Submission.objects.exists() and not mailoutbox


@pytest.mark.parametrize("definition,multi,available", [
    ({}, True, False),
    ({"form": {"sections": []}}, True, False),
    (step("consent", "waiver"), True, False),
    (step("name"), False, True),
    ({"forms": {"waiver": step("consent", "waiver"), "next": step("name")}}, True, True),
    ({"forms": {"waiver": step("consent", "waiver"), "next": step("name")}}, False, False),
])
def test_booking_school_links_match_public_entry(client, intake, definition, multi, available, mailoutbox):
    school, raw = intake
    raw.update(definition, scheduling={"navigation": {
        "layout": "school", "simplified": True, "features": ["workshops"]}})
    school.feature_flags["multi_form_enabled"] = multi
    school.save(update_fields=["feature_flags"])
    application = reverse("apply", args=[school.slug])
    classes = reverse("scheduling:school_classes", args=[school.slug])
    for page in (reverse("scheduling:school_public", args=[school.slug]), classes):
        response = client.get(page)
        assert response.status_code == 200
        assert classes.encode() in response.content
        assert (application.encode() in response.content) is available
    assert client.get(application, follow=True).status_code == (200 if available else 404)
    assert not DraftSubmission.objects.exists() and not Submission.objects.exists() and not mailoutbox


@pytest.mark.parametrize("schema", [
    {}, {"form": {}}, {"form": {"sections": []}}, {"form": {"sections": [{"fields": []}]}},
    {"form": {"sections": [{"fields": [None]}]}}, {"form": {"sections": ["bad"]}},
    {"forms": {"one": step("name"), "two": {"form": {"sections": [{"fields": "bad"}]}}}},
    {"forms": {"one": {"form": {}}, "two": {"form": {"sections": []}}}},
    step("consent", "waiver"),
])
@pytest.mark.parametrize("entry", ["apply", "embedded", "named"])
def test_unavailable_intake_has_no_side_effects(client, intake, mailoutbox, schema, entry):
    school, raw = intake
    raw.update(schema, application_fee={"enabled": True, "amount": 25})
    url = reverse("apply", args=[school.slug])
    if entry == "named":
        url = reverse("apply_form", args=[school.slug, "one"])
    elif entry == "embedded":
        url += "?embed=1"
    assert client.get(url).status_code == 404
    for payload in ({}, {"_action": "save_draft"}, {"name": "Ignored"}):
        assert client.post(url, payload).status_code == 404
    assert not Submission.objects.filter(school=school).exists()
    assert not DraftSubmission.objects.filter(school=school).exists()
    assert not mailoutbox


def test_staff_cannot_create_without_fields_but_keeps_history(client, intake):
    school, raw = intake
    user = SchoolAdminMembershipFactory(school=school, role="editor").user
    client.force_login(user)
    prior = Submission.objects.create(school=school, data={"name": "Existing"})
    create = reverse("school_submission_create", args=[school.slug])
    assert client.get(create).status_code == 404
    assert client.post(create, {}).status_code == 404
    raw.update(step("document", "file"))  # Staff entry does not collect uploads.
    assert client.post(create, {}).status_code == 404
    assert client.get(reverse("school_submission_detail", args=[school.slug, prior.pk])).status_code == 200
    assert Submission.objects.get(school=school).data == prior.data


def test_staff_can_select_a_usable_form_after_an_upload_only_form(client, intake):
    school, raw = intake
    raw["forms"] = {"upload": step("document", "file"), "contact": step("name")}
    client.force_login(SchoolAdminMembershipFactory(school=school, role="editor").user)
    create = reverse("school_submission_create", args=[school.slug])
    assert client.get(create).context["form_key"] == "contact"
    assert client.post(create, {"_form_key": "upload"}).status_code == 404
    assert client.post(create, {"_form_key": "contact", "name": "Example"}).status_code == 302
    assert Submission.objects.get(school=school).form_key == "contact"


@pytest.mark.parametrize("multi", [True, False])
@pytest.mark.parametrize("fee", [True, False])
def test_optional_answers_remain_optional(client, intake, settings, multi, fee):
    school, raw = intake
    settings.IS_PROD = False
    settings.DEV_SKIP_PAYMENT = True
    raw["application_fee"] = {"enabled": fee, "amount": 25}
    contact = step("name")
    contact["form"]["sections"][0]["fields"][0]["required"] = False
    if multi:
        raw["forms"] = {"contact": contact, "finish": step("terms", "waiver")}
        finish = reverse("apply_form", args=[school.slug, "finish"])
        assert client.post(reverse("apply_form", args=[school.slug, "contact"])).url == finish
        result = client.post(finish)
    else:
        raw.update(contact)
        result = client.post(reverse("apply", args=[school.slug]))
    if fee:
        draft = DraftSubmission.objects.get(school=school)
        args = [school.slug, draft.token]
        assert result.url == reverse("apply_payment", args=args)
        assert client.get(result.url).status_code == 200
        assert client.post(reverse("apply_payment_bypass", args=args)).status_code == 302
    assert Submission.objects.get(school=school).data == {"name": ""}


@pytest.mark.parametrize("fee", [True, False])
def test_multi_keeps_last_step_and_saved_answers(client, intake, fee):
    school, raw = intake
    raw["application_fee"] = {"enabled": fee, "amount": 25, "waived_for_forms": ["contact"]}
    raw["forms"] = {"intro": step("waiver", "waiver"), "contact": step("name"),
                    "finish": step("terms", "waiver")}
    contact = reverse("apply_form", args=[school.slug, "contact"])
    finish = reverse("apply_form", args=[school.slug, "finish"])
    assert client.get(reverse("apply", args=[school.slug])).url == contact
    assert client.post(finish, {"_action": "save_draft"}).url == contact
    assert not DraftSubmission.objects.filter(school=school).exists()
    assert client.post(contact, {"name": "Synthetic"}).url == finish
    result = client.post(finish)
    assert result.status_code == 302
    if fee:
        draft = DraftSubmission.objects.get(school=school)
        assert result.url == reverse("apply_payment", args=[school.slug, draft.token])
        assert draft.data == {"name": "Synthetic"} and draft.last_form_key == "finish"
        assert not Submission.objects.filter(school=school).exists()
    else:
        assert Submission.objects.get(school=school).data == {"name": "Synthetic"}


def test_issued_link_and_saved_draft_survive_form_absence(client, intake):
    school, raw = intake
    draft = DraftSubmission.objects.create(school=school, data={"name": "Saved"})
    resume = reverse("apply_resume", args=[school.slug, draft.token])
    assert client.get(resume).status_code == 302
    assert client.post(reverse("apply", args=[school.slug]), {}).status_code == 404
    draft.refresh_from_db()
    assert draft.data == {"name": "Saved"} and not draft.is_submitted()
    raw.update(step("name"))
    assert client.get(resume, follow=True).status_code == 200
    assert client.post(reverse("apply", args=[school.slug]), {"name": "Saved"}).status_code == 302
    assert Submission.objects.get(school=school).data == draft.data
    assert client.get(resume).status_code == 200


@pytest.mark.parametrize("fee", [False, True])
def test_empty_legacy_draft_cannot_start_payment_or_finalize(client, intake, settings, monkeypatch, fee):
    school, raw = intake
    settings.IS_PROD = False
    settings.DEV_SKIP_PAYMENT = True
    raw["application_fee"] = {"enabled": fee, "amount": 25}
    draft = DraftSubmission.objects.create(school=school, data={})
    create = Mock()
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    args = [school.slug, draft.token]
    assert client.get(reverse("apply_payment", args=args)).status_code == 404
    assert client.post(reverse("apply_payment_bypass", args=args)).status_code == 404
    create.assert_not_called()
    draft.refresh_from_db()
    assert not draft.is_submitted() and not draft.payment_quote
    assert not Submission.objects.filter(school=school).exists()
    draft.submitted_at = timezone.now()
    draft.save()
    assert client.get(reverse("apply_payment", args=[school.slug, draft.token])).status_code == 302
