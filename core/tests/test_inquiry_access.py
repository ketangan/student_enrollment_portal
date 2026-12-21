"""School-scoped inquiry lifecycle, including alternate consumers of lead data."""
import csv
from copy import deepcopy
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
from django.core import mail
from django.db import transaction
from django.urls import reverse

from core.models import BroadcastMessage, BroadcastRecipient, Lead, School
from core.services.lead_conversion import try_convert_lead
from core.services.config_loader import load_school_config
from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory, SubmissionFactory
from core.views_public import _send_lead_notifications_async

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def inline_worker():
    # The worker shares the test transaction here, not its own thread connection.
    with patch("core.views_public.close_old_connections"):
        yield


@pytest.fixture
def school(client):
    school = SchoolFactory(plan="pro", feature_flags={
        "leads_enabled": False, "broadcast_enabled": True, "student_tags_enabled": True,
    })
    client.force_login(SchoolAdminMembershipFactory(school=school).user)
    return school


def test_pipeline_endpoints(client, school):
    lead = LeadFactory(school=school)
    before = Lead.objects.filter(pk=lead.pk).values().get()
    for name in ("school_leads", "school_lead_export", "school_lead_create"):
        assert client.get(reverse(name, args=[school.slug])).status_code == 403
    assert client.get(reverse("school_lead_detail", args=[school.slug, lead.pk])).status_code == 403
    for action in ("status_update", "inline_status", "start_enrollment", "update",
                   "schedule_tour", "mark_contacted", "send_message", "resend_resume_link",
                   "bulk_status_update", "bulk_mark_contacted", "bulk_follow_up", "bulk_clear_follow_up", "create"):
        args = [school.slug] if action.startswith("bulk") or action == "create" else [school.slug, lead.pk]
        response = client.post(reverse("school_lead_" + action, args=args),
                               {"new_status": "contacted", "ids": lead.pk, "email": lead.email})
        assert response.status_code == 403, action
    url = reverse("admin:core_lead_convert_to_submission", args=[lead.pk])
    assert client.post(url).status_code == 403
    assert Lead.objects.filter(pk=lead.pk).values().get() == before
    assert not mail.outbox


def test_submission_does_not_disclose_or_convert(client, school):
    sub = SubmissionFactory(school=school)
    lead = LeadFactory(school=school, name="Hidden Inquiry")
    assert try_convert_lead(school=school, lead=lead, submission=sub, config_raw={}) is None
    lead.converted_submission = sub
    lead.save()
    url = reverse("school_submission_detail", args=[school.slug, sub.pk])
    assert b"Hidden Inquiry" not in client.get(url).content
    export = reverse("school_submission_export", args=[school.slug])
    row = next(csv.DictReader(client.get(export).content.decode("utf-8-sig").splitlines()))
    assert row["Linked Lead ID"] == ""
    school.feature_flags = {}
    school.save()
    assert b"Hidden Inquiry" in client.get(url).content
    assert client.get(reverse("school_lead_detail", args=[school.slug, LeadFactory().pk])).status_code == 404


def test_broadcast_history_and_cached_preview(client, school):
    lead = LeadFactory(school=school, email="hidden@example.invalid")
    message = BroadcastMessage.objects.create(school=school, subject="Hidden history", body="Text")
    # A past resend may contain a lead even though include_leads is false.
    BroadcastRecipient.objects.create(broadcast=message, source="lead", email=lead.email)

    def url(name, *args):
        return reverse("school_broadcast" + name, args=[school.slug, *args])

    session = client.session
    session["broadcast_draft"] = {"school_id": school.pk, "include_leads": True}
    session.save()
    with patch("core.views_broadcast.send_admin_message") as send:
        assert client.post(url("_preview")).status_code == 302
        send.assert_not_called()
    assert "broadcast_draft" not in client.session
    assert b"Hidden history" not in client.get(url("")).content
    assert client.get(url("_detail", message.pk)).status_code == 404
    assert client.post(url("_audience"), {"resend_id": message.pk}).status_code == 404
    assert client.post(url("_audience"), {"include_leads": "1"}).status_code == 400
    assert client.get(url("_contacts"), {"q": "hidden"}).json()["contacts"] == []
    assert client.post(url("_audience"), {"include_submissions": "1"}).status_code == 200


