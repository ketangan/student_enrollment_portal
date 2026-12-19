"""
Tests for the /ops/ superadmin portal — Phase 1.
Covers auth guard, dashboard, schools CRUD, memberships, users CRUD, login/logout redirects.
"""
import json
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, School, SchoolAdminMembership


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_school_edit_groups_preserve_all_existing_fields_once():
    from core.forms_ops import OpsSchoolEditForm
    form = OpsSchoolEditForm(instance=School())
    groups = form.field_groups()
    names = [field.name for group in groups for field in group["fields"]]
    assert len(names) == len(set(names))
    assert set(names) == set(form.fields)
    subscription = next(group for group in groups if group["title"] == "Pontora subscription")
    assert "stripe_subscription_id" in [field.name for field in subscription["fields"]]
    assert "app_fee_stripe_secret_key" not in [field.name for field in subscription["fields"]]
    assert "takes precedence" in form.fields["founder_pricing_enabled"].help_text

@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(
        username="ops_super", email="super@test.com", password="testpass123"
    )


@pytest.fixture
def school_admin_user(db):
    return User.objects.create_user(
        username="schooladmin", email="admin@school.com", password="testpass123",
        is_staff=True,
    )


@pytest.fixture
def regular_user(db):
    return User.objects.create_user(
        username="regular", email="regular@test.com", password="testpass123"
    )


@pytest.fixture
def school(db):
    return School.objects.create(
        slug="test-school", display_name="Test School", plan="trial",
        trial_started_at=timezone.now(),
    )


@pytest.fixture
def school_with_membership(db, school, school_admin_user):
    SchoolAdminMembership.objects.create(user=school_admin_user, school=school)
    return school


# ── Auth guard ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("plan", ["trial", "starter", "pro", "growth", "custom"])
def test_school_delivery_confirmation_and_restore(client, superuser, school, plan, mailoutbox):
    school.plan = plan
    school.feature_flags = {"broadcast_enabled": True}
    school.save()
    assert school.allows_email()
    other = School.objects.create(slug="other")
    url = reverse("ops_school_email_delivery", args=[school.slug])
    client.force_login(superuser)
    assert client.get(url).status_code == 405
    for data in ({}, {"confirm": "false"}, {"confirm": ["pause", "resume"]}):
        assert client.post(url, data).status_code == 400
    for action in ("pause", "resume"):
        for _ in range(2):
            assert client.post(url, {"confirm": action}).status_code == 302
        school.refresh_from_db()
        assert school.allows_email() == (action == "resume")
        assert school.feature_flags["broadcast_enabled"] is True
    assert school.email_notifications_since
    assert not school.allows_email(school.email_notifications_since)
    changes = AdminAuditLog.objects.filter(actor=superuser, object_id=str(school.pk)).order_by("pk")
    assert [row.extra["changes"]["feature_flags"]["email_notifications_enabled"] for row in changes] == [
        {"old": True, "new": False}, {"old": False, "new": True}]
    other.refresh_from_db()
    assert other.feature_flags == {}
    assert not mailoutbox


def test_school_delivery_requires_superuser_and_matching_environment(
        client, school_admin_user, school_with_membership, superuser, settings):
    school = school_with_membership
    url = reverse("ops_school_email_delivery", args=[school.slug])
    client.force_login(school_admin_user)
    assert client.post(url, {"confirm": "pause"}).status_code == 302
    school.feature_flags = {"email_notifications_enabled": False}
    school.save(update_fields=["feature_flags"])
    assert client.post(url, {"confirm": "resume"}).status_code == 302
    response = client.get(reverse("school_settings", args=[school.slug]))
    assert b"School Email Delivery" in response.content and b"Paused" in response.content
    assert url.encode() not in response.content
    client.force_login(superuser)
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    assert client.post(url, {"confirm": "resume"}).status_code == 403
    school.refresh_from_db()
    assert not school.allows_email()


