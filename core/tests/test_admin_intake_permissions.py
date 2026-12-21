"""School workspace roles must also apply to existing Admin bookmarks."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import LEAD_STATUS_CONTACTED, Lead, School, Submission
from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory, SubmissionFactory

pytestmark = pytest.mark.django_db
QUICK_ADD = {"name": "Pat", "email": "pat@example.test", "source": "phone"}


def admin_url(action, obj=None):
    return reverse(f"admin:core_{action}", args=[obj.pk] if obj else [])


def action_payload(action, obj):
    return {"action": action, "_selected_action": str(obj.pk), "index": "0"}


@pytest.mark.parametrize("reason", ["viewer", "expired"])
def test_read_only_admin_pages_and_direct_posts(client, reason):
    school = SchoolFactory(
        plan="trial" if reason == "expired" else "growth",
        trial_started_at=timezone.now() - timedelta(days=100),
        feature_flags={"leads_enabled": True, "ai_summary_enabled": True},
    )
    member = SchoolAdminMembershipFactory(school=school, role="viewer" if reason == "viewer" else "owner")
    # The first active membership scopes Admin. A stronger second role must not grant writes here.
    SchoolAdminMembershipFactory(user=member.user, role="owner")
    client.force_login(member.user)
    lead = LeadFactory(school=school)
    sub = SubmissionFactory(school=school, ai_summary={"summary": "Existing summary"})
    leads = admin_url("lead_changelist")
    detail = admin_url("lead_change", lead)
    application = admin_url("submission_change", sub)
    conversions = admin_url("lead_convert_to_submission", lead)
    quick_add = admin_url("lead_quick_add")
    generate = admin_url("submission_generate_summary", sub)

    listing = client.get(leads)
    assert listing.status_code == 200
    assert listing.context["cl"].formset is None
    assert b'name="form-0-status"' not in listing.content
    assert not listing.context["action_form"]
    assert quick_add not in listing.content.decode()
    inquiry = client.get(detail)
    assert inquiry.status_code == 200 and not inquiry.context["has_change_permission"]
    assert conversions not in inquiry.content.decode()
    record = client.get(application)
    assert record.status_code == 200 and not record.context["has_change_permission"]
    assert b"Existing summary" in record.content
    assert generate not in record.content.decode()

    before = Lead.objects.values().get(pk=lead.pk), Submission.objects.values().get(pk=sub.pk)
    assert client.post(detail, {"status": LEAD_STATUS_CONTACTED}).status_code == 403
    assert client.post(application, {"status": "Archived"}).status_code == 403
    with patch("core.admin.submissions.generate_ai_summary") as provider:
        assert client.post(generate).status_code == 403
        provider.assert_not_called()
    expected = 302 if reason == "expired" else 403
    assert client.post(quick_add, QUICK_ADD).status_code == expected
    assert client.post(conversions).status_code == expected
    # Django can redisplay a list when an unavailable action is posted.
    client.post(leads, action_payload("action_mark_contacted", lead))
    save = client.post(leads, {"_save": "Save", "form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1",
                               "form-0-id": lead.pk, "form-0-status": LEAD_STATUS_CONTACTED})
    assert save.status_code == 403
    exported = client.post(admin_url("submission_changelist"), action_payload("export_csv", sub))
    assert "text/csv" not in exported["Content-Type"]
    assert Lead.objects.filter(school=school).values().get() == before[0]
    assert Submission.objects.filter(school=school).values().get() == before[1]


def test_overdue_school_keeps_site_wide_admin_restriction(client):
    school = SchoolFactory(plan="growth", payment_grace_ends_at=timezone.now() - timedelta(days=1))
    client.force_login(SchoolAdminMembershipFactory(school=school).user)
    lead = LeadFactory(school=school)
    response = client.post(admin_url("lead_convert_to_submission", lead))
    assert response.status_code == 302 and response.url.startswith(reverse("admin:login"))
    assert not Submission.objects.filter(school=school).exists()


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_old_demo_dates_do_not_override_intake_role(client, role):
    school = SchoolFactory(plan="trial", is_demo=True,
                           feature_flags={"leads_enabled": True, "csv_export_enabled": True})
    # Simulate older stored dates, bypassing normalization on save.
    School.objects.filter(pk=school.pk).update(
        trial_started_at=timezone.now() - timedelta(days=100),
        trial_end_date=timezone.localdate() - timedelta(days=30),
    )
    client.force_login(SchoolAdminMembershipFactory(school=school, role=role).user)
    sub = SubmissionFactory(school=school)
    allowed = role == "editor"
    assert client.get(admin_url("submission_change", sub)).context["has_change_permission"] is allowed
    export = client.post(admin_url("submission_changelist"), action_payload("export_csv", sub))
    assert export["Content-Type"].startswith("text/csv") is allowed
    add = client.post(admin_url("lead_quick_add"), QUICK_ADD)
    assert add.status_code == (302 if allowed else 403)
    assert Lead.objects.filter(school=school).exists() is allowed


@pytest.mark.parametrize("role", ["editor", "owner"])
def test_intake_actions_scoped_to_editors_school(client, role):
    school = SchoolFactory(plan="growth")
    member = SchoolAdminMembershipFactory(school=school, role=role)
    client.force_login(member.user)
    lead = LeadFactory(school=school)
    other = LeadFactory()
    sub = SubmissionFactory(school=school)
    leads = admin_url("lead_changelist")
    assert admin_url("lead_quick_add") in client.get(leads).content.decode()
    assert b"Convert to Submission" in client.get(admin_url("lead_change", lead)).content
    assert client.get(admin_url("submission_change", sub)).context["has_change_permission"]
    payload = action_payload("action_mark_contacted", lead)
    payload["_selected_action"] = [lead.pk, other.pk]
    assert client.post(leads, payload).status_code == 302
    lead.refresh_from_db()
    other.refresh_from_db()
    assert lead.status == LEAD_STATUS_CONTACTED and other.status != LEAD_STATUS_CONTACTED
    exported = client.post(admin_url("submission_changelist"), action_payload("export_csv", sub))
    assert exported["Content-Type"].startswith("text/csv")

    member.role = "viewer"
    member.save(update_fields=["role"])
    assert client.post(admin_url("lead_convert_to_submission", lead)).status_code == 403
    member.is_active = False
    member.save(update_fields=["is_active"])
    assert client.post(admin_url("lead_quick_add"), QUICK_ADD).status_code == 403


def test_read_only_application_and_converted_link(client):
    school = SchoolFactory(plan="growth", slug="enrollment-request-demo")
    member = SchoolAdminMembershipFactory(school=school, role="viewer")
    client.force_login(member.user)
    sub = SubmissionFactory(school=school, data={"first_name": "Alex", "contact_email": "alex@example.test"})
    lead = LeadFactory(school=school, converted_submission=sub)
    url = admin_url("submission_change", sub)
    assert url in client.get(admin_url("lead_change", lead)).content.decode()
    page = client.get(url)
    assert b"Enrollment Form" in page.content
    assert b'name="dyn__' not in page.content
    assert b"Edit the submission fields" not in page.content
    member.role = "editor"
    member.save(update_fields=["role"])
    assert b'name="dyn__' in client.get(url).content


def test_admin_quick_add_respects_host_scope(client, settings):
    settings.APP_BASE_URL = "https://production.example.test"
    settings.DEMO_BASE_URL = "https://testserver"
    school = SchoolFactory(plan="growth", is_demo=False)
    client.force_login(SchoolAdminMembershipFactory(school=school, role="editor").user)
    response = client.post(admin_url("lead_quick_add"), QUICK_ADD)
    assert response.status_code == 403
    assert not Lead.objects.filter(school=school).exists()
