import pytest
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory
from django.urls import reverse

from core.models import School
from scheduling.models import SchedulingMembership, SchedulingProfile

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("model", [SchedulingProfile, SchedulingMembership])
@pytest.mark.parametrize("is_superuser,is_active,allowed", [(False, True, False), (True, True, True), (True, False, False)])
def test_model_permissions_are_operator_only(booking_user, model, is_superuser, is_active, allowed):
    booking_user.is_superuser = is_superuser
    booking_user.is_active = is_active
    request = RequestFactory().get("/admin/")
    request.user = booking_user
    model_admin = admin.site._registry[model]
    for method in ["has_module_permission", "has_view_permission", "has_add_permission", "has_change_permission"]:
        assert getattr(model_admin, method)(request) is allowed
    assert model_admin.has_delete_permission(request) is (allowed and model is SchedulingMembership)


@pytest.mark.parametrize("model_name", ["schedulingprofile", "schedulingmembership"])
def test_staff_with_django_permissions_cannot_provision(client, booking_member, model_name):
    user = booking_member.user
    user.is_staff = True
    user.user_permissions.set(Permission.objects.filter(content_type__app_label="scheduling"))
    user.save()
    client.force_login(user)
    assert client.get(reverse(f"admin:scheduling_{model_name}_changelist")).status_code == 403
    assert client.post(reverse(f"admin:scheduling_{model_name}_add"), {}).status_code == 403


@pytest.mark.parametrize("enabled", [True, False])
def test_operator_can_edit_fee_and_membership_but_not_access(client, booking_profile, booking_user, enabled):
    operator = get_user_model().objects.create_superuser("operator", "op@example.test", "secret")
    school = booking_profile.school
    other = School.objects.create(slug="other-studio", display_name="Other Studio")
    booking_profile.enabled = enabled
    booking_profile.save(update_fields=["enabled"])
    client.force_login(operator)
    url = reverse("admin:scheduling_schedulingprofile_change", args=[booking_profile.pk])
    page = client.get(url)
    assert page.status_code == 200
    form = page.context["adminform"].form
    assert "enabled" not in form.fields and "school" not in form.fields
    assert form["trial_fee_cents"].value() == 3000
    assert "notification_preferences" not in form.fields
    data = {"school": other.pk, "trial_fee_cents": 4500, "_save": "Save",
            "notification_preferences": '{"party_confirmation":true}', "party_notifications_enabled": "on"}
    if not enabled:
        data["enabled"] = "on"
    response = client.post(url, data)
    assert response.status_code == 302, response.context["adminform"].form.errors
    booking_profile.refresh_from_db()
    assert booking_profile.enabled is enabled
    assert booking_profile.school_id == school.pk
    assert booking_profile.trial_fee_cents == 4500
    assert booking_profile.notification_preferences == {} and not booking_profile.party_notifications_enabled
    response = client.post(reverse("admin:scheduling_schedulingmembership_add"), {
        "profile": booking_profile.pk, "user": booking_user.pk,
        "role": "owner", "is_active": "on", "_save": "Save",
    })
    assert response.status_code == 302
    membership = SchedulingMembership.objects.get(profile=booking_profile, user=booking_user)
    assert membership.role == "owner" and membership.is_active
    assert LogEntry.objects.filter(user=operator, content_type__app_label="scheduling").count() == 2
    assert not booking_user.is_staff


def test_new_profiles_start_disabled_and_cannot_be_deleted(admin_client, booking_profile):
    school = School.objects.create(slug="new-studio", display_name="New Studio")
    url = reverse("admin:scheduling_schedulingprofile_add")
    assert "enabled" not in admin_client.get(url).context["adminform"].form.fields
    assert admin_client.post(url, {"school": school.pk, "enabled": "on", "trial_fee_cents": 3000}).status_code == 302
    assert not SchedulingProfile.objects.get(school=school).enabled
    delete = reverse("admin:scheduling_schedulingprofile_delete", args=[booking_profile.pk])
    assert admin_client.post(delete, {"post": "yes"}).status_code == 403
    admin_client.post(reverse("admin:scheduling_schedulingprofile_changelist"),
                      {"action": "delete_selected", "_selected_action": booking_profile.pk, "post": "yes"})
    booking_profile.refresh_from_db()
    assert booking_profile.enabled


def test_stale_admin_save_never_rewrites_access(booking_profile):
    model_admin = admin.site._registry[SchedulingProfile]
    request = RequestFactory().post("/")
    request.user = get_user_model().objects.create_superuser("operator", "op@example.test", "secret")
    form = model_admin.get_form(request, booking_profile)({"trial_fee_cents": 4500}, instance=booking_profile)
    assert form.is_valid(), form.errors
    SchedulingProfile.objects.filter(pk=booking_profile.pk).update(enabled=False)
    model_admin.save_model(request, booking_profile, form, change=True)
    booking_profile.refresh_from_db()
    assert not booking_profile.enabled
    assert booking_profile.trial_fee_cents == 4500


@pytest.mark.parametrize("trial_fee_cents", ["", 49, 100001])
def test_operator_invalid_trial_fee_does_not_save(client, booking_profile, trial_fee_cents):
    operator = get_user_model().objects.create_superuser("operator", "op@example.test", "secret")
    booking_profile.enabled = False
    booking_profile.trial_fee_cents = 4500
    booking_profile.save()
    client.force_login(operator)
    url = reverse("admin:scheduling_schedulingprofile_change", args=[booking_profile.pk])
    response = client.post(url, {"school": booking_profile.school_id, "enabled": "on",
        "trial_fee_cents": trial_fee_cents, "_save": "Save"})
    assert response.status_code == 200
    assert "trial_fee_cents" in response.context["adminform"].form.errors
    booking_profile.refresh_from_db()
    assert booking_profile.enabled is False
    assert booking_profile.trial_fee_cents == 4500
    assert not LogEntry.objects.filter(user=operator).exists()