@pytest.mark.parametrize("legacy", [False, True])
def test_school_json_cannot_override_delivery(client, superuser, school, legacy):
    client.force_login(superuser)
    url = (reverse("admin:core_school_change", args=[school.pk]) if legacy
           else reverse("ops_school_detail", args=[school.slug]))
    data = dict(slug=school.slug, display_name=school.display_name, plan=school.plan,
                default_follow_up_days=2, is_active="on", feature_flags="{}")
    change = reverse("ops_school_email_delivery", args=[school.slug])
    for action in ("pause", "resume"):
        assert client.post(change, {"confirm": action}).status_code == 302
        bypass = json.dumps({"email_notifications_enabled": action == "pause"})
        response = client.post(url, {**data, "feature_flags": bypass})
        assert b"Use School Email Delivery" in response.content
        if not legacy:
            data["access_revision"] = client.get(url).context["form"].access_revision
        assert client.post(url, data).status_code == 302
        school.refresh_from_db()
        assert school.feature_flags["email_notifications_enabled"] == (action == "resume")


@pytest.mark.django_db
def test_ops_dashboard_requires_superuser_anonymous(client):
    resp = client.get(reverse("ops_dashboard"))
    assert resp.status_code == 302
    assert "/login/" in resp["Location"]


@pytest.mark.django_db
def test_ops_dashboard_blocks_regular_user(client, regular_user):
    client.force_login(regular_user)
    resp = client.get(reverse("ops_dashboard"))
    assert resp.status_code == 302
    assert "/login/" in resp["Location"]


@pytest.mark.django_db
def test_ops_dashboard_accessible_by_superuser(client, superuser):
    client.force_login(superuser)
    resp = client.get(reverse("ops_dashboard"))
    assert resp.status_code == 200


@pytest.mark.django_db
def test_ops_mocks_requires_superuser_anonymous(client):
    resp = client.get(reverse("ops_mocks"))
    assert resp.status_code == 302
    assert "/login/" in resp["Location"]


@pytest.mark.django_db
def test_ops_mocks_blocks_regular_user(client, regular_user):
    client.force_login(regular_user)
    resp = client.get(reverse("ops_mocks"))
    assert resp.status_code == 302
    assert "/login/" in resp["Location"]


@pytest.mark.django_db
def test_ops_mocks_embeds_configured_url(client, superuser, settings):
    settings.MOCKS_PORTAL_URL = "https://mocks.example.test/"
    client.force_login(superuser)
    resp = client.get(reverse("ops_mocks"))
    assert resp.status_code == 200
    assert resp.context["active_nav"] == "mocks"
    assert resp.context["mocks_url"] == "https://mocks.example.test/"
    assert b"https://mocks.example.test/" in resp.content
    assert b"Website mock page generator" in resp.content
    assert b"scripts/generate_website_mocks.py" in resp.content


@pytest.mark.django_db
def test_ops_mock_template_detail_loads_source(client, superuser):
    client.force_login(superuser)
    with patch("core.views_ops.fetch_mock_template_source") as fetch_source:
        fetch_source.return_value = {"content": "def render_mock(): pass", "sha": "abc123"}
        resp = client.get(reverse("ops_mock_template_detail", args=["mock-page-generator"]))
    assert resp.status_code == 200
    assert resp.context["source"].path == "scripts/generate_website_mocks.py"
    assert resp.context["source_text"] == "def render_mock(): pass"
    assert b"def render_mock(): pass" in resp.content


# ── Dashboard ─────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_dashboard_shows_school_counts(client, superuser, school):
    client.force_login(superuser)
    resp = client.get(reverse("ops_dashboard"))
    assert resp.status_code == 200
    assert resp.context["total_schools"] == 1
    assert resp.context["active_schools"] == 1


@pytest.mark.django_db
def test_ops_dashboard_expiring_trial_appears(client, superuser):
    client.force_login(superuser)
    s = School.objects.create(
        slug="expiring", display_name="Expiring", plan="trial",
        trial_started_at=timezone.now() - timezone.timedelta(days=27),
    )
    resp = client.get(reverse("ops_dashboard"))
    slugs = [sc.slug for sc in resp.context["expiring_soon"]]
    assert "expiring" in slugs