@pytest.mark.parametrize("at_capture,at_delivery,confirm,staff", [
    (False, False, True, False), (False, True, True, False), (True, False, True, False),
    (False, False, False, False), (True, True, True, True),
])
def test_delivery_rechecks_access(at_capture, at_delivery, confirm, staff):
    school = SchoolFactory(plan="pro", feature_flags={"leads_enabled": at_capture},
                           automatic_email_preferences={"inquiry_alert": True, "inquiry_reply": confirm},
                           leads_notify_to_emails="office@example.invalid")
    lead = LeadFactory(school=school, email="family@example.invalid")
    School.objects.filter(pk=school.pk).update(feature_flags={"leads_enabled": at_delivery})
    _send_lead_notifications_async(school, lead, {}, {"confirmation_enabled": confirm}, "Test")
    recipients = [m.to[0] for m in mail.outbox]
    assert recipients == (["office@example.invalid"] if staff else []) + ([lead.email] if confirm else [])


def test_captured_inquiry_cannot_replay_after_email_restore(mailoutbox):
    from django.utils import timezone
    school = SchoolFactory(plan="pro", leads_notify_to_emails="staff@example.invalid",
                           automatic_email_preferences={"inquiry_alert": True, "inquiry_reply": True})
    lead = LeadFactory(school=school, email="family@example.invalid")
    original = School.objects.get(pk=school.pk)
    captured = timezone.now()
    school.feature_flags = {"email_notifications_enabled": False}
    school.save(update_fields=["feature_flags"])
    school.feature_flags = {}
    school.save(update_fields=["feature_flags"])
    original.save()
    _send_lead_notifications_async(original, lead, {}, {"confirmation_enabled": True}, "Test", captured)
    assert not mailoutbox
    _send_lead_notifications_async(original, lead, {}, {"confirmation_enabled": True}, "Test", timezone.now())
    assert len(mailoutbox) == 2


def test_rolled_back_inquiry_never_starts_delivery(client, django_capture_on_commit_callbacks):
    school = SchoolFactory(slug="enrollment-request-demo", plan="pro")
    with patch("core.views_public.threading.Thread") as thread:
        with django_capture_on_commit_callbacks(execute=True), transaction.atomic():
            client.post(reverse("school_lead_form", args=[school.slug]),
                        {"name": "Test Inquiry", "email": "family@example.invalid"})
            assert Lead.objects.filter(school=school).exists()
            transaction.set_rollback(True)
        thread.assert_not_called()
    assert not Lead.objects.filter(school=school).exists()


def test_copied_interest_link_and_configured_form(client, django_capture_on_commit_callbacks, mailoutbox):
    school = SchoolFactory(slug="enrollment-request-demo", plan="pro", feature_flags={"leads_enabled": True},
                           automatic_email_preferences={"inquiry_reply": True, "inquiry_alert": True},
                           leads_notify_to_emails="office@example.invalid")
    client.force_login(SchoolAdminMembershipFactory(school=school).user)
    page = client.get(reverse("school_leads", args=[school.slug]))
    assert b"copy-lead-form-btn" in page.content
    copied = urlsplit(page.context["lead_capture_url"]).path
    assert copied == reverse("lead_capture", args=[school.slug])
    client.logout()

    email = "family@example.invalid"
    with patch("core.views_public.threading.Thread") as worker:
        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(copied, {"name": "First", "email": email})
        assert response.url == reverse("lead_capture_success", args=[school.slug])
        first = Lead.objects.get(school=school)
        worker.assert_not_called()
        assert not mailoutbox

        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(reverse("school_lead_form", args=[school.slug]) + "?embed=1",
                                   {"name": "Second", "email": email})
        assert response.status_code == 200
        worker.return_value.start.assert_called_once_with()
    first.refresh_from_db()
    assert first.name == "First"
    second = Lead.objects.filter(school=school).exclude(pk=first.pk).get()
    assert second.name == "Second"
    assert worker.call_args.kwargs["args"][1] == second
    _send_lead_notifications_async(*worker.call_args.kwargs["args"])
    assert sorted(m.to for m in mailoutbox) == [[email], ["office@example.invalid"]]


