"""
Ops portal views — /ops/ prefix, superuser-only.
"""
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, FloatField, Max, Prefetch, Q, Value
from django.db.models.functions import Cast, NullIf
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.crypto import constant_time_compare

from core.models import AdminAuditLog, DemoAccessToken, Lead, OnboardingChecklistItem, OpsError, OpsIncident, School, SchoolAdminMembership, Submission
from core.services import outreach_clicks
from core.services.audit_display import ROUTINE_PAGES, login_device, school_edit_diff
from core.services.audit_targets import VERBS, audit_rows, target_search, with_audit_targets
from core.services.feature_flags import SCHOOL_EMAIL_FLAG
from core.services.demo_access import expire_login_links_after_email_change
from core.services.portal_environment import (
    school_environment, scope_audit, scope_schools, scope_users, scope_incidents, scope_form_choices,
)
from core.services.mock_template_sources import (
    MockTemplateSourceError,
    fetch_mock_template_source,
    get_mock_template_source,
    list_mock_template_sources,
)


def ops_required(view_func):
    """Decorator: must be authenticated superuser, else redirect to login."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            from django.urls import reverse
            return redirect(f"/login/?next={request.path}")
        if not request.user.is_superuser:
            return redirect(f"/login/?next={request.path}")
        return view_func(request, *args, **kwargs)
    return wrapper


def _log(request, action, model_label, object_id, object_repr, extra=None):
    AdminAuditLog.objects.create(
        actor=request.user,
        action=action,
        model_label=model_label,
        object_id=str(object_id),
        object_repr=object_repr,
        extra=extra or {},
    )


# ── Dashboard ─────────────────────────────────────────────────────────────────

@ops_required
def ops_dashboard_view(request):
    now = timezone.now()
    seven_days = now + timezone.timedelta(days=7)

    schools = scope_schools(School.objects.all(), request)
    total_schools = schools.count()
    active_schools = schools.filter(is_active=True).count()
    inactive_schools = total_schools - active_schools

    trial_schools = schools.filter(plan="trial", is_active=True, trial_started_at__isnull=False)
    expiring_soon = []
    expired = []
    for school in trial_schools:
        ends = school.trial_ends_at
        if ends is None:
            continue
        if ends <= now:
            expired.append(school)
        elif ends <= seven_days:
            expiring_soon.append(school)

    expiring_soon.sort(key=lambda s: s.trial_ends_at)
    expired.sort(key=lambda s: s.trial_ends_at, reverse=True)

    total_users = scope_users(User.objects.filter(is_active=True), request).count()

    recent_schools = schools.order_by("-created_at")[:5]

    recent_activity = (
        scope_audit(AdminAuditLog.objects, request)
        .select_related("actor")
        .order_by("-created_at")[:15]
    )

    return render(request, "ops/dashboard.html", {
        "active_nav": "dashboard",
        "total_schools": total_schools,
        "active_schools": active_schools,
        "inactive_schools": inactive_schools,
        "expiring_soon": expiring_soon,
        "expired_trials": expired,
        "total_users": total_users,
        "recent_schools": recent_schools,
        "recent_activity": recent_activity,
    })


# -- Website mocks -------------------------------------------------------------

@ops_required
def ops_mocks_view(request):
    return render(request, "ops/mocks.html", {
        "active_nav": "mocks",
        "mocks_url": settings.MOCKS_PORTAL_URL,
        "mock_template_sources": list_mock_template_sources(),
        "mock_template_sheet_url": settings.MOCK_TEMPLATE_SHEET_URL,
    })


@ops_required
def ops_mock_template_detail_view(request, source_id):
    try:
        source = get_mock_template_source(source_id)
    except MockTemplateSourceError as exc:
        raise Http404(str(exc)) from exc
    try:
        fetched = fetch_mock_template_source(source)
        source_text = fetched["content"]
    except MockTemplateSourceError as exc:
        messages.error(request, str(exc))
        source_text = ""
    return render(request, "ops/mock_template_detail.html", {
        "active_nav": "mocks",
        "mocks_url": settings.MOCKS_PORTAL_URL,
        "mock_template_sources": list_mock_template_sources(),
        "mock_template_sheet_url": settings.MOCK_TEMPLATE_SHEET_URL,
        "source": source,
        "source_text": source_text,
    })


# ── Schools list + create ─────────────────────────────────────────────────────

def _school_admin_url(school, has_enrollment_members):
    from core.services.url_builder import app_reverse, demo_reverse

    profile = getattr(school, "scheduling_profile", None)
    destination = "scheduling:workspace" if profile and profile.enabled and not has_enrollment_members else "school_dashboard"
    build_url = demo_reverse if school.is_demo else app_reverse
    return build_url(destination, kwargs={"school_slug": school.slug})


@ops_required
def ops_schools_list_view(request):
    from core.services.feature_flags import PLAN_CHOICES

    # The superadmin directory is cross-environment; records open on their own host.
    qs = School.objects.select_related("scheduling_profile").annotate(
        submission_count=Count("submissions", distinct=True),
        lead_count=Count("leads", distinct=True),
        member_count=Count("admin_memberships", distinct=True),
    ).order_by("-created_at")

    q = request.GET.get("q", "").strip()
    plan_filter = request.GET.get("plan", "").strip()
    status_filter = request.GET.get("status", "").strip()
    environment_filter = request.GET.get("environment", "").strip()
    if environment_filter not in {"demo", "production"}:
        environment_filter = ""
    if environment_filter:
        qs = qs.filter(is_demo=environment_filter == "demo")

    if q:
        qs = qs.filter(Q(display_name__icontains=q) | Q(slug__icontains=q))
    if plan_filter:
        qs = qs.filter(plan=plan_filter)
    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "inactive":
        qs = qs.filter(is_active=False)

    from core.services.url_builder import app_reverse, demo_reverse
    schools = list(qs)
    for school in schools:
        build_url = demo_reverse if school.is_demo else app_reverse
        school.ops_detail_url = build_url("ops_school_detail", kwargs={"slug": school.slug})
        school.admin_url = _school_admin_url(school, school.member_count)

    return render(request, "ops/schools_list.html", {
        "active_nav": "schools",
        "schools": schools,
        "environment_filter": environment_filter,
        "q": q,
        "plan_filter": plan_filter,
        "status_filter": status_filter,
        "plan_choices": PLAN_CHOICES,
    })


@ops_required
@sensitive_post_parameters()
def ops_school_create_view(request):
    from core.forms_ops import OpsSchoolCreateForm
    from core.services.ops_access import plan_options

    if request.method == "POST":
        form = OpsSchoolCreateForm(request.POST)
        if form.is_valid():
            school = form.save(commit=False)
            from core.services.portal_environment import request_environment
            if request_environment(request):
                school.is_demo = request_environment(request) == "demo"
            school.save()
            _log(request, "add", "core.school", school.pk, str(school),
                 {"name": "create_school", "slug": school.slug, "plan": school.plan})
            messages.success(request, f"School '{school.display_name or school.slug}' created.")
            return redirect("ops_school_detail", slug=school.slug)
    else:
        form = OpsSchoolCreateForm()

    return render(request, "ops/school_form.html", {
        "active_nav": "schools",
        "form": form,
        "form_title": "New school",
        "plan_options": plan_options(),
        "submit_label": "Create school",
    })


# ── School detail + edit ──────────────────────────────────────────────────────

@ops_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def ops_school_access(request, slug):
    from core.forms_school_flags import SchoolAccessForm
    from core.services.ops_access import access_summary
    from scheduling.models import SchedulingMembership, SchedulingProfile

    schools = scope_schools(School.objects.all(), request)
    posting = request.method == "POST"
    if posting:
        # Setup and booking writers lock the profile before the school.
        SchedulingProfile.objects.select_for_update().filter(
            school__in=schools.filter(slug=slug)
        ).values_list("pk", flat=True).first()
    school = get_object_or_404(schools.select_for_update() if posting else schools, slug=slug)
    summary = access_summary(school)
    form = None
    preview = False
    if posting or request.GET.get("edit") == "1":
        form = SchoolAccessForm(school, request.user, request.POST if posting else None,
                                schedule=summary["schedule"])
    if posting:
        action = request.POST.get("action")
        if action not in {"preview", "confirm"}:
            return HttpResponseBadRequest("Review changes before saving.")
        if not constant_time_compare(request.POST.get("revision", ""), form.revision):
            messages.error(request, "School access changed. Reopen the editor to review current settings.")
            return redirect("ops_school_access", slug=slug)
        if form.is_valid():
            if not form.changes:
                form.add_error(None, "No changes to review.")
            elif action == "preview":
                preview = True
            elif not constant_time_compare(request.POST.get("approval", ""), form.approval):
                form.add_error(None, "The proposal changed. Review changes again before saving.")
            else:
                school.feature_flags = form.flags
                if "scheduling_enabled" in form.changes:
                    profile = summary["schedule"]["profile"]
                    if form.initial_owner:
                        SchedulingMembership.objects.create(
                            profile=profile, user=form.workspace_owner, created_by=request.user,
                            role=SchedulingMembership.Role.OWNER, all_locations=True,
                        )
                    profile.enabled = form.changes["scheduling_enabled"]["new"]
                    profile.save(update_fields=["enabled"])
                elif "scheduling_profile" in form.changes:
                    _, created = SchedulingProfile.objects.get_or_create(school=school)
                    if not created:
                        messages.error(request, "A scheduling workspace already exists. Review School access again.")
                        return redirect("ops_school_access", slug=slug)
                    school.save(update_fields=["feature_flags"])
                else:
                    school.plan = form.cleaned_data["plan"]
                    school.save(update_fields=["plan", "feature_flags", "trial_started_at"])
                _log(request, "change", "core.school", school.pk, str(school), {
                    "name": "edit_school", "reason": form.cleaned_data["reason"], "changes": form.changes,
                })
                messages.success(request, "School access updated.")
                return redirect("ops_school_access", slug=slug)
    return render(request, "ops/school_access.html", {
        "school": school, "active_nav": "schools", **summary,
        "form": form, "preview": preview,
    })


@ops_required
@require_POST
@transaction.atomic
def ops_school_email_delivery(request, slug):
    school = get_object_or_404(scope_schools(School.objects.select_for_update(), request), slug=slug)
    confirmation = request.POST.getlist("confirm")
    if confirmation not in (["pause"], ["resume"]):
        return HttpResponseBadRequest("Confirm the email delivery change.")
    enabled = confirmation == ["resume"]
    previous = school.features.email_notifications_enabled
    if enabled != previous:
        school.feature_flags = {**school.feature_flags, SCHOOL_EMAIL_FLAG: enabled}
        school.save(update_fields=["feature_flags"])
        _log(request, "change", "core.school", school.pk, str(school), {
            "name": "edit_school",
            "changes": {"feature_flags": {SCHOOL_EMAIL_FLAG: {"old": previous, "new": enabled}}},
        })
        messages.success(request, "School email delivery resumed." if enabled else "School email delivery paused.")
    return redirect(reverse("ops_school_detail", args=[slug]) + "#school-email")


@ops_required
@sensitive_post_parameters()
def ops_school_detail_view(request, slug):
    from core.forms_ops import OpsSchoolEditForm
    from core.views_school_pricing import school_pricing_context
    from django.http import HttpResponseBase

    school = get_object_or_404(School, slug=slug)
    from scheduling.calendar_settings import settings_context as calendar_settings_context
    booking_calendar = calendar_settings_context(request, school)
    if isinstance(booking_calendar, HttpResponseBase):
        return booking_calendar
    from core.payments.settings import settings_context
    booking_payments = settings_context(request, school)
    if isinstance(booking_payments, HttpResponseBase):
        return booking_payments
    subscription_pricing = school_pricing_context(request, school)
    if isinstance(subscription_pricing, HttpResponseBase):
        return subscription_pricing

    if request.method == "POST" and request.POST.get("action") not in {"validate", "publish", "save_booking_provider", "save_booking_calendar"}:
        with transaction.atomic():
            # A blank replacement must retain the latest saved value, even across edits.
            school = get_object_or_404(School.objects.select_for_update(), pk=school.pk)
            form = OpsSchoolEditForm(request.POST, instance=school)
            if form.is_valid():
                form.save()
                changed = school_edit_diff(form)
                _log(request, "change", "core.school", school.pk, str(school),
                     {"name": "edit_school", "changes": changed})
                messages.success(request, "School updated.")
                return redirect("ops_school_detail", slug=school.slug)
    else:
        form = OpsSchoolEditForm(instance=school)

    members = school.admin_memberships.select_related("user").all()
    recent_audit = scope_audit(AdminAuditLog.objects, request).filter(
        model_label="core.school", object_id=str(school.pk)
    ).order_by("-created_at")[:20]

    from core.models import Submission, Lead
    submission_count = Submission.objects.filter(school=school).count()
    lead_count = Lead.objects.filter(school=school).count()

    purpose = DemoAccessToken.PURPOSE_DEMO if school.is_demo else DemoAccessToken.PURPOSE_ONBOARDING
    demo_token = DemoAccessToken.objects.filter(school=school, purpose=purpose).select_related("recipient").order_by("-created_at").first()
    from core.services.url_builder import demo_reverse, app_reverse
    demo_link = (
        demo_reverse("demo_access", kwargs={"token": demo_token.token})
        if demo_token and demo_token.purpose == DemoAccessToken.PURPOSE_DEMO else None
    )
    onboarding_link = (
        app_reverse("demo_access", kwargs={"token": demo_token.token})
        if demo_token and demo_token.purpose == DemoAccessToken.PURPOSE_ONBOARDING else None
    )

    from core.services.onboarding import checklist_context, qr_base64
    launch_checklist = checklist_context(school)

    enrollment_url = app_reverse("apply", kwargs={"school_slug": school.slug})
    iframe_snippet = (
        f'<iframe src="{enrollment_url}" width="100%" height="800" '
        f'frameborder="0" style="border:none;"></iframe>'
    )

    welcome_sent = AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(school.pk),
        extra__name="customer_welcome_email_sent",
    ).exists()
    from core.services.demo_access import eligible_members
    demo_destinations = [(key, label) for key, label in (("enrollment", "Enrollment"), ("scheduling", "Scheduling"))
        if school.is_demo and eligible_members(school, key).exists()]
    from core.services.portal_environment import deployment_environment
    return render(request, "ops/school_detail.html", {
        "active_nav": "schools",
        "school": school,
        "form": form,
        "subscription_pricing": subscription_pricing,
        "booking_payments": booking_payments,
        "booking_calendar": booking_calendar,
        "members": members,
        "recent_audit": recent_audit,
        "submission_count": submission_count,
        "lead_count": lead_count,
        "demo_token": demo_token,
        "demo_destinations": demo_destinations,
        "can_convert_in_place": deployment_environment() != "demo",
        "school_admin_url": _school_admin_url(school, bool(members)),
        "demo_link": demo_link,
        "onboarding_link": onboarding_link,
        **launch_checklist,
        "enrollment_url": enrollment_url,
        "iframe_snippet": iframe_snippet,
        "welcome_sent": welcome_sent,
    })


# ── School memberships ────────────────────────────────────────────────────────

@ops_required
@require_POST
def ops_school_member_add_view(request, slug):
    school = get_object_or_404(School, slug=slug)
    email = request.POST.get("email", "").strip().lower()

    if not email:
        messages.error(request, "Email is required.")
        return redirect("ops_school_detail", slug=slug)

    try:
        user = scope_users(User.objects.all(), request).get(email__iexact=email)
    except User.DoesNotExist:
        messages.error(request, f"No user found with email '{email}'. Create the user first.")
        return redirect("ops_school_detail", slug=slug)
    except User.MultipleObjectsReturned:
        messages.error(request, "More than one account uses this email. Give the intended account a unique email first.")
        return redirect("ops_school_detail", slug=slug)

    existing = SchoolAdminMembership.objects.filter(user=user, school=school).first()
    if existing:
        if existing.is_active:
            messages.warning(request, f"{email} is already a member of this school.")
        else:
            existing.is_active = True
            existing.role = "owner"
            existing.save(update_fields=["is_active", "role"])
            messages.success(request, f"{email} reactivated as owner.")
        return redirect("ops_school_detail", slug=slug)

    SchoolAdminMembership.objects.create(user=user, school=school, role="owner")
    _log(request, "add", "core.schooladminmembership", user.pk, f"{user.email} → {school.slug}",
         {"name": "add_member", "email": email, "school": slug})
    messages.success(request, f"{email} added as school admin.")
    return redirect("ops_school_detail", slug=slug)


@ops_required
@require_POST
def ops_school_member_remove_view(request, slug, user_id):
    school = get_object_or_404(School, slug=slug)
    membership = get_object_or_404(SchoolAdminMembership, school=school, user_id=user_id)
    email = membership.user.email
    membership.delete()
    _log(request, "delete", "core.schooladminmembership", user_id, f"{email} → {slug}",
         {"name": "remove_member", "email": email, "school": slug})
    messages.success(request, f"{email} removed.")
    return redirect("ops_school_detail", slug=slug)


# ── Users list + detail ───────────────────────────────────────────────────────

@ops_required
def ops_users_list_view(request):
    memberships = scope_schools(SchoolAdminMembership.objects.select_related("school"), request, "school__")
    qs = scope_users(User.objects.all(), request).prefetch_related(Prefetch("school_memberships", queryset=memberships)).order_by("-date_joined")

    q = request.GET.get("q", "").strip()
    role_filter = request.GET.get("role", "").strip()
    status_filter = request.GET.get("status", "").strip()

    if q:
        qs = qs.filter(
            Q(email__icontains=q) | Q(username__icontains=q) |
            Q(first_name__icontains=q) | Q(last_name__icontains=q)
        )
    if role_filter == "superuser":
        qs = qs.filter(is_superuser=True)
    elif role_filter == "staff":
        qs = qs.filter(is_staff=True, is_superuser=False)
    elif role_filter == "school_admin":
        qs = qs.filter(school_memberships__is_active=True).distinct()

    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "inactive":
        qs = qs.filter(is_active=False)

    return render(request, "ops/users_list.html", {
        "active_nav": "users",
        "users": qs,
        "q": q,
        "role_filter": role_filter,
        "status_filter": status_filter,
    })


@ops_required
@transaction.atomic
def ops_user_detail_view(request, user_id):
    from core.forms_ops import OpsUserEditForm

    users = scope_users(User.objects.all(), request)
    if request.method == "POST":
        # PostgreSQL cannot lock the DISTINCT rows in the portal scope query.
        users = User.objects.select_for_update().filter(pk__in=users.values("pk"))
    target_user = get_object_or_404(users, pk=user_id)

    if request.method == "POST":
        form = OpsUserEditForm(request.POST, instance=target_user)
        if form.is_valid():
            changed = {
                f: {"old": str(form.initial.get(f, "")), "new": str(form.cleaned_data[f])}
                for f in form.changed_data
            }
            form.save()
            if "email" in changed:
                expire_login_links_after_email_change(target_user)
            _log(request, "change", "auth.user", target_user.pk, str(target_user),
                 {"name": "edit_user", "changes": changed})
            messages.success(request, "User updated.")
            return redirect("ops_user_detail", user_id=target_user.pk)
    else:
        form = OpsUserEditForm(instance=target_user)

    membership = scope_schools(SchoolAdminMembership.objects.all(), request, "school__").filter(
        user=target_user, is_active=True
    ).select_related("school").first()

    logs = scope_audit(AdminAuditLog.objects, request).order_by("-created_at", "-pk")
    account = Q(model_label="auth.user", object_id=str(target_user.pk))
    attempts = Q(extra__name__in=["login_ok", "login_fail", "demo_access_fail"])
    recent_audit = logs.filter(account).exclude(attempts, extra__name__isnull=False)[:20]
    # Successful one-click logins have always targeted the link, not the user.
    login_history = logs.filter(
        (account & attempts) | Q(model_label="core.demoaccesstoken", extra__name="demo_access",
                                 actor_id=target_user.pk)
    )[:20]
    for event in login_history:
        event.login_method = "One-click" if event.extra["name"].startswith("demo_access") else "Password"
        event.login_success = event.extra["name"] in ("login_ok", "demo_access")
        event.device = login_device(event.user_agent)

    return render(request, "ops/user_detail.html", {
        "active_nav": "users",
        "target_user": target_user,
        "form": form,
        "membership": membership,
        "recent_audit": recent_audit,
        "login_history": login_history,
    })


@ops_required
def ops_user_create_view(request):
    from core.forms_ops import OpsUserCreateForm

    if request.method == "POST":
        form = scope_form_choices(OpsUserCreateForm(request.POST), request)
        if form.is_valid():
            user = form.save(commit=False)
            user.set_password(form.cleaned_data["password"])
            user.save()
            _log(request, "add", "auth.user", user.pk, str(user),
                 {"name": "create_user", "email": user.email})

            school = form.cleaned_data.get("school")
            if school:
                if SchoolAdminMembership.objects.filter(user=user, school=school).exists():
                    messages.warning(request, f"User already has a school assignment — skipped.")
                else:
                    SchoolAdminMembership.objects.create(user=user, school=school, role="owner")
                    _log(request, "add", "core.schooladminmembership", user.pk,
                         f"{user.email} → {school.slug}",
                         {"name": "add_member", "email": user.email, "school": school.slug})

            messages.success(request, f"User '{user.email or user.username}' created.")
            return redirect("ops_user_detail", user_id=user.pk)
    else:
        form = scope_form_choices(OpsUserCreateForm(), request)

    return render(request, "ops/user_form.html", {
        "active_nav": "users",
        "form": form,
        "form_title": "New user",
        "submit_label": "Create user",
    })


@ops_required
@require_POST
def ops_user_deactivate_view(request, user_id):
    target_user = get_object_or_404(scope_users(User.objects.all(), request), pk=user_id)
    if target_user.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("ops_user_detail", user_id=user_id)
    new_state = not target_user.is_active
    target_user.is_active = new_state
    target_user.save(update_fields=["is_active"])
    action_label = "activated" if new_state else "deactivated"
    _log(request, "change", "auth.user", target_user.pk, str(target_user),
         {"name": f"user_{action_label}", "email": target_user.email})
    messages.success(request, f"User {action_label}.")
    return redirect("ops_user_detail", user_id=user_id)


@ops_required
@require_POST
def ops_user_reset_password_view(request, user_id):
    target_user = get_object_or_404(scope_users(User.objects.all(), request), pk=user_id)
    new_password = request.POST.get("new_password", "").strip()
    confirm = request.POST.get("confirm_password", "").strip()

    if not new_password:
        messages.error(request, "Password cannot be blank.")
        return redirect("ops_user_detail", user_id=user_id)
    if len(new_password) < 8:
        messages.error(request, "Password must be at least 8 characters.")
        return redirect("ops_user_detail", user_id=user_id)
    if new_password != confirm:
        messages.error(request, "Passwords do not match.")
        return redirect("ops_user_detail", user_id=user_id)

    target_user.set_password(new_password)
    target_user.save(update_fields=["password"])
    _log(request, "change", "auth.user", target_user.pk, str(target_user),
         {"name": "reset_password", "email": target_user.email})
    messages.success(request, f"Password reset for {target_user.email or target_user.username}.")
    return redirect("ops_user_detail", user_id=user_id)


# ── Cross-school submissions ──────────────────────────────────────────────────

_OPS_PAGE_SIZE = 50


@ops_required
def ops_submissions_view(request):
    from core.views import STATUS_ENROLLED, STATUS_DECLINED

    scoped = scope_schools(Submission.objects.all(), request, "school__")
    qs = scoped.select_related("school").order_by("-created_at")

    school_filter = request.GET.get("school", "").strip()
    status_filter = request.GET.get("status", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    form_key_filter = request.GET.get("form_key", "").strip()

    if school_filter:
        qs = qs.filter(school__slug=school_filter)
    if status_filter:
        qs = qs.filter(status=status_filter)
    if date_from:
        try:
            from datetime import date
            qs = qs.filter(created_at__date__gte=date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            from datetime import date
            qs = qs.filter(created_at__date__lte=date.fromisoformat(date_to))
        except ValueError:
            pass
    if form_key_filter:
        qs = qs.filter(form_key=form_key_filter)

    total_count = qs.count()
    paginator = Paginator(qs, _OPS_PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    all_schools = scope_schools(School.objects.all(), request).order_by("display_name", "slug").values("slug", "display_name")
    status_choices = (
        scoped.values_list("status", flat=True)
        .distinct().order_by("status")
    )
    form_key_choices = (
        scoped.values_list("form_key", flat=True)
        .distinct().order_by("form_key")
    )

    return render(request, "ops/submissions.html", {
        "active_nav": "submissions",
        "page_obj": page_obj,
        "total_count": total_count,
        "all_schools": all_schools,
        "status_choices": status_choices,
        "form_key_choices": form_key_choices,
        "school_filter": school_filter,
        "status_filter": status_filter,
        "date_from": date_from,
        "date_to": date_to,
        "form_key_filter": form_key_filter,
    })


# ── Cross-school leads ────────────────────────────────────────────────────────

@ops_required
def ops_leads_view(request):
    from core.models import LEAD_STATUS_CHOICES, LEAD_SOURCE_CHOICES

    qs = scope_schools(Lead.objects.all(), request, "school__").select_related("school").order_by("-created_at")

    school_filter = request.GET.get("school", "").strip()
    status_filter = request.GET.get("status", "").strip()
    source_filter = request.GET.get("source", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    search_q = request.GET.get("q", "").strip()

    if school_filter:
        qs = qs.filter(school__slug=school_filter)
    if status_filter:
        qs = qs.filter(status=status_filter)
    if source_filter:
        qs = qs.filter(source=source_filter)
    if date_from:
        try:
            from datetime import date
            qs = qs.filter(created_at__date__gte=date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            from datetime import date
            qs = qs.filter(created_at__date__lte=date.fromisoformat(date_to))
        except ValueError:
            pass
    if search_q:
        qs = qs.filter(
            Q(name__icontains=search_q) | Q(email__icontains=search_q)
        )

    total_count = qs.count()
    paginator = Paginator(qs, _OPS_PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    all_schools = scope_schools(School.objects.all(), request).order_by("display_name", "slug").values("slug", "display_name")

    return render(request, "ops/leads.html", {
        "active_nav": "leads",
        "page_obj": page_obj,
        "total_count": total_count,
        "all_schools": all_schools,
        "lead_status_choices": LEAD_STATUS_CHOICES,
        "lead_source_choices": LEAD_SOURCE_CHOICES,
        "school_filter": school_filter,
        "status_filter": status_filter,
        "source_filter": source_filter,
        "date_from": date_from,
        "date_to": date_to,
        "search_q": search_q,
    })


# ── Cross-school reports ──────────────────────────────────────────────────────

@ops_required
def ops_reports_view(request):
    from core.views import STATUS_ENROLLED

    school_rows = list(
        scope_schools(School.objects.all(), request).annotate(
            sub_count=Count("submissions", distinct=True),
            lead_count=Count("leads", distinct=True),
            converted_lead_count=Count(
                "leads",
                filter=Q(leads__converted_submission__isnull=False),
                distinct=True,
            ),
            enrolled_count=Count(
                "submissions",
                filter=Q(submissions__status=STATUS_ENROLLED),
                distinct=True,
            ),
        ).order_by("-sub_count", "display_name")
    )

    for row in school_rows:
        # Lead→App: of the leads captured, what % converted to an application?
        row.lead_to_sub_rate = (
            round(row.converted_lead_count / row.lead_count * 100)
            if row.lead_count else None
        )
        row.sub_to_enrolled_rate = (
            round(row.enrolled_count / row.sub_count * 100) if row.sub_count else None
        )

    totals = {
        "schools": len(school_rows),
        "leads": sum(r.lead_count for r in school_rows),
        "converted_leads": sum(r.converted_lead_count for r in school_rows),
        "submissions": sum(r.sub_count for r in school_rows),
        "enrolled": sum(r.enrolled_count for r in school_rows),
    }
    totals["lead_to_sub_rate"] = (
        round(totals["converted_leads"] / totals["leads"] * 100)
        if totals["leads"] else None
    )
    totals["sub_to_enrolled_rate"] = (
        round(totals["enrolled"] / totals["submissions"] * 100)
        if totals["submissions"] else None
    )

    return render(request, "ops/reports.html", {
        "active_nav": "reports",
        "school_rows": school_rows,
        "totals": totals,
    })


# ── Demo access tokens ─────────────────────────────────────────────────────────

@ops_required
@require_POST
def ops_demo_token_generate_view(request, slug):
    school = get_object_or_404(School, slug=slug)
    from core.services.demo_access import generate_demo_link
    try:
        token = generate_demo_link(school, request.user, request.POST.get("destination") or None)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("ops_school_detail", slug=slug)
    _log(request, "action", "core.demoaccesstoken", token.pk, str(token),
         {"name": "generate_demo_token", "school": slug})
    messages.success(request, f"Demo link generated — expires {token.expires_at.strftime('%b %d, %Y')}.")
    return redirect("ops_school_detail", slug=slug)


# ── Onboarding: Convert Demo to Customer ─────────────────────────────────────

@ops_required
def ops_school_convert_view(request, slug):
    from core.services.feature_flags import ALL_PLANS, PLAN_CHOICES
    from core.services.onboarding import convert_demo_to_customer
    from core.services.url_builder import app_reverse

    school = get_object_or_404(School, slug=slug)
    sub_count = Submission.objects.filter(school=school).count()
    lead_count = Lead.objects.filter(school=school).count()

    ctx = {
        "active_nav": "schools",
        "school": school,
        "sub_count": sub_count,
        "lead_count": lead_count,
        "plan_choices": [(p, label) for p, label in PLAN_CHOICES if p != "trial" or True],
        "errors": [],
        "post": {},
        "conversion_result": None,
    }

    if request.method != "POST":
        return render(request, "ops/school_convert.html", ctx)

    admin_email = request.POST.get("admin_email", "").strip()
    admin_first_name = request.POST.get("admin_first_name", "").strip()
    admin_last_name = request.POST.get("admin_last_name", "").strip()
    plan = request.POST.get("plan", "trial").strip()
    trial_days_raw = request.POST.get("trial_days", str(school.trial_duration_days)).strip()
    delete_submissions = request.POST.get("delete_submissions") == "1"
    delete_leads = request.POST.get("delete_leads") == "1"

    errors = []
    if not admin_email or "@" not in admin_email:
        errors.append("Valid admin email is required.")
    if plan not in ALL_PLANS:
        errors.append(f"Invalid plan '{plan}'.")
    trial_days = None
    if plan == "trial":
        try:
            trial_days = int(trial_days_raw)
            if not (1 <= trial_days <= 365):
                raise ValueError
        except (ValueError, TypeError):
            errors.append("Trial days must be a number between 1 and 365.")

    if errors:
        ctx.update({"errors": errors, "post": request.POST})
        return render(request, "ops/school_convert.html", ctx)

    from django.core.exceptions import ValidationError
    try:
        result = convert_demo_to_customer(
            school=school, plan=plan, trial_days=trial_days,
            admin_email=admin_email, admin_first_name=admin_first_name,
            admin_last_name=admin_last_name, delete_submissions=delete_submissions,
            delete_leads=delete_leads, actor=request.user,
        )
    except ValidationError as exc:
        ctx.update({"errors": exc.messages, "post": request.POST})
        return render(request, "ops/school_convert.html", ctx)
    school.refresh_from_db()

    magic_link = app_reverse("demo_access", kwargs={"token": result["magic_token"].token})
    enrollment_url = app_reverse("apply", kwargs={"school_slug": school.slug})
    iframe_snippet = (
        f'<iframe src="{enrollment_url}" width="100%" height="800" '
        f'frameborder="0" style="border:none;"></iframe>'
    )

    ctx.update({
        "conversion_result": result,
        "magic_link": magic_link,
        "enrollment_url": enrollment_url,
        "iframe_snippet": iframe_snippet,
        "sub_count": Submission.objects.filter(school=school).count(),
        "lead_count": Lead.objects.filter(school=school).count(),
    })
    return render(request, "ops/school_convert.html", ctx)


# ── Onboarding: Checklist Toggle ──────────────────────────────────────────────

@ops_required
@require_POST
def ops_checklist_toggle_view(request, slug, item):
    school = get_object_or_404(School, slug=slug)
    if item not in OnboardingChecklistItem.ITEM_LABELS:
        messages.error(request, f"Unknown checklist item '{item}'.")
        return redirect("ops_school_detail", slug=slug)

    from core.services.onboarding import mark_checklist_item, unmark_checklist_item, validate_checklist_update
    from django.core.exceptions import ValidationError
    try:
        validate_checklist_update(school, item)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("ops_school_detail", slug=slug)
    obj, _ = OnboardingChecklistItem.objects.get_or_create(school=school, item=item)
    if obj.completed_at:
        unmark_checklist_item(school, item, request.user)
    else:
        mark_checklist_item(school, item, request.user)

    return redirect(reverse("ops_school_detail", kwargs={"slug": slug}) + "#go-live-checklist")


# ── Onboarding: Welcome Email ─────────────────────────────────────────────────

@ops_required
@require_POST
def ops_school_welcome_email_view(request, slug):
    school = get_object_or_404(School, slug=slug)
    from core.services.onboarding import send_welcome_email
    ok = send_welcome_email(school, request.user)
    if ok:
        messages.success(request, "Welcome email sent.")
    else:
        messages.error(request, "Failed to send welcome email. Check that an admin with an email address exists and that email is configured.")
    return redirect("ops_school_detail", slug=slug)


@ops_required
@require_POST
def ops_demo_token_extend_view(request, slug):
    school = get_object_or_404(School, slug=slug)
    token = DemoAccessToken.objects.filter(school=school).order_by("-created_at").first()
    if not token:
        messages.error(request, "No demo token exists for this school. Generate one first.")
        return redirect("ops_school_detail", slug=slug)
    base = max(token.expires_at, timezone.now())
    token.expires_at = base + timezone.timedelta(days=14)
    token.save(update_fields=["expires_at"])
    _log(request, "action", "core.demoaccesstoken", token.pk, str(token),
         {"name": "extend_demo_token", "school": slug,
          "new_expires_at": token.expires_at.isoformat()})
    messages.success(request, f"Demo link extended to {token.expires_at.strftime('%b %d, %Y')}.")
    return redirect("ops_school_detail", slug=slug)


# ── Activity tracking toggle ──────────────────────────────────────────────────

@ops_required
@require_POST
@transaction.atomic
def ops_activity_tracking_toggle_view(request, slug):
    school = get_object_or_404(scope_schools(School.objects.select_for_update(), request), slug=slug)
    previous = school.audit_level
    level = request.POST.get("level")
    name = "audit_level_updated"
    if level is None:  # Existing page-view toggle on older clients.
        level = "detailed" if previous != "detailed" else "standard" if school.audit_routine_checks else "essential"
        name = "activity_tracking_enabled" if level == "detailed" else "activity_tracking_disabled"
    if level not in {"essential", "standard", "detailed"}:
        return HttpResponseBadRequest("Invalid audit level.")
    if previous != level:
        school.activity_tracking_enabled = level == "detailed"
        if level != "detailed":
            school.audit_routine_checks = level == "standard"
        school.save(update_fields=["activity_tracking_enabled", "audit_routine_checks"])
        AdminAuditLog.objects.create(
            actor=request.user, action="action", model_label="core.school", object_id=str(school.pk),
            object_repr=str(school), changes={"audit_level": {"from": previous, "to": level}},
            extra={"name": name, "school_id": school.pk})
        messages.success(request, f"Audit logging set to {level} for {school.display_name or school.slug}.")
    return redirect("ops_school_detail", slug=slug)


# ── Audit log ─────────────────────────────────────────────────────────────────

@ops_required
def ops_errors_view(request):
    errors = scope_audit(OpsError.objects, request).select_related("school").order_by("-last_seen", "-pk")
    state = request.GET.get("state", "open")
    if state != "all":
        errors = errors.filter(resolved_at__isnull=state != "resolved")
    school = request.GET.get("school", "")
    if school:
        errors = errors.filter(school__slug=school)
    query = request.GET.get("q", "").strip()
    if query:
        try:
            reference = UUID(query)
        except ValueError:
            errors = errors.filter(Q(summary__icontains=query) | Q(screen__icontains=query)
                                   | Q(source__icontains=query) | Q(exception_type__icontains=query))
        else:
            errors = errors.filter(reference=reference)
    return render(request, "ops/errors.html", {
        "active_nav": "audit", "state": state, "selected_school": school, "query": query,
        "schools": scope_schools(School.objects.all(), request).order_by("display_name"),
        "page_obj": Paginator(errors, _OPS_PAGE_SIZE).get_page(request.GET.get("page")),
    })


@ops_required
@require_POST
@transaction.atomic
def ops_error_resolve_view(request, pk):
    group = get_object_or_404(scope_audit(OpsError.objects.select_for_update(), request), pk=pk)
    if not group.resolved_at:
        if request.POST.get("reference") != group.reference.hex:
            messages.warning(request, "This error happened again. Review the latest occurrence first.")
        else:
            group.resolved_at = timezone.now()
            group.resolved_by = request.user.get_username()
            group.save(update_fields=["resolved_at", "resolved_by"])
            AdminAuditLog.objects.create(
                actor=request.user, action="change", environment=group.environment,
                model_label="core.opserror", object_id=str(group.pk), object_repr=group.summary,
                extra={"name": "error_resolved", "error_reference": group.reference.hex,
                       "school_id": group.school_id})
            messages.success(request, "Marked resolved. A new occurrence will reopen it.")
    return redirect("ops_errors")


@ops_required
def ops_audit_log_view(request):
    scoped = scope_audit(AdminAuditLog.objects, request)
    qs = scoped.select_related("actor").order_by("-created_at", "-pk")
    schools = list(scope_schools(School.objects.all(), request).only(
        "slug", "display_name", "is_demo", "plan", "feature_flags").order_by("display_name", "slug"))
    school_filter = request.GET.get("school", "").strip()
    school = next((s for s in schools if s.slug == school_filter), None)
    if school_filter and not school:
        qs = qs.none()
    qs = with_audit_targets(qs, school)

    source_filter = request.GET.get("source", "").strip()
    if source_filter:
        qs = qs.filter(actor_type=source_filter)
    actor_filter = request.GET.get("actor", "").strip()
    action_filter = request.GET.get("action", "").strip()
    model_filter = request.GET.get("model", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    search_q = request.GET.get("q", "").strip()

    if actor_filter:
        qs = qs.filter(actor_username__icontains=actor_filter)
    if action_filter in VERBS or action_filter == "Event":
        qs = qs.filter(verb=action_filter)
    elif action_filter:
        qs = qs.filter(action=action_filter)
    if model_filter:
        models = Q(model_label__icontains=model_filter)
        if model_filter.lower() in ("submission", "core.submission"):
            models |= Q(extra__name="page_view", extra__page="submission_detail")
        qs = qs.filter(models)
    if date_from:
        try:
            from datetime import date
            qs = qs.filter(created_at__date__gte=date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            from datetime import date
            qs = qs.filter(created_at__date__lte=date.fromisoformat(date_to))
        except ValueError:
            pass
    if search_q == "page_view":
        qs = qs.filter(extra__name="page_view")
    elif search_q:
        qs = qs.filter(
            target_search(request, search_q)
            | Q(object_repr__icontains=search_q)
            | Q(actor_username__icontains=search_q)
            | Q(changes__action__icontains=search_q)
            | Q(extra__name__icontains=search_q)
            # Do not match hidden values in historical school edits.
            | (Q(extra__icontains=search_q) &
               (Q(extra__name__isnull=True) | ~Q(model_label="core.school", extra__name="edit_school")))
            | Q(path__icontains=search_q)
        )

    hide_routine = request.GET.get("hide_page_views") == "1" and search_q != "page_view"
    if hide_routine:
        # Negating a missing JSON key alone would lose unrelated audit events.
        qs = qs.exclude(extra__name="page_view", extra__page__in=ROUTINE_PAGES,
                        extra__name__isnull=False, extra__page__isnull=False)

    paginator = Paginator(qs, _OPS_PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    actor_choices = (
        scoped
        .exclude(actor_username="")
        .values_list("actor_username", flat=True)
        .distinct()
        .order_by("actor_username")
    )

    return render(request, "ops/audit_log.html", {
        "active_nav": "audit",
        "page_obj": page_obj,
        "total_count": paginator.count,
        "schools": schools,
        "school_filter": school_filter,
        "action_choices": [(verb, verb) for verb in (*VERBS, "Event")] + [
            (code, f"Recorded: {label}") for code, label in AdminAuditLog.ACTION_CHOICES if code == action_filter],
        "source_choices": AdminAuditLog.Source.choices,
        "source_filter": source_filter,
        "actor_choices": actor_choices,
        "actor_filter": actor_filter,
        "action_filter": action_filter,
        "model_filter": model_filter,
        "date_from": date_from,
        "date_to": date_to,
        "search_q": search_q,
        "hide_routine": hide_routine,
        "audit_rows": audit_rows(request, page_obj.object_list, schools),
    })


@ops_required
def ops_audit_clicks_view(request):
    search_q = request.GET.get("q", "").strip()
    gesture_filter = request.GET.get("gesture", "").strip()
    limit = request.GET.get("limit", outreach_clicks.DEFAULT_LIMIT)
    error = ""

    try:
        context = outreach_clicks.build_click_log_context(
            q=search_q,
            gesture_type=gesture_filter,
            limit=limit,
        )
    except outreach_clicks.OutreachClickLogError as exc:
        error = str(exc)
        context = {
            "rows": [],
            "total_count": 0,
            "sheet_total_count": 0,
            "q": search_q,
            "gesture_filter": gesture_filter,
            "gesture_choices": [],
            "limit": outreach_clicks.DEFAULT_LIMIT,
            "limit_options": outreach_clicks.LIMIT_OPTIONS,
            "source_tab": outreach_clicks.CLICK_LOG_VIEW_TAB,
        }

    context.update({
        "active_nav": "audit",
        "error": error,
        "loaded_at": timezone.localtime().strftime("%b %-d, %Y %H:%M:%S %Z"),
    })
    return render(request, "ops/audit_clicks.html", context)


@ops_required
@require_POST
def ops_audit_clicks_delete_view(request):
    selected_rows = request.POST.getlist("delete_rows")
    next_url = request.POST.get("next", "").strip()
    click_log_url = reverse("ops_audit_clicks")
    if next_url != click_log_url and not next_url.startswith(f"{click_log_url}?"):
        next_url = reverse("ops_audit_clicks")

    if not selected_rows:
        messages.warning(request, "Select at least one click row to delete.")
        return redirect(next_url)

    try:
        result = outreach_clicks.delete_click_log_rows(selected_rows)
    except outreach_clicks.OutreachClickLogError as exc:
        messages.error(request, str(exc))
        return redirect(next_url)

    if result.deleted:
        _log(
            request,
            "delete",
            "google_sheets.click_log",
            "bulk",
            f"{result.deleted} outreach click row{'' if result.deleted == 1 else 's'}",
            {
                "name": "outreach_click_rows_deleted",
                "deleted": result.deleted,
                "skipped": result.skipped,
            },
        )
        messages.success(
            request,
            f"Deleted {result.deleted} click row{'' if result.deleted == 1 else 's'} from Google Sheets.",
        )
    if result.skipped:
        messages.warning(
            request,
            f"Skipped {result.skipped} row{'' if result.skipped == 1 else 's'} that could not be safely deleted.",
        )
    for error in result.errors[:3]:
        messages.warning(request, error)

    return redirect(next_url)


# ── Incident Log ──────────────────────────────────────────────────────────────

@ops_required
def ops_incidents_list_view(request):
    qs = scope_incidents(OpsIncident.objects.all(), request).select_related("affected_school", "affected_user", "created_by")

    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    severity_filter = request.GET.get("severity", "").strip()

    if q:
        qs = qs.filter(
            Q(title__icontains=q) | Q(symptoms__icontains=q) |
            Q(root_cause__icontains=q) | Q(resolution__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status=status_filter)
    if severity_filter:
        qs = qs.filter(severity=severity_filter)

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(request, "ops/incidents_list.html", {
        "active_nav": "incidents",
        "page_obj": page_obj,
        "q": q,
        "status_filter": status_filter,
        "severity_filter": severity_filter,
        "status_choices": OpsIncident.STATUS_CHOICES,
        "severity_choices": OpsIncident.SEVERITY_CHOICES,
        "total_count": qs.count(),
    })


@ops_required
def ops_incident_detail_view(request, pk):
    incident = get_object_or_404(scope_incidents(OpsIncident.objects.all(), request), pk=pk)
    return render(request, "ops/incident_detail.html", {
        "active_nav": "incidents",
        "incident": incident,
    })


@ops_required
def ops_incident_create_view(request):
    from core.forms_ops import OpsIncidentForm
    if request.method == "POST":
        form = scope_form_choices(OpsIncidentForm(request.POST), request)
        if form.is_valid():
            incident = form.save(commit=False)
            incident.created_by = request.user
            incident.save()
            messages.success(request, "Incident logged.")
            return redirect("ops_incident_detail", pk=incident.pk)
    else:
        # Pre-fill occurred_at with now
        form = scope_form_choices(OpsIncidentForm(initial={"occurred_at": timezone.now().strftime("%Y-%m-%dT%H:%M")}), request)
    return render(request, "ops/incident_form.html", {
        "active_nav": "incidents",
        "form": form,
        "form_title": "Log incident",
        "submit_label": "Save incident",
    })


@ops_required
def ops_incident_edit_view(request, pk):
    from core.forms_ops import OpsIncidentForm
    incident = get_object_or_404(scope_incidents(OpsIncident.objects.all(), request), pk=pk)
    if request.method == "POST":
        form = scope_form_choices(OpsIncidentForm(request.POST, instance=incident), request)
        if form.is_valid():
            form.save()
            messages.success(request, "Incident updated.")
            return redirect("ops_incident_detail", pk=incident.pk)
    else:
        form = scope_form_choices(OpsIncidentForm(instance=incident), request)
    return render(request, "ops/incident_form.html", {
        "active_nav": "incidents",
        "form": form,
        "incident": incident,
        "form_title": "Edit incident",
        "submit_label": "Save changes",
    })


# ── AI Diagnostics ────────────────────────────────────────────────────────────

_DIAGNOSTICS_SYSTEM = """You are a senior Django/PostgreSQL engineer who knows the Pontora student enrollment portal codebase deeply. Analyze production issues from logs, emails, or error messages and return a structured diagnosis.

