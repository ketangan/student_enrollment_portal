"""Synthetic settings and delivery checks. Never use real contact details."""
import pytest
from django.core.management import call_command, CommandError
from django.urls import reverse
from django.utils import timezone

from core.models import School
from core.services import notifications
from core.services.email_settings import notification_groups
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, LeadFactory
from core.views_public import _send_lead_notifications_async

pytestmark = pytest.mark.django_db


def change(client, school, user, selected):
    client.force_login(user)
    return client.post(reverse("school_settings", args=[school.slug]), {
        "action": "save_notifications",
        "available_email": [key for _, fields in notification_groups(school, user) for key, _, _ in fields],
        "automatic_email": selected,
    })


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("branded", [True, False])
def test_owner_only_scoped_and_no_replay(client, mailoutbox, branded):
    school = SchoolFactory(plan="pro", feature_flags={"enable_email_branding": branded},
                           automatic_email_preferences={"inquiry_reply": True})
    owner = SchoolAdminMembershipFactory(school=school).user
    editor = SchoolAdminMembershipFactory(school=school, role="editor").user
    lead = LeadFactory(school=school, email="guest@example.invalid")
    other = SchoolFactory(automatic_email_preferences={"inquiry_reply": True})
    assert change(client, school, editor, []).status_code in {403, 404}
    assert change(client, school, owner, ["trial_updates"]).status_code == 302
    school.refresh_from_db()
    assert school.automatic_email_preferences == {"inquiry_reply": True}
    old = timezone.now()
    assert change(client, school, owner, []).status_code == 302
    assert not notifications.send_lead_confirmation(lead=lead, school=school, school_name="Test", config_raw={})
    assert change(client, school, owner, ["inquiry_reply"]).status_code == 302
    school.save()  # Stale form cannot rewind the cutoff.
    school.refresh_from_db()
    assert school.allows_notification("inquiry_reply", timezone.now())
    _send_lead_notifications_async(school, lead, {}, {}, "Synthetic", old)
    assert not mailoutbox
    assert not notifications.send_lead_confirmation(lead=lead, school=other, school_name="Other", config_raw={})
    _send_lead_notifications_async(school, lead, {}, {"confirmation_enabled": False}, "Synthetic", timezone.now())
    assert len(mailoutbox) == 1
    other.refresh_from_db()
    assert other.automatic_email_preferences == {"inquiry_reply": True}


@pytest.mark.parametrize("flag", [None, "yes", 1, False])
def test_missing_or_invalid_preference_denies_even_with_yaml(mailoutbox, flag):
    prefs = {} if flag is None else {"inquiry_reply": flag}
    school = SchoolFactory(automatic_email_preferences=prefs)
    lead = LeadFactory(school=school, email="guest@example.invalid")
    assert not notifications.send_lead_confirmation(lead=lead, school=school, school_name="Synthetic",
        config_raw={"leads": {"confirmation_enabled": True}})
    assert not mailoutbox


def test_manual_confirmation_and_requested_link_are_not_automatic(mailoutbox, rf):
    from core.models import DraftSubmission
    school = SchoolFactory(automatic_email_preferences={})
    draft = DraftSubmission.objects.create(school=school, form_key="multi", email="guest@example.invalid")
    assert not notifications.send_resume_link_email(draft=draft, school=school, automatic=True)
    assert notifications.send_resume_link_email(draft=draft, school=school)
    details = dict(config_raw={"success": {"notifications": {"applicant_confirmation": {"enabled": False}}},
                               "form": {"sections": [{"fields": [{"key": "email", "type": "email"}]}]}},
                   school_name="Synthetic", submission_public_id="sample", student_name="Student",
                   submission_data={"email": draft.email}, school=school)
    assert not notifications.send_applicant_confirmation_email(**details)
    request = rf.post("/")
    request.user = SchoolAdminMembershipFactory(school=SchoolFactory()).user
    assert not notifications.send_applicant_confirmation_email(**details, staff_request=request)
    request.user = SchoolAdminMembershipFactory(school=school).user
    assert not notifications.send_applicant_confirmation_email(**details, staff_request=request)
    details["config_raw"]["success"]["notifications"]["applicant_confirmation"]["subject"] = "Confirmation"
    assert notifications.send_applicant_confirmation_email(**details, staff_request=request)
    school.feature_flags = {"email_notifications_enabled": False}
    school.save(update_fields=["feature_flags"])
    assert not notifications.send_applicant_confirmation_email(**details, staff_request=request)
    assert len(mailoutbox) == 2


