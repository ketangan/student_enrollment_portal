import os
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.core import mail

from core.models import Submission, SubmissionFile
from core.services.config_loader import load_school_config
from core.services.notifications import send_submission_notification_email


def _make_fake_upload(filename: str = "odometer.jpg") -> SimpleUploadedFile:
    # small but non-empty so size formatting / storage behaves
    content = b"\xff\xd8\xff" + (b"a" * 2048) + b"\xff\xd9"
    return SimpleUploadedFile(filename, content, content_type="image/jpeg")


def _attach_files_for_form(form: dict) -> dict:
    """
    Build a dict of {field_key: SimpleUploadedFile(...)} for any YAML fields of type=file.
    We attach for ALL file fields (required or optional) to exercise the path + saving behavior.
    """
    files = {}
    for section in form.get("sections", []):
        for field in section.get("fields", []):
            ftype = (field.get("type") or "").strip().lower()
            if ftype == "file":
                key = field["key"]
                files[key] = _make_fake_upload()
    return files


def _build_valid_post_data(form: dict) -> dict:
    """
    Minimal valid payload generator for YAML forms.
    We skip file types here (they go via FILES), and fill required fields with safe defaults.
    """
    data = {}

    for section in form.get("sections", []):
        for field in section.get("fields", []):
            key = field["key"]
            ftype = (field.get("type") or "text").strip().lower()
            required = bool(field.get("required", False))

            if ftype == "file":
                continue

            if not required:
                continue

            if ftype in ("text", "textarea", "tel"):
                data[key] = "Test"
            elif ftype == "email":
                data[key] = "test@example.com"
            elif ftype == "date":
                data[key] = "2010-01-01"
            elif ftype == "number":
                data[key] = "10"
            elif ftype == "checkbox":
                data[key] = "on"
            elif ftype == "select":
                opts = field.get("options") or []
                if opts:
                    data[key] = opts[0].get("value") or opts[0].get("label") or "option"
                else:
                    data[key] = "option"
            elif ftype == "multiselect":
                # Django test client supports list for multiselect
                opts = field.get("options") or []
                v = (opts[0].get("value") if opts else "mon")
                data[key] = [v]
            else:
                # fallback
                data[key] = "Test"

    return data


@pytest.mark.django_db
def test_apply_flow_creates_submission_and_redirects(client):
    # This slug must exist in configs/schools in your repo
    slug = "enrollment-request-demo"

    cfg = load_school_config(slug)
    assert cfg is not None, f"Missing config for {slug} (configs/schools/{slug}.yaml)"

    # Pre-create the school on the "starter" plan so that file uploads and
    # email notifications are enabled (they are gated behind feature flags).
    from core.models import School
    School.objects.get_or_create(
        slug=slug,
        defaults={"display_name": cfg.display_name, "plan": "starter"},
    )

    url = reverse("apply", kwargs={"school_slug": slug})

    post_data = _build_valid_post_data(cfg.form)
    file_data = _attach_files_for_form(cfg.form)

    # Put uploaded file objects directly into post_data so Django builds request.FILES
    post_data.update(file_data)

    resp = client.post(url, data=post_data, follow=False)
    assert resp.status_code in (302, 303)

    submission = Submission.objects.order_by("-id").first()
    assert submission is not None
    assert submission.school.slug == slug

    # If the YAML had any file fields, we should have SubmissionFile rows
    expected_files = len(file_data)
    actual_files = SubmissionFile.objects.filter(submission=submission).count()
    assert actual_files == expected_files


