"""Ops history must work with old evidence, without changing that evidence."""
import pytest
from django.urls import reverse

from core.models import AdminAuditLog, Lead, School, Submission
from scheduling.models import SchedulingProfile

pytestmark = pytest.mark.django_db
URL = reverse("ops_audit_log")


def record(model, pk, name, **extra):
    return AdminAuditLog.objects.create(model_label=model, action="action", object_id=str(pk),
                                        extra={"name": name, **extra}, environment="production")


def submission_events(school):
    item = Submission.objects.create(school=school, school_submission_number=61)
    record("core.school", school.pk, "page_view", page="submission_detail",
           submission_id=item.pk, student="Private Student")
    AdminAuditLog.objects.create(action="action", model_label="core.submission", object_id=str(item.pk),
                                 object_repr=str(item), extra={"name": "status_update", "from": "New", "to": "Enrolled"})
    return item


def rows(client, **criteria):
    response = client.get(URL, criteria)
    assert response.status_code == 200
    return response.context["audit_rows"]


def test_view_and_edit_match_without_rewriting_history(admin_client, school):
    item = submission_events(school)
    other = School.objects.create(slug="second", display_name="Second")
    submission_events(other)
    before = list(AdminAuditLog.objects.order_by("pk").values())
    for criteria in ({}, {"q": "Submission #61"}, {"q": "#61"}, {"model": "Submission"}, {"q": item.public_id}):
        edit, view = rows(admin_client, school=school.slug, **criteria)
        for event in (edit, view):
            assert event.school_label == str(school)
            assert event.target_label == "Submission #61"
            assert event.application_id == item.public_id
            assert event.target_url == reverse("school_submission_detail", args=[school.slug, item.pk])
        assert (edit.verb, edit.summary) == ("Update", "Status: New → Enrolled")
        assert (view.verb, view.summary) == ("View", "Viewed details")
    assert not rows(admin_client, q=item.public_id, school=other.slug)
    assert len(rows(admin_client, q=item.public_id)) == 2
    assert len(rows(admin_client, action="Update")) == 2
    assert len(rows(admin_client, action="action")) == 4
    assert not rows(admin_client, school="missing")
    assert list(AdminAuditLog.objects.order_by("pk").values()) == before


def test_deleted_malformed_and_wrong_school_never_link(admin_client, school):
    submission_events(school)
    Submission.objects.filter(school=school).delete()
    other = School.objects.create(slug="second", display_name="Second")
    foreign = Submission.objects.create(school=other, school_submission_number=99)
    record("core.school", school.pk, "page_view", page="submission_detail", submission_id=foreign.pk)
    for value in ("old-uuid", "9" * 50, ""):
        record("core.submission", value, "status_update")
    record("core.lead", "legacy", "lead_created", lead_name="Hidden Name", school_id="invalid")
    result = rows(admin_client)
    assert len(result) == 7
    assert all(not row.target_url for row in result)
    assert all("Hidden Name" not in row.summary and "#99" not in row.target_label for row in result)
    assert result[-2].target_label == "Submission #61"
    assert result[-1].summary == "Viewed details"


def test_filter_handles_booking_profile_and_recorded_school_not_actor(admin_client, school, admin_user):
    profile = SchedulingProfile.objects.create(school=school)
    record("scheduling.reservation", 211, "payment", scheduling_profile_id=profile.pk)
    record("core.schooladminmembership", 1, "add_member", school=school.slug)
    record("other", 1, "other", school_id=str(school.pk))
    login = record("auth.user", admin_user.pk, "login_ok")
    login.object_repr = admin_user.username
    login.save()
    assert len(rows(admin_client, school=school.slug)) == 3
    [member] = rows(admin_client, model="schooladminmembership")
    assert member.target_label == "Team member (user #1)" and not member.target_url
    [event] = rows(admin_client, action="Login")
    assert (event.school_label, event.target_label) == ("No school recorded", f"User: {admin_user.username}")
    assert event.target_url == reverse("ops_user_detail", args=[admin_user.pk])


def test_school_filter_uses_same_fallback_and_precedence_as_overview(admin_client, school):
    second = School.objects.create(slug="other", display_name="Other")
    first = Submission.objects.create(school=school)
    invalid = record("core.submission", first.pk, "status_update", school_id="bad", school_slug="retired")
    conflict = record("core.submission", first.pk, "status_update", school_id=second.pk)
    [fallback] = rows(admin_client, school=school.slug)
    assert fallback.pk == invalid.pk and fallback.school_label == str(school)
    [explicit] = rows(admin_client, school=second.slug)
    assert explicit.pk == conflict.pk and not explicit.target_url
    assert [r.school_label for r in rows(admin_client)] == [str(second), str(school)]


def test_disabled_leads_and_single_school_guard(admin_client, school, settings):
    school.feature_flags = {"leads_enabled": False}
    school.save()
    lead = Lead.objects.create(school=school, name="Private Name", email="private@example.test")
    record("core.lead", lead.pk, "lead_created", lead_name=lead.name)
    [event] = rows(admin_client, school=school.slug)
    assert not event.target_url
    assert event.target_label == f"Lead #{lead.pk}"
    school.feature_flags = {"leads_enabled": True}
    school.save()
    [event] = rows(admin_client, school=school.slug)
    assert event.target_url == reverse("school_lead_detail", args=[school.slug, lead.pk])
    demo = School.objects.create(slug="demo-only", display_name="Demo only", is_demo=True)
    record("core.school", demo.pk, "page_view", page="dashboard")
    settings.PORTAL_DEPLOYMENT_ENV = "production"
    assert not rows(admin_client, school=demo.slug)
    response = admin_client.get(URL)
    assert "Demo only" not in response.content.decode()
    assert response.context["audit_rows"][0].school_label == "School not shown"
    assert not response.context["audit_rows"][0].target_url


def test_personal_details_stay_out_of_overview_and_links(admin_client, school):
    record("core.school", school.pk, "manual_message_sent", subject="Private Subject", to="private@example.test")
    record("core.school", school.pk, "page_view", page="submission_detail", student="Private Student")
    record("core.demoaccesstoken", 124, "demo_access", school=school.slug)
    AdminAuditLog.objects.create(model_label="core.school", object_id=str(school.pk), action="change",
                                 environment="unknown", path="/legacy/", extra={"school_id": "bad"})
    AdminAuditLog.objects.filter(environment="production", path="/legacy/").update(environment="unknown")
    response = admin_client.get(URL)
    overview = response.content.decode().split("<tbody>")[1].split("</tbody>")[0]
    visible = "".join(row for row in overview.split("<tr") if not row.startswith(' class="pt-collapsible"'))
    for value in ("Private Subject", "private@example.test", "Private Student"):
        assert value not in visible
    legacy, token, detail, message = response.context["audit_rows"]
    assert not legacy.target_url and not token.target_url
    assert token.target_label == "One-click link"
    assert detail.summary == "Viewed details" and message.summary == "Sent email"


def test_pagination_and_query_cost_do_not_scale_with_rows(admin_client, school, django_assert_num_queries):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    item = submission_events(school)
    with CaptureQueriesContext(connection) as captured:
        rows(admin_client, school=school.slug)
    for _ in range(54):
        record("core.school", school.pk, "page_view", page="submission_detail", submission_id=item.pk)
    with django_assert_num_queries(len(captured)):
        first = rows(admin_client, school=school.slug)
    assert len(first) == 50
    assert len(rows(admin_client, school=school.slug, page=2)) == 6