CODEBASE CONTEXT:
- Django 6.0, PostgreSQL 15, Python 3.12, deployed on Render
- Multi-tenant: school slug → YAML config → DB queryset scoping via SchoolContext
- Auth: EmailBackend (email lookup first) → ModelBackend (username fallback). Sessions: 2-week default, DB-backed.
- Key models: School, Submission, DraftSubmission (unique_active_draft_per_lead constraint), Lead, SchoolAdminMembership, AdminAuditLog, OpsIncident
- Services: billing_stripe.py (Stripe), notifications.py (Resend/SMTP), validation.py, config_loader.py (YAML)
- Email: django-anymail (Resend) default, per-school SMTP override via get_school_email_connection()
- Rate limiting: 10 login attempts/min per IP via django-ratelimit
- Deploy process: migrate → ensure_superuser → gunicorn. Each deploy ~12s downtime.
- Login audit: every attempt (success + failure) logged to AdminAuditLog with IP and username_attempted

Respond with EXACTLY these sections, no extras:

## WHAT HAPPENED
One-sentence plain-English summary.

## ROOT CAUSE
Specific technical reason.

## CONFIDENCE
High / Medium / Low — brief reason.

## IMMEDIATE ACTION
What to do right now (shell commands, ops portal steps, etc).

## PERMANENT FIX
Code or config change to prevent recurrence.

