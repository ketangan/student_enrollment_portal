"""Application availability is independent of existing enrollment records."""
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import DraftSubmission, Submission
from core.services.config_loader import SchoolConfig
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory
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
    monkeypatch.setattr("core.views_school_submissions._safe_load_school_config", lambda slug: config)
    return school, config.raw


@pytest.mark.parametrize("schema", [
    {}, {"form": {}}, {"form": {"sections": []}}, {"form": {"sections": [{"fields": []}]}},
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