@pytest.mark.django_db
def test_ops_dashboard_expired_trial_appears(client, superuser):
    client.force_login(superuser)
    School.objects.create(
        slug="expired-trial", display_name="Expired", plan="trial",
        trial_started_at=timezone.now() - timezone.timedelta(days=45),
    )
    resp = client.get(reverse("ops_dashboard"))
    slugs = [sc.slug for sc in resp.context["expired_trials"]]
    assert "expired-trial" in slugs


# ── Schools list ──────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_schools_list(client, superuser, school):
    client.force_login(superuser)
    resp = client.get(reverse("ops_schools_list"))
    assert resp.status_code == 200
    assert any(s.slug == "test-school" for s in resp.context["schools"])


@pytest.mark.django_db
def test_ops_schools_list_search(client, superuser, school):
    client.force_login(superuser)
    resp = client.get(reverse("ops_schools_list") + "?q=test-school")
    assert resp.status_code == 200
    assert any(s.slug == "test-school" for s in resp.context["schools"])


@pytest.mark.django_db
def test_ops_schools_list_plan_filter(client, superuser, school):
    client.force_login(superuser)
    School.objects.create(slug="starter-school", plan="starter")
    resp = client.get(reverse("ops_schools_list") + "?plan=trial")
    slugs = [s.slug for s in resp.context["schools"]]
    assert "test-school" in slugs
    assert "starter-school" not in slugs


# ── School create ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_school_create(client, superuser):
    client.force_login(superuser)
    resp = client.post(reverse("ops_school_create"), {
        "slug": "new-school",
        "display_name": "New School",
        "plan": "trial",
        "is_active": True,
        "feature_flags": "{}",
    })
    assert School.objects.filter(slug="new-school").exists()
    assert resp.status_code == 302
    assert AdminAuditLog.objects.filter(model_label="core.school", action="add").exists()


@pytest.mark.django_db
def test_ops_school_create_duplicate_slug(client, superuser, school):
    client.force_login(superuser)
    resp = client.post(reverse("ops_school_create"), {
        "slug": "test-school",
        "display_name": "Dup",
        "plan": "trial",
        "is_active": True,
        "feature_flags": "{}",
    })
    assert resp.status_code == 200
    assert b"already exists" in resp.content


# ── School edit ───────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_school_detail_get(client, superuser, school):
    client.force_login(superuser)
    resp = client.get(reverse("ops_school_detail", kwargs={"slug": school.slug}))
    assert resp.status_code == 200


@pytest.mark.django_db
def test_ops_school_detail_shows_founder_pricing_checkbox(client, superuser, school):
    client.force_login(superuser)
    resp = client.get(reverse("ops_school_detail", kwargs={"slug": school.slug}))
    assert resp.status_code == 200
    assert b'name="founder_pricing_enabled"' in resp.content
    assert b"Founder pricing enabled" in resp.content


@pytest.mark.django_db
def test_ops_school_edit_checkbox_enables_founder_pricing(client, superuser, school):
    client.force_login(superuser)
    url = reverse("ops_school_detail", args=[school.slug])
    resp = client.post(url, {
        "access_revision": client.get(url).context["form"].access_revision,
        "display_name": school.display_name,
        "website_url": "",
        "plan": "trial",
        "is_active": "on",
        "feature_flags": "{}",
        "founder_pricing_enabled": "on",
    })
    school.refresh_from_db()
    assert resp.status_code == 302
    assert school.feature_flags["founder_pricing_enabled"] is True


@pytest.mark.django_db
def test_ops_school_edit_checkbox_removes_founder_pricing_flag(client, superuser, school):
    school.feature_flags = {"founder_pricing_enabled": True, "reports_enabled": True}
    school.save(update_fields=["feature_flags"])
    client.force_login(superuser)
    url = reverse("ops_school_detail", args=[school.slug])
    resp = client.post(url, {
        "access_revision": client.get(url).context["form"].access_revision,
        "display_name": school.display_name,
        "website_url": "",
        "plan": "trial",
        "is_active": "on",
    })
    school.refresh_from_db()
    assert resp.status_code == 302
    assert "founder_pricing_enabled" not in school.feature_flags
    assert school.feature_flags["reports_enabled"] is True