def test_saved_interest_link_respects_pipeline_pause(client, django_capture_on_commit_callbacks, mailoutbox):
    school = SchoolFactory(slug="enrollment-request-demo", plan="pro", feature_flags={"leads_enabled": False},
                           automatic_email_preferences={"inquiry_reply": True, "inquiry_alert": True})
    url = reverse("lead_capture", args=[school.slug])
    with patch("core.views_public.threading.Thread") as worker, django_capture_on_commit_callbacks(execute=True):
        assert client.get(url).status_code == 404
        assert client.post(url, {"name": "Test", "email": "family@example.invalid"}).status_code == 404
    worker.assert_not_called()
    assert not Lead.objects.filter(school=school).exists()
    assert not mailoutbox


def test_published_embed_and_restoration(client, django_capture_on_commit_callbacks):
    school = SchoolFactory(slug="enrollment-request-demo", plan="pro", feature_flags={"leads_enabled": False})
    LeadFactory()
    url = reverse("school_lead_form", args=[school.slug]) + "?embed=1"
    with patch("core.views_public.threading.Thread") as thread:
        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(url, {"name": "Test Inquiry", "email": "family@example.invalid"})
            thread.assert_not_called()
        thread.return_value.start.assert_called_once_with()
    receipt = load_school_config(school.slug).raw["leads"]["success_message"]
    assert response.context["success_message"] == receipt
    _send_lead_notifications_async(*thread.call_args.kwargs["args"])
    assert [m.to for m in mail.outbox] == [["family@example.invalid"]]
    assert receipt in mail.outbox[0].body
    lead = Lead.objects.get(school=school)
    client.force_login(SchoolAdminMembershipFactory(school=school).user)
    dashboard = client.get(reverse("school_dashboard", args=[school.slug]))
    assert dashboard.context["restricted_inquiries"] == 1
    assert lead.email.encode() not in dashboard.content
    school.feature_flags = {}
    school.save()
    assert lead.email.encode() in client.get(reverse("school_lead_detail", args=[school.slug, lead.pk])).content
    assert len(mail.outbox) == 1


def test_restricted_staff_and_existing_webhook(client, school):
    from core.services.lead_intake import ensure_lead_webhook_token

    token = ensure_lead_webhook_token(school)
    response = client.post(f"/webhooks/leads/{school.slug}/{token}/",
                           {"name": "Test Webhook", "email": "webhook@example.invalid"})
    assert response.status_code == 200
    lead = Lead.objects.get(school=school)
    assert not mail.outbox
    client.force_login(SchoolAdminMembershipFactory(school=school, role="viewer").user)
    dashboard = client.get(reverse("school_dashboard", args=[school.slug]))
    assert b"Review plan" not in dashboard.content
    assert lead.email.encode() not in dashboard.content
    assert client.get(reverse("school_lead_detail", args=[school.slug, lead.pk])).status_code == 403
    school.feature_flags = {}
    school.save()
    assert client.post(reverse("school_lead_mark_contacted", args=[school.slug, lead.pk])).status_code in (403, 404)


@pytest.mark.parametrize("empty_section", [False, True])
def test_unconfigured_fallback_is_not_published(client, school, empty_section):
    config = deepcopy(load_school_config("enrollment-request-demo"))
    config.raw.pop("leads")
    if empty_section:
        config.raw["leads"] = {}
    with patch("core.views_public.load_school_config", return_value=config):
        assert client.get(reverse("school_lead_form", args=[school.slug])).status_code == 404