## SIMILAR PAST INCIDENTS
Reference any prior incidents from the list provided that match this pattern, or "None identified."

## NEEDS MORE INFO
What logs, DB queries, or user reports would reduce uncertainty. If nothing, say "None."
"""


@ops_required
def ops_diagnostics_view(request):
    from django.conf import settings as django_settings

    result = None
    error = None
    form_input = ""
    extra_instructions = ""
    selected_school_id = ""
    recent_incidents = []
    schools = scope_schools(School.objects.all(), request).only("pk", "display_name", "slug").order_by(
        "display_name", "slug"
    )

    if request.method == "POST":
        form_input = request.POST.get("input_text", "").strip()
        extra_instructions = request.POST.get("extra_instructions", "").strip()
        selections = request.POST.getlist("affected_school")
        selected_school_id = selections[0] if len(selections) == 1 else ""
        # Accept only one exact choice from the same scoped list as the dropdown.
        school = None
        if selected_school_id:
            school = next((s for s in schools if str(s.pk) == selected_school_id), None)

        if len(selections) > 1 or (selected_school_id and school is None):
            error = "Choose one available school or leave the school blank."
        elif not form_input:
            error = "Paste something to analyze first."
        elif not django_settings.ANTHROPIC_API_KEY:
            error = "ANTHROPIC_API_KEY is not configured."
        else:
            user_prompt = form_input
            if school is not None:
                recent_incidents = scope_incidents(OpsIncident.objects.all(), request).filter(
                    affected_school=school
                ).order_by("-occurred_at", "-pk")[:8]
                recent_logs = scope_audit(AdminAuditLog.objects, request).filter(
                    environment=school_environment(school), model_label="core.school", object_id=str(school.pk)
                ).order_by("-created_at", "-pk")[:15]
                lines = ["RECENT INCIDENTS FOR PATTERN MATCHING:"]
                for inc in recent_incidents:
                    line = f"- [{inc.severity.upper()}] {inc.title} ({inc.occurred_at:%Y-%m-%d})"
                    if inc.root_cause:
                        line += f": {inc.root_cause[:120]}"
                    lines.append(line)
                if not recent_incidents:
                    lines.append("No prior incidents recorded.")
                if recent_logs:
                    lines.append("\nRECENT AUDIT LOG (school context):")
                    lines.extend(f"{log.created_at:%Y-%m-%d %H:%M} | {log.human_summary}" for log in recent_logs)
                lines.append(f"\nLOG / EMAIL / ERROR TO ANALYZE:\n{form_input}")
                if extra_instructions:
                    lines.append(f"\nADDITIONAL INSTRUCTIONS FROM OPERATOR:\n{extra_instructions}")
                user_prompt = "\n".join(lines)

            try:
                import anthropic
                client = anthropic.Anthropic(api_key=django_settings.ANTHROPIC_API_KEY)
                msg = client.messages.create(
                    model="claude-sonnet-5",
                    max_tokens=1500,
                    system=_DIAGNOSTICS_SYSTEM,
                    messages=[{"role": "user", "content": user_prompt}],
                )
                result = next((b.text for b in msg.content if hasattr(b, "text")), "")
            except Exception:
                error = "Analysis is unavailable. Please try again later."

    # Render API availability
    render_api_key = getattr(django_settings, "RENDER_API_KEY", "") or ""
    render_service_id = getattr(django_settings, "RENDER_SERVICE_ID", "") or ""
    render_available = bool(render_api_key and render_service_id)

    return render(request, "ops/diagnostics.html", {
        "active_nav": "diagnostics",
        "schools": schools,
        "recent_incidents": recent_incidents,
        "result": result,
        "error": error,
        "form_input": form_input,
        "extra_instructions": extra_instructions,
        "selected_school_id": selected_school_id,
        "render_available": render_available,
    })


@ops_required
def ops_fetch_render_logs_view(request):
    """Fetch recent Render service logs and return as plain text."""
    import json
    import urllib.request
    import urllib.error
    from datetime import datetime, timedelta, timezone as dt_tz
    from django.conf import settings as django_settings
    from django.http import JsonResponse

    api_key = getattr(django_settings, "RENDER_API_KEY", "") or ""
    service_id = getattr(django_settings, "RENDER_SERVICE_ID", "") or ""

    if not api_key or not service_id:
        return JsonResponse({"error": "RENDER_API_KEY or RENDER_SERVICE_ID not configured."}, status=400)

    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}

    try:
        # Render logs API requires ownerId — fetch it from the service record.
        svc_req = urllib.request.Request(
            f"https://api.render.com/v1/services/{service_id}",
            headers=headers,
        )
        with urllib.request.urlopen(svc_req, timeout=10) as resp:
            owner_id = json.loads(resp.read())["ownerId"]

        hours = int(request.GET.get("hours", 1))
        end = datetime.now(dt_tz.utc)
        start = end - timedelta(hours=hours)

        url = (
            f"https://api.render.com/v1/logs"
            f"?resource={service_id}"
            f"&ownerId={owner_id}"
            f"&startTime={start.strftime('%Y-%m-%dT%H:%M:%SZ')}"
            f"&endTime={end.strftime('%Y-%m-%dT%H:%M:%SZ')}"
            f"&limit=200&direction=backward"
        )
        log_req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(log_req, timeout=15) as resp:
            data = json.loads(resp.read())

        lines = []
        for entry in reversed(data.get("logs", [])):
            ts = entry.get("timestamp", "")[:19].replace("T", " ")
            msg = entry.get("message", "").rstrip()
            if msg:
                lines.append(f"{ts}  {msg}")

        return JsonResponse({"logs": "\n".join(lines), "count": len(lines)})
    except urllib.error.HTTPError as exc:
        return JsonResponse({"error": f"Render API {exc.code}: {exc.read().decode()[:200]}"}, status=500)
    except Exception as exc:
        return JsonResponse({"error": str(exc)}, status=500)