@pytest.mark.django_db
def test_ops_school_edit_saves_and_logs(client, superuser, school):
    client.force_login(superuser)
    url = reverse("ops_school_detail", args=[school.slug])
    resp = client.post(url, {
        "access_revision": client.get(url).context["form"].access_revision,
        "display_name": "Updated Name",
        "plan": school.plan,
        "is_active": True,
        "feature_flags": "{}",
    })
    school.refresh_from_db()
    assert school.display_name == "Updated Name"
    assert school.plan == "trial"
    assert AdminAuditLog.objects.filter(model_label="core.school", action="change").exists()


# ── Memberships ───────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_add_member(client, superuser, school, regular_user):
    client.force_login(superuser)
    resp = client.post(
        reverse("ops_school_member_add", kwargs={"slug": school.slug}),
        {"email": regular_user.email},
    )
    assert resp.status_code == 302
    assert SchoolAdminMembership.objects.filter(user=regular_user, school=school).exists()
    assert AdminAuditLog.objects.filter(model_label="core.schooladminmembership", action="add").exists()


@pytest.mark.django_db
def test_ops_add_member_nonexistent_email(client, superuser, school):
    client.force_login(superuser)
    resp = client.post(
        reverse("ops_school_member_add", kwargs={"slug": school.slug}),
        {"email": "ghost@nowhere.com"},
    )
    assert resp.status_code == 302
    assert not SchoolAdminMembership.objects.filter(school=school).exists()


@pytest.mark.django_db
def test_ops_remove_member(client, superuser, school_with_membership, school_admin_user):
    client.force_login(superuser)
    resp = client.post(
        reverse("ops_school_member_remove",
                kwargs={"slug": school_with_membership.slug, "user_id": school_admin_user.pk}),
    )
    assert resp.status_code == 302
    assert not SchoolAdminMembership.objects.filter(user=school_admin_user).exists()


# ── Users list + create ───────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_users_list(client, superuser):
    client.force_login(superuser)
    resp = client.get(reverse("ops_users_list"))
    assert resp.status_code == 200


@pytest.mark.django_db
def test_ops_user_create(client, superuser):
    client.force_login(superuser)
    resp = client.post(reverse("ops_user_create"), {
        "username": "brandnew",
        "email": "brandnew@test.com",
        "first_name": "",
        "last_name": "",
        "password": "securepass99",
        "password_confirm": "securepass99",
        "is_staff": False,
        "is_superuser": False,
    })
    assert User.objects.filter(username="brandnew").exists()
    assert AdminAuditLog.objects.filter(model_label="auth.user", action="add").exists()


@pytest.mark.django_db
def test_ops_user_create_with_school(client, superuser, school):
    client.force_login(superuser)
    client.post(reverse("ops_user_create"), {
        "username": "schoolstaff",
        "email": "staff@school.com",
        "first_name": "",
        "last_name": "",
        "password": "securepass99",
        "password_confirm": "securepass99",
        "is_staff": True,
        "is_superuser": False,
        "school": school.pk,
    })
    user = User.objects.get(username="schoolstaff")
    assert SchoolAdminMembership.objects.filter(user=user, school=school).exists()


@pytest.mark.django_db
def test_ops_user_create_password_mismatch(client, superuser):
    client.force_login(superuser)
    resp = client.post(reverse("ops_user_create"), {
        "username": "mismatch",
        "email": "mismatch@test.com",
        "password": "pass1234",
        "password_confirm": "different",
        "is_staff": False,
        "is_superuser": False,
    })
    assert resp.status_code == 200
    assert not User.objects.filter(username="mismatch").exists()


