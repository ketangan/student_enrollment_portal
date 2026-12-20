"""Audited feature grants; normal workspace owners cannot grant themselves products."""

from django import forms
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.forms.models import model_to_dict
from django.http import Http404
from django.utils import timezone

from .access import ROLE_PERMISSIONS, require_access
from .capabilities import CAPABILITIES, validate_capabilities, validate_removal
from .editing import protect_edit
from .models import (BookingMessage, LessonSeries, Location, Offering, Reservation, Room,
                     SchedulingMembership, SchedulingProfile, TrialIntake)
from .school_navigation import INVENTORY_FLAG
from .setup import _audit


WORKFLOW_SWITCHES = (
    "native_reservations_enabled", "lessons_enabled", "calendar_enabled", "message_preview_enabled",
    "party_notifications_enabled", "workshop_notifications_enabled", "appointment_reminders_enabled",
    "payment_confirmations_enabled", "refund_confirmations_enabled",
)


def _servicing_hold(profile):
    """Explain the hold without reading customer data or contacting a provider."""
    from core.payments.models import PaymentAttempt, PaymentOrder, Refund

    orders = PaymentOrder.objects.filter(school_id=profile.school_id, purpose__in=("booking", "lesson_booking"))
    checks = {
        "reservations and receipt links": Reservation.objects.filter(profile=profile),
        "lessons and rosters": LessonSeries.objects.filter(profile=profile),
        "trial links": TrialIntake.objects.filter(lead__school_id=profile.school_id, expires_at__gt=timezone.now()),
        "bookings with payment history or balances": orders,
        "unfinished checkouts": orders.filter(attempts__state__in=PaymentAttempt.ACTIVE),
        "pending refunds": orders.filter(attempts__refunds__state__in=Refund.ACTIVE),
        "booking messages": BookingMessage.objects.filter(profile=profile),
    }
    # Locations, rooms and team assignments are retained setup. Any other
    # linked data (including new kinds) requires a servicing review.
    linked = Q()
    for model, key in ((SchedulingProfile, "pk"), (Location, "profile_id")):
        for relation in model._meta.related_objects:
            if relation.related_model in (SchedulingMembership, Location, Room):
                continue
            if relation.related_model in (Reservation, LessonSeries, BookingMessage) and model is SchedulingProfile:
                continue
            lookup = f"{relation.field.name}__{key}"
            linked |= Q(Exists(relation.related_model._base_manager.filter(**{lookup: OuterRef("pk")})))
    checks["other saved scheduling records"] = SchedulingProfile.objects.filter(linked, pk=profile.pk)
    results = SchedulingProfile.objects.filter(pk=profile.pk).values_list(
        *(Exists(query) for query in checks.values())).get()
    reasons = [label for label, found in zip(checks, results) if found]
    if reasons:
        return "Keep access unchanged for servicing review: " + ", ".join(reasons) + "."
    return ""


def workspace_hold(profile, navigation):
    """Block transitions which could interrupt servicing or restart intake."""
    school = profile.school
    if not school.is_active or school.is_access_expired or school.trial_pending_activation:
        return "Resolve account or trial restrictions before changing scheduling access."
    hold = _servicing_hold(profile)
    if hold:
        return hold
    if navigation["simplified"] and navigation["public_page_enabled"]:
        return "Changing access would also change the public school page. Review publication first."
    if (set(profile.capabilities) - {"lessons"} or profile.notification_preferences
            or any(getattr(profile, switch) for switch in WORKFLOW_SWITCHES)):
        return "This workspace has configured workflows. Keep access unchanged and review intake separately."
    if school.feature_flags.get(INVENTORY_FLAG) is not False:
        return "This setup step requires Inventory explicitly off. Review existing access separately."
    return ""


def workspace_team(profile, requested):
    """Return saved roles and scopes in stable order, including paused accounts."""
    members = profile.memberships.select_related("user").prefetch_related("locations").order_by("user_id")
    if requested not in (None, "keep"):
        members = members.select_for_update()
    return list(members)


def valid_workspace_team(team, locations):
    owner = False
    for member in team:
        if not member.is_active or not member.user.is_active:
            continue
        if member.role not in ROLE_PERMISSIONS or member.user.is_superuser:
            return False
        if not member.all_locations:
            if not member.locations.all() or any(loc.pk not in locations for loc in member.locations.all()):
                return False
        elif member.role == SchedulingMembership.Role.OWNER:
            owner = True
    return owner


def first_owners(profile, requested):
    """Never infer a new scheduling role for a team that already exists."""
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
        added = set(selected) - set(self.instance.capabilities)
        if ("lessons" in added and self.instance.lessons_enabled
                or "reservations" in added and self.instance.native_reservations_enabled
                or added - {"lessons", "integrations"} and Offering.objects.filter(
                    location__profile=self.instance, is_published=True).exists()):
            raise forms.ValidationError("Review existing publication and intake settings before enabling this workflow.")
        return [key for key in CAPABILITIES if key in selected]


def operator_profile(user, slug):
    if not user.is_authenticated or not user.is_active or not user.is_superuser:
        raise Http404("Page not found")
    return require_access(user, slug, "setup.edit")[0]


def feature_form(profile, data=None):
    school = profile.school
    if not school.is_active or school.is_access_expired or school.trial_pending_activation:
        raise Http404("Page not found")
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