def test_staff_resume_link_rechecks_authority(monkeypatch, mailoutbox, rf):
    from core.models import DraftSubmission
    school = SchoolFactory(plan="pro", automatic_email_preferences={})
    draft = DraftSubmission.objects.create(school=school, form_key="multi", email="guest@example.invalid")
    membership = SchoolAdminMembershipFactory(school=school, role="editor")
    request = rf.post("/")
    request.user = membership.user
    details = dict(draft=draft, school=school, leads=True)
    assert not notifications.send_resume_link_email(**details)
    assert notifications.send_resume_link_email(**details, request=request)
    connection = notifications.get_school_email_connection(school)

    def revoke(*args):
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        return connection

    monkeypatch.setattr(notifications, "get_school_email_connection", revoke)
    assert not notifications.send_resume_link_email(**details, request=request)
    assert len(mailoutbox) == 1


def test_schedule_alert_uses_current_school_recipients_only(mailoutbox):
    from core.tests.factories import SubmissionFactory
    from core.views_public import _notify_schedule_change
    school = SchoolFactory(slug="enrollment-request-demo", notification_to_emails="staff@example.invalid",
                           automatic_email_preferences={"schedule_alert": True})
    _notify_schedule_change(school, school.slug, SubmissionFactory(school=SchoolFactory()))
    assert not mailoutbox
    _notify_schedule_change(school, school.slug, SubmissionFactory(school=school))
    assert [message.to for message in mailoutbox] == [["staff@example.invalid"]]


@pytest.mark.parametrize("event", ["schedule_alert", "playdate_alert"])
def test_schedule_alerts_recheck_to_only(event, mailoutbox):
    from core.tests.factories import SubmissionFactory
    from core.views_public import _notify_schedule_change
    school = SchoolFactory(slug="enrollment-request-demo", notification_to_emails="staff@example.invalid",
                           notification_cc_emails="cc@example.invalid", automatic_email_preferences={event: True})
    submission = SubmissionFactory(school=school)
    _notify_schedule_change(school, school.slug, submission, event=event)
    assert mailoutbox[0].recipients() == ["staff@example.invalid"]
    School.objects.filter(pk=school.pk).update(notification_to_emails="")
    _notify_schedule_change(school, school.slug, submission, event=event)
    assert len(mailoutbox) == 1


def test_preference_revoked_while_rendering(monkeypatch, mailoutbox):
    school = SchoolFactory(automatic_email_preferences={"inquiry_reply": True})
    lead = LeadFactory(school=school, email="guest@example.invalid")
    connection = notifications.get_school_email_connection(school)
    def revoke(*args):
        School.objects.filter(pk=school.pk).update(automatic_email_preferences={})
        return connection
    monkeypatch.setattr(notifications, "get_school_email_connection", revoke)
    assert not notifications.send_lead_confirmation(lead=lead, school=school, school_name="Test", config_raw={})
    assert not mailoutbox


