"""Shared login policy for the two team editors, not for local role changes."""
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Value
from django.http import Http404
from django.shortcuts import get_object_or_404

from core.models import SchoolAdminMembership
from core.services.school_permissions import get_school_membership
from scheduling.access import has_permission, require_access
from scheduling.capabilities import has_capability
from scheduling.models import LessonTeacher, SchedulingMembership


def _editable_accounts(actor, school):
    accounts = get_user_model().objects.filter(is_active=True)
    if not actor.is_active:
        return accounts.none()
    if actor.is_superuser:
        return accounts

    # Inactive grants count: a later reactivation must not inherit redirected recovery.
    enrollment = SchoolAdminMembership.objects.filter(user_id=OuterRef("pk"))
    booking = SchedulingMembership.objects.filter(user_id=OuterRef("pk"))
    uncovered_instructors = LessonTeacher.objects.filter(login_user_id=OuterRef("pk"))
    uncovered_enrollment, uncovered_booking = enrollment, booking
    membership = get_school_membership(actor, school)
    if (actor.is_staff and membership and membership.has_role("owner")
            and school.is_active and (school.is_demo or not school.is_access_expired)):
        uncovered_enrollment = enrollment.exclude(school=school, is_active=True)
    try:
        profile, role = require_access(actor, school.slug, "access.view")
    except Http404:
        pass
    else:
        uncovered_booking = booking.exclude(profile=profile, is_active=True)
        if profile.lessons_enabled and has_capability(profile, "lessons") and has_permission(role, "setup.edit"):
            uncovered_instructors = uncovered_instructors.exclude(profile=profile, is_active=True)

    # Linking an existing username can restrict edits, never authorize them.
    # Require a separate team membership. Only Enrollment normally sets is_staff.
    return (accounts.filter(is_superuser=False)
            .filter(Exists(enrollment) | Exists(booking))
            .exclude(Exists(uncovered_enrollment) | Exists(uncovered_booking))
            .exclude(Exists(uncovered_instructors))
            .exclude(~Exists(enrollment), is_staff=True)
            .exclude(groups__isnull=False)
            .exclude(user_permissions__isnull=False))


def _other_owner(actor, user_id):
    # A login has one recovery address even if the two teams assign different roles.
    if actor.is_superuser:
        return Value(False)
    return (
        Exists(SchoolAdminMembership.objects.filter(user_id=user_id, role="owner").exclude(user=actor))
        | Exists(SchedulingMembership.objects.filter(user_id=user_id, role="owner").exclude(user=actor))
    )


def team_with_identity_access(members, actor, school):
    editable = _editable_accounts(actor, school).filter(pk=OuterRef("user_id"))
    return members.select_related("user", "created_by").annotate(
        can_edit_identity=Exists(editable), is_other_owner=_other_owner(actor, OuterRef("user_id")),
    )


def locked_team_account(actor, school, member, *, action):
    """Call inside the membership transaction. Never trust rendered permissions."""
    account = get_object_or_404(get_user_model().objects.select_for_update(), pk=member.user_id)
    allowed = _editable_accounts(actor, school).filter(pk=account.pk)
    if action == "email":
        allowed = allowed.exclude(_other_owner(actor, OuterRef("pk")))
    elif action != "name":
        raise Http404
    if not allowed.exists():
        raise Http404
    return account
