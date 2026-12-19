from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.mail.backends.smtp import EmailBackend
from django.test import override_settings

from core.models import Lead, School, SchoolAdminMembership, SchoolProgram, Submission
from core.services.notifications import get_school_email_connection
from scheduling.models import SchedulingProfile

SLUG = "learn-french-with-brigitte"


def provision(environment="demo", **kwargs):
    with override_settings(PORTAL_DEPLOYMENT_ENV=environment):
        call_command("provision_configured_school", school=SLUG, environment=environment,
                     admin_username="brigitte_owner", admin_email="owner@example.com", **kwargs)
    return School.objects.filter(slug=SLUG).first()


@pytest.fixture(autouse=True)
def initial_password(monkeypatch):
    monkeypatch.setenv("PONTORA_INITIAL_ADMIN_PASSWORD", "French-review-93!initial")


@pytest.mark.django_db
@pytest.mark.parametrize("environment", ["demo", "production"])
def test_clean_provisioning_and_repeat_preserves_edits(environment, mailoutbox):
    other = School.objects.create(slug="other", display_name="Existing school")
    before = School.objects.filter(pk=other.pk).values().get()
    school = provision(environment, plan="starter")
    assert school.is_demo == (environment == "demo")
    assert not school.features.email_notifications_enabled
    assert school.features.family_portal_enabled
    assert SchoolProgram.objects.filter(school=school).count() == 4
    assert not Submission.objects.filter(school=school).exists()
    assert not Lead.objects.filter(school=school).exists()
    assert not SchedulingProfile.objects.filter(school=school).exists()
    user = get_user_model().objects.get(username="brigitte_owner")
    user.set_password("owner-changed-this")
    user.save()
    school.display_name = "Owner edit"
    school.save()
    provision(environment, plan="custom")
    school.refresh_from_db()
    user.refresh_from_db()
    assert school.display_name == "Owner edit" and school.plan == "starter"
    assert user.check_password("owner-changed-this")
    assert SchoolAdminMembership.objects.filter(school=school).count() == 1
    assert SchoolProgram.objects.filter(school=school).count() == 4
    assert School.objects.filter(pk=other.pk).values().get() == before
    assert not mailoutbox


@pytest.mark.django_db
def test_environment_boundary_and_production_approval():
    with override_settings(PORTAL_DEPLOYMENT_ENV="production"), pytest.raises(CommandError, match="environment"):
        call_command("provision_configured_school", school=SLUG, environment="demo",
                     admin_username="owner", admin_email="owner@example.com")
    with pytest.raises(CommandError, match="--plan"):
        provision("production")
    provision()
    with pytest.raises(CommandError, match="boundaries"):
        provision("production", plan="starter")
    assert School.objects.get(slug=SLUG).is_demo


@pytest.mark.django_db
def test_dry_run_and_unrelated_account_roll_back(mailoutbox):
    assert provision(dry_run=True, enable_email=True) is None
    assert not get_user_model().objects.filter(username="brigitte_owner").exists()
    get_user_model().objects.create_user(username="brigitte_owner", password="private")
    with pytest.raises(CommandError, match="unrelated"):
        provision()
    assert not School.objects.filter(slug=SLUG).exists()
    assert not mailoutbox


@pytest.mark.django_db
@pytest.mark.parametrize("value", ["", "admin"])
def test_hosted_password_guard(value, monkeypatch):
    monkeypatch.setenv("PONTORA_INITIAL_ADMIN_PASSWORD", value)
    with pytest.raises(CommandError, match="password"):
        provision()
    assert not School.objects.filter(slug=SLUG).exists()


@pytest.mark.django_db
def test_provision_retry_cannot_resume_an_existing_school(mailoutbox):
    school = provision(enable_email=True)
    assert provision(enable_email=True).allows_email()
    school.feature_flags["email_notifications_enabled"] = False
    school.save(update_fields=["feature_flags"])
    with pytest.raises(CommandError, match="School Email Delivery in Ops"):
        provision(enable_email=True)
    school.refresh_from_db()
    assert not school.allows_email()
    assert not mailoutbox


@pytest.mark.django_db
def test_explicit_email_enablement_and_custom_smtp_guard():
    school = provision(enable_email=True, notification_email="staff@example.com")
    assert school.features.email_notifications_enabled
    assert school.notification_to_emails == school.leads_notify_to_emails == "staff@example.com"
    assert not school.smtp_host
    with patch("core.services.notifications.get_connection") as connection:
        assert get_school_email_connection(school) is connection.return_value
    school.smtp_host = "smtp.example.com"
    school.save()
    with pytest.raises(CommandError, match="Custom SMTP"):
        provision(enable_email=True)
    school.refresh_from_db()
    assert school.smtp_host == "smtp.example.com"


class ImmediateThread:
    """Run the existing inquiry mail callback synchronously to observe actual messages."""
    def __init__(self, *, target, args, daemon):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


@pytest.mark.django_db
@pytest.mark.parametrize("email_enabled", [False, True])
def test_hosted_forms_persist_and_deliver_actual_confirmations(
        client, mailoutbox, email_enabled, django_capture_on_commit_callbacks):
    school = provision(enable_email=email_enabled, notification_email="staff@example.com")
    connection = EmailBackend(host="smtp.example.invalid")
    def capture(messages):
        mailoutbox.extend(messages)
        return len(messages)
    with override_settings(PORTAL_DEPLOYMENT_ENV="demo",
            APP_BASE_URL="https://demo.example.invalid", DEMO_BASE_URL="https://demo.example.invalid"), \
            patch("core.services.notifications.get_connection", return_value=connection), \
            patch.object(connection, "send_messages", side_effect=capture), \
            patch("core.views_public.threading.Thread", ImmediateThread), \
            patch("core.views_public.close_old_connections"):
        with django_capture_on_commit_callbacks(execute=True):
            inquiry = client.post(f"/schools/{SLUG}/lead/", {
                "name": "Prospect Review", "email": "inquiry@example.com", "interested_in_value": "french_1"})
        registration = client.post(f"/schools/{SLUG}/apply/?embed=1", {
            "student_first_name": "Registration", "student_last_name": "Review", "student_group": "adult",
            "interested_in": "french_1", "french_level": "beginner", "contact_email": "registration@example.com"})
        assert inquiry.status_code == 200
        assert registration.status_code == 302
        assert client.get(f"/bookings/{SLUG}/trials/").status_code == 404
    assert Lead.objects.filter(school=school, email="inquiry@example.com").count() == 1
    assert Submission.objects.filter(school=school, data__contact_email="registration@example.com").count() == 1
    assert len(mailoutbox) == (4 if email_enabled else 0)
    if email_enabled:
        assert sorted(message.to[0] for message in mailoutbox) == [
            "inquiry@example.com", "registration@example.com", "staff@example.com", "staff@example.com"]
        confirmation = next(message for message in mailoutbox if message.to == ["registration@example.com"])
        assert "not confirmed yet" in confirmation.body
        assert confirmation.alternatives
        assert "/status/" in confirmation.body
        assert "https://demo.example.invalid" in confirmation.body
        assert all("localhost" not in message.body for message in mailoutbox)