@pytest.mark.parametrize("profile,demo,raw,expected", [
    ("workshop", True, {}, set()),
    ("music-review", True, {"scheduling": {"workflows": {
        "demo_trial_checkout": True, "demo_trial_emails": True}},
        "success": {"notifications": {"applicant_confirmation": {"enabled": False}}}}, {"trial_updates"}),
    ("music", False, {"success": {"notifications": {
        "applicant_confirmation": {"enabled": True}, "submission_email": {"to": "staff@example.invalid"}}},
        "leads": {"confirmation_enabled": True}},
        {"application_reply", "application_alert", "inquiry_reply", "inquiry_alert", "schedule_alert"}),
    ("preschool", False, {"family_portal": {"playdate": {"enabled": True, "notify_school": False}},
        "leads": {"confirmation_enabled": True},
        "success": {"notifications": {"applicant_confirmation": {"enabled": True},
            "submission_email": {"to": "staff@example.invalid"}}}},
        {"application_reply", "application_alert", "inquiry_reply", "inquiry_alert"}),
])
def test_synthetic_workflow_snapshot_is_not_a_live_default(profile, demo, raw, expected,
                                                         settings, monkeypatch, mailoutbox):
    from types import SimpleNamespace
    settings.PORTAL_DEPLOYMENT_ENV = "demo" if demo else "production"
    school = SchoolFactory(slug="synthetic-" + profile, plan="trial", is_demo=demo, automatic_email_preferences={})
    monkeypatch.setattr("core.services.config_loader.load_school_config", lambda slug: SimpleNamespace(raw=raw))
    call_command("prepare_email_preferences", school=school.slug, environment=settings.PORTAL_DEPLOYMENT_ENV,
                 approve=",".join(sorted(expected)) or "none")
    raw["leads"] = {"confirmation_enabled": True}
    school.refresh_from_db()
    school.leads_notify_to_emails = "staff@example.invalid"
    school.save()
    school.refresh_from_db()
    assert {k for k, v in school.automatic_email_preferences.items() if v} == expected
    assert school.automatic_email_since == {}
    if profile == "workshop":
        assert school.features.leads_enabled and school.allows_email()
        lead = LeadFactory(school=school, email="guest@example.invalid")
        assert not notifications.send_lead_confirmation(lead=lead, school=school, school_name="Test", config_raw=raw)
        assert not notifications.send_lead_admin_notification(school=school, lead=lead, config_raw=raw, lead_cfg=raw["leads"])
    assert not mailoutbox


def test_paused_snapshot_cannot_backfill(settings, monkeypatch):
    from types import SimpleNamespace
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    school = SchoolFactory(is_demo=True, feature_flags={"email_notifications_enabled": False},
                           automatic_email_preferences={})
    config = SimpleNamespace(raw={"leads": {"confirmation_enabled": True}})
    monkeypatch.setattr("core.services.config_loader.load_school_config", lambda slug: config)
    old = timezone.now()
    call_command("prepare_email_preferences", school=school.slug, environment="demo", approve="inquiry_reply")
    school.refresh_from_db()
    assert not school.allows_email()
    assert "inquiry_reply" in school.automatic_email_since
    school.feature_flags = {"email_notifications_enabled": True}
    school.save(update_fields=["feature_flags"])
    assert not school.allows_notification("inquiry_reply", old)
    assert school.allows_notification("inquiry_reply", timezone.now())


def test_snapshot_is_scoped_reviewed_and_one_time(settings, mailoutbox):
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    school = SchoolFactory(slug="enrollment-request-demo", is_demo=True, automatic_email_preferences={})
    other = SchoolFactory(is_demo=False, automatic_email_preferences={})
    def snapshot(target, **kwargs):
        call_command("prepare_email_preferences", school=target.slug, environment="demo", **kwargs)
    snapshot(school)
    school.refresh_from_db()
    assert school.automatic_email_preferences == {}
    with pytest.raises(CommandError):
        snapshot(other)
    with pytest.raises(CommandError):
        snapshot(school, approve="trial_updates")
    from core.services.email_settings import initial_preferences
    approved = initial_preferences(school)
    snapshot(school, approve=",".join(k for k, value in approved.items() if value) or "none")
    school.refresh_from_db()
    assert school.automatic_email_preferences == approved
    with pytest.raises(CommandError):
        snapshot(school, approve="none")
    assert not mailoutbox
    other.refresh_from_db()
    assert other.automatic_email_preferences == {}