@pytest.mark.django_db
def test_ops_user_detail_edit(client, superuser, regular_user):
    client.force_login(superuser)
    resp = client.post(reverse("ops_user_detail", kwargs={"user_id": regular_user.pk}), {
        "username": regular_user.username,
        "email": "updated@test.com",
        "first_name": "Updated",
        "last_name": "",
        "is_active": True,
        "is_staff": False,
        "is_superuser": False,
    })
    regular_user.refresh_from_db()
    assert regular_user.email == "updated@test.com"
    assert AdminAuditLog.objects.filter(model_label="auth.user", action="change").exists()


@pytest.mark.django_db
def test_ops_user_deactivate(client, superuser, regular_user):
    client.force_login(superuser)
    client.post(reverse("ops_user_toggle_active", kwargs={"user_id": regular_user.pk}))
    regular_user.refresh_from_db()
    assert not regular_user.is_active


@pytest.mark.django_db
def test_ops_user_cannot_deactivate_self(client, superuser):
    client.force_login(superuser)
    resp = client.post(reverse("ops_user_toggle_active", kwargs={"user_id": superuser.pk}))
    superuser.refresh_from_db()
    assert superuser.is_active  # unchanged


# ── Password reset ────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_user_reset_password_success(client, superuser, regular_user):
    client.force_login(superuser)
    resp = client.post(
        reverse("ops_user_reset_password", kwargs={"user_id": regular_user.pk}),
        {"new_password": "newpass99", "confirm_password": "newpass99"},
    )
    assert resp.status_code == 302
    regular_user.refresh_from_db()
    assert regular_user.check_password("newpass99")
    assert AdminAuditLog.objects.filter(
        model_label="auth.user", action="change",
        extra__name="reset_password",
    ).exists()


@pytest.mark.django_db
def test_ops_user_reset_password_mismatch(client, superuser, regular_user):
    client.force_login(superuser)
    old_hash = regular_user.password
    client.post(
        reverse("ops_user_reset_password", kwargs={"user_id": regular_user.pk}),
        {"new_password": "newpass99", "confirm_password": "different1"},
    )
    regular_user.refresh_from_db()
    assert regular_user.password == old_hash  # unchanged


@pytest.mark.django_db
def test_ops_user_reset_password_too_short(client, superuser, regular_user):
    client.force_login(superuser)
    old_hash = regular_user.password
    client.post(
        reverse("ops_user_reset_password", kwargs={"user_id": regular_user.pk}),
        {"new_password": "short", "confirm_password": "short"},
    )
    regular_user.refresh_from_db()
    assert regular_user.password == old_hash  # unchanged


@pytest.mark.django_db
def test_ops_user_reset_password_requires_superuser(client, regular_user):
    client.force_login(regular_user)
    resp = client.post(
        reverse("ops_user_reset_password", kwargs={"user_id": regular_user.pk}),
        {"new_password": "newpass99", "confirm_password": "newpass99"},
    )
    assert resp.status_code == 302
    assert "/login/" in resp["Location"]


# ── Login / logout redirects ──────────────────────────────────────────────────

@pytest.mark.django_db
def test_login_redirects_superuser_to_ops(client, superuser):
    resp = client.post(reverse("login"), {
        "username": "ops_super", "password": "testpass123"
    })
    assert resp.status_code == 302
    assert resp["Location"] == reverse("ops_dashboard")


@pytest.mark.django_db
def test_login_redirects_school_admin_to_dashboard(client, school_admin_user, school_with_membership):
    resp = client.post(reverse("login"), {
        "username": "schooladmin", "password": "testpass123"
    })
    assert resp.status_code == 302
    assert f"/schools/{school_with_membership.slug}/admin/" in resp["Location"]


@pytest.mark.django_db
def test_login_invalid_credentials(client, db):
    resp = client.post(reverse("login"), {"username": "nobody", "password": "wrong"})
    assert resp.status_code == 200
    assert b"Invalid credentials" in resp.content


@pytest.mark.django_db
def test_logout_redirects_to_login(client, superuser):
    client.force_login(superuser)
    resp = client.post(reverse("logout"))
    assert resp.status_code == 302
    assert resp["Location"] == reverse("login")