@pytest.mark.django_db
def test_submission_notification_email_includes_application_id(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    mail.outbox.clear()

    config_raw = {
        "success": {
            "notifications": {
                "submission_email": {
                    "to": "to@example.com",
                    "from_email": "no-reply@example.com",
                    "subject": "New submission: {{student_name}}",
                }
            }
        }
    }

    ok = send_submission_notification_email(
        request=None,
        config_raw=config_raw,
        school_name="Test School",
        submission_id="123",
        submission_public_id="PUB_ABC123",
        student_name="Alice Example",
        submission_data={},
    )

    assert ok is True
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert "Application ID: PUB_ABC123" in (msg.body or "")

    # HTML alternative also includes it
    assert any("PUB_ABC123" in (alt_body or "") for alt_body, _mime in getattr(msg, "alternatives", []))


# ---------------------------------------------------------------------------
# Inactive school enforcement tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_apply_view_returns_404_for_inactive_school_get(client):
    """GET to apply form should return 404 if school is inactive."""
    from core.models import School

    slug = "enrollment-request-demo"
    cfg = load_school_config(slug)
    assert cfg is not None

    # Create inactive school
    School.objects.get_or_create(
        slug=slug,
        defaults={
            "display_name": cfg.display_name,
            "plan": "starter",
            "is_active": False,  # INACTIVE
        },
    )

    url = reverse("apply", kwargs={"school_slug": slug})
    resp = client.get(url)
    assert resp.status_code == 404


@pytest.mark.django_db
def test_apply_view_returns_404_for_inactive_school_post(client):
    """POST to apply form should return 404 if school is inactive."""
    from core.models import School

    slug = "enrollment-request-demo"
    cfg = load_school_config(slug)
    assert cfg is not None

    # Create inactive school
    school = School.objects.create(
        slug=slug,
        display_name=cfg.display_name,
        plan="starter",
        is_active=False,  # INACTIVE
    )

    url = reverse("apply", kwargs={"school_slug": slug})
    post_data = _build_valid_post_data(cfg.form)

    resp = client.post(url, data=post_data, follow=False)
    assert resp.status_code == 404

    # Verify no submission was created
    from core.models import Submission
    assert not Submission.objects.filter(school=school).exists()


# ---------------------------------------------------------------------------
# Applicant confirmation email — integration tests
# ---------------------------------------------------------------------------

SINGLE_FORM_SLUG = "enrollment-request-demo"


@pytest.mark.django_db
def test_apply_flow_sends_confirmation_email_to_applicant(client, settings):
    """
    Submitting a valid single-form application sends a confirmation email
    to the applicant's email address (contact_email field).
    """
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    mail.outbox.clear()

    from core.models import School
    cfg = load_school_config(SINGLE_FORM_SLUG)
    assert cfg is not None

    School.objects.get_or_create(
        slug=SINGLE_FORM_SLUG,
        defaults={"display_name": cfg.display_name, "plan": "starter"},
    )

    url = reverse("apply", kwargs={"school_slug": SINGLE_FORM_SLUG})
    post_data = _build_valid_post_data(cfg.form)
    # Provide a real applicant email so the confirmation can be sent
    post_data["contact_email"] = "applicant@example.com"
    post_data.update(_attach_files_for_form(cfg.form))

    resp = client.post(url, data=post_data, follow=False)
    assert resp.status_code in (302, 303)

    # At least one email should go to the applicant
    applicant_emails = [m for m in mail.outbox if "applicant@example.com" in m.to]
    assert applicant_emails, "Expected a confirmation email sent to applicant@example.com"

    confirmation = applicant_emails[0]
    submission = Submission.objects.order_by("-id").first()
    assert submission is not None
    assert submission.public_id in confirmation.body


@pytest.mark.django_db
def test_apply_flow_no_confirmation_email_when_feature_disabled(client, settings):
    """
    Schools with email_notifications_enabled=False must not receive any emails.
    Uses a per-school override to explicitly disable the feature.
    """
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    mail.outbox.clear()

    from core.models import School
    cfg = load_school_config(SINGLE_FORM_SLUG)
    assert cfg is not None

    School.objects.filter(slug=SINGLE_FORM_SLUG).delete()
    School.objects.create(
        slug=SINGLE_FORM_SLUG,
        display_name=cfg.display_name,
        plan="trial",
        feature_flags={"email_notifications_enabled": False},  # explicitly disabled
    )

    url = reverse("apply", kwargs={"school_slug": SINGLE_FORM_SLUG})
    post_data = _build_valid_post_data(cfg.form)
    post_data["contact_email"] = "applicant@example.com"
    post_data.update(_attach_files_for_form(cfg.form))

    resp = client.post(url, data=post_data, follow=False)
    assert resp.status_code in (302, 303)

    assert mail.outbox == [], "No emails should be sent when email_notifications_enabled=False"


@pytest.mark.django_db
def test_apply_flow_confirmation_sent_only_on_final_multiform_step(client, settings, multi_step_slug):
    """
    For multi-form schools, send_applicant_confirmation_email must be called
    only after the LAST step, not on intermediate steps.
    """
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

    from core.models import School
    slug = multi_step_slug
    cfg = load_school_config(slug)
    assert cfg is not None

    School.objects.filter(slug=slug).delete()
    School.objects.create(
        slug=slug,
        display_name=cfg.display_name,
        plan="pro",
        automatic_email_preferences={"application_reply": True},
    )

    from core.services.config_loader import get_forms
    forms = get_forms(cfg)
    form_keys = list(forms.keys())
    assert len(form_keys) > 1, "the multi-step school should have multiple steps"

    target = "core.views_public.send_applicant_confirmation_email"
    with mock.patch(target) as mock_confirm:
        mock_confirm.return_value = True

        # Submit all steps except the last
        for form_key in form_keys[:-1]:
            form_cfg = forms[form_key]["form"]
            post_data = _build_valid_post_data(form_cfg)
            url = reverse("apply_form", kwargs={"school_slug": slug, "form_key": form_key})
            resp = client.post(url, data=post_data, follow=False)
            assert resp.status_code in (302, 303), f"Step {form_key} failed"

        # Confirmation must NOT have been called yet
        mock_confirm.assert_not_called()

        # Submit the final step
        last_key = form_keys[-1]
        form_cfg = forms[last_key]["form"]
        post_data = _build_valid_post_data(form_cfg)
        url = reverse("apply_form", kwargs={"school_slug": slug, "form_key": last_key})
        resp = client.post(url, data=post_data, follow=False)
        assert resp.status_code in (302, 303), "Final step failed"

        # Now confirmation should have been called exactly once
        mock_confirm.assert_called_once()
