"""Audited feature grants; normal workspace owners cannot grant themselves products."""

from django import forms
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.forms.models import model_to_dict
from django.http import Http404

from .access import require_access
from .capabilities import CAPABILITIES, validate_capabilities, validate_removal
from .editing import protect_edit
from .models import SchedulingMembership, SchedulingProfile
from .school_navigation import INVENTORY_FLAG
from .setup import _audit


WORKFLOW_SWITCHES = (
    "native_reservations_enabled", "lessons_enabled", "calendar_enabled", "message_preview_enabled",
    "party_notifications_enabled", "workshop_notifications_enabled", "appointment_reminders_enabled",
    "payment_confirmations_enabled", "refund_confirmations_enabled",
)


def workspace_hold(profile, navigation):
    """Only a bare workspace can change state without a servicing decision."""
    school = profile.school
    if not school.is_active or school.is_access_expired or school.trial_pending_activation:
        return "Resolve account or trial restrictions before changing scheduling access."
    if navigation["simplified"] and navigation["public_page_enabled"]:
        return "Changing access would also change the public school page. Review publication first."
    if (profile.capabilities or profile.notification_preferences
            or any(getattr(profile, switch) for switch in WORKFLOW_SWITCHES)):
        return "This workspace has configured workflows. Keep access unchanged and review intake separately."
    # Fail closed for new kinds of linked data too. Check all roots in one query;
    # locations include their offerings, sessions and requests.
    linked = Q()
    for relation in SchedulingProfile._meta.related_objects:
        if relation.related_model is not SchedulingMembership:
            linked |= Q(Exists(relation.related_model._base_manager.filter(
                **{relation.field.name: OuterRef("pk")})))
    if SchedulingProfile.objects.filter(linked, pk=profile.pk).exists():
        return "Saved scheduling records require a servicing review. No access change is available."
    if school.feature_flags.get(INVENTORY_FLAG) is not False:
        return "This setup step is only available for empty workspaces with Inventory explicitly off."
    return ""


def workspace_owners(profile, requested):
    """Restore only a single existing owner, or nominate one local owner for first setup."""
    members = profile.memberships.select_related("user").order_by("pk")
    if requested not in (None, "keep"):
        members = members.select_for_update()
    team = list(members[:2])
    if team:
        member = team[0]
        if (len(team) == 1 and member.is_active and member.all_locations
                and member.role == SchedulingMembership.Role.OWNER
                and member.user.is_active and not member.user.is_superuser):
            return [member]
        return []
    if profile.enabled:
        return []
    from core.models import SchoolAdminMembership
    from .models import LessonTeacher

    school = profile.school
    owners = school.admin_memberships.select_related("user").filter(
        role=SchoolAdminMembership.Role.OWNER, is_active=True, user__is_active=True,
        user__is_staff=True, user__is_superuser=False,
    ).exclude(
        Exists(SchoolAdminMembership.objects.filter(user_id=OuterRef("user_id")).exclude(school=school))
        | Exists(SchedulingMembership.objects.filter(user_id=OuterRef("user_id")))
        | Exists(LessonTeacher.objects.filter(login_user_id=OuterRef("user_id")).exclude(profile=profile))
    ).order_by("user__username")
    candidates = list(owners)
    for candidate in candidates:
        if str(candidate.user_id) == requested:
            # Lock only the chosen membership and login. Re-read affiliations in a
            # fresh statement after waiting for concurrent account writers.
            chosen = owners.filter(pk=candidate.pk, user_id=candidate.user_id)
            if not chosen.select_for_update().first():
                return []
            return list(chosen)
    return candidates


class FeatureForm(forms.ModelForm):
    capabilities = forms.MultipleChoiceField(
        label="Available features", choices=CAPABILITIES.items(), required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = SchedulingProfile
        fields = ["capabilities"]

    def clean_capabilities(self):
        selected = self.cleaned_data["capabilities"]
        validate_capabilities(selected)
        validate_removal(self.instance, selected)
        return [key for key in CAPABILITIES if key in selected]


def operator_profile(user, slug):
    if not user.is_authenticated or not user.is_active or not user.is_superuser:
        raise Http404("Page not found")
    return require_access(user, slug, "setup.edit")[0]


def feature_form(profile, data=None):
    return protect_edit(FeatureForm(data, instance=profile), profile)


@transaction.atomic
def save_features(user, slug, data):
    profile = operator_profile(user, slug)
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    profile = operator_profile(user, slug)
    before = model_to_dict(profile)
    form = feature_form(profile, data)
    if form.is_valid():
        profile = form.save(commit=False)
        # Do not leave latent on-switches behind after a permitted removal.
        if "lessons" not in profile.capabilities:
            profile.lessons_enabled = False
        if "reservations" not in profile.capabilities:
            profile.native_reservations_enabled = False
        profile.save(update_fields=["capabilities", "lessons_enabled", "native_reservations_enabled"])
        _audit(user, profile, profile, before, "change")
    return form
