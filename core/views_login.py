from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django_ratelimit.decorators import ratelimit

DEMO_SESSION_TOKEN_KEY = "demo_token_id"
DEMO_SESSION_PAGES_KEY = "demo_visited_pages"


def _post_login_redirect(request, next_url=""):
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    if request.user.is_superuser:
        return redirect("ops_dashboard")
    from core.models import SchoolAdminMembership
    from core.services.portal_environment import scope_schools
    membership = scope_schools(SchoolAdminMembership.objects.filter(
        user=request.user, is_active=True
    ).select_related("school"), request, "school__").first()
    if membership:
        return redirect("school_dashboard", school_slug=membership.school.slug)
    from scheduling.access import accessible_profiles
    if scope_schools(accessible_profiles(request.user), request, "school__").exists():
        return redirect("scheduling:index")
    from scheduling.teacher_availability import teacher_login_profile
    teacher_profile = teacher_login_profile(request.user, request)
    if teacher_profile:
        return redirect("scheduling:teacher_schedule", school_slug=teacher_profile.school.slug)
    logout(request)
    return redirect("login")


def _resolve_login_target(attempted: str):
    """
    For audit logging only: return the User matching the attempted credential, or None.
    Tries username first, then email (mirrors EmailBackend ordering).
    Never used for authentication decisions.
    """
    if not attempted:
        return None
    User = get_user_model()
    try:
        return User.objects.get(username=attempted)
    except (User.DoesNotExist, User.MultipleObjectsReturned):
        pass
    try:
        return User.objects.get(email__iexact=attempted)
    except (User.DoesNotExist, User.MultipleObjectsReturned):
        return None


def _log_login(request, name: str, user=None, username_attempted: str = "") -> None:
    """Write a login_ok / login_fail audit entry. Swallows all exceptions — never blocks login."""
    try:
        from core.admin.audit import log_admin_audit
        extra = {"name": name}
        if username_attempted:
            extra["username_attempted"] = username_attempted
        log_admin_audit(request=request, action="action", obj=user, extra=extra,
                        actor_type="visitor" if name == "login_fail" else "unknown")
    except Exception:
        pass


@ratelimit(key="ip", rate="10/m", method="POST", block=True)
def login_view(request):
    if request.user.is_authenticated:
        return _post_login_redirect(request)

    next_url = request.GET.get("next", "") or request.POST.get("next", "")
    error = None

    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            _log_login(request, "login_ok", user=user)
            return _post_login_redirect(request, next_url)
        attempted = request.POST.get("username", "")[:150]
        _log_login(request, "login_fail",
                   user=_resolve_login_target(attempted),
                   username_attempted=attempted)
        error = "Invalid credentials."
    else:
        form = AuthenticationForm()

    return render(request, "login.html", {"form": form, "error": error, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


@never_cache
@require_GET
@transaction.atomic
def demo_access_view(request, token):
    """Magic-link handler: validate token, log in as school's demo admin, redirect to dashboard."""
    from core.models import DemoAccessToken, AdminAuditLog

    try:
        demo_token = DemoAccessToken.objects.select_related("school", "recipient").get(token=token)
    except DemoAccessToken.DoesNotExist:
        return render(request, "demo_expired.html", {"reason": "not_found"}, status=404)

    from core.services.portal_environment import request_environment
    from core.services.url_builder import app_reverse, demo_reverse
    expected = "demo" if demo_token.school.is_demo and demo_token.purpose == demo_token.PURPOSE_DEMO else "production"
    environment = request_environment(request)
    if environment and environment != expected:
        canonical = demo_reverse if expected == "demo" else app_reverse
        return redirect(canonical("demo_access", kwargs={"token": demo_token.token}))

    # Old demo links to a converted school → redirect to their live enrollment form.
    # Onboarding tokens always log in normally regardless of is_demo.
    if not demo_token.school.is_demo and demo_token.purpose == demo_token.PURPOSE_DEMO:
        return redirect("apply", school_slug=demo_token.school.slug)

    if demo_token.is_expired:
        return render(request, "demo_expired.html", {
            "reason": "expired",
            "school": demo_token.school,
        })

    from core.services.demo_access import resolve_recipient
    user = resolve_recipient(demo_token)
    if user is None:
        return render(request, "demo_expired.html", {
            "reason": "no_user",
            "school": demo_token.school,
        })

    # An email correction can expire the link while we resolve its recipient.
    user = get_user_model().objects.select_for_update().filter(pk=user.pk, is_active=True).first()
    if user is None or not DemoAccessToken.objects.filter(pk=demo_token.pk, expires_at__gt=timezone.now()).exists():
        return render(request, "demo_expired.html", {"reason": "expired", "school": demo_token.school})
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session.pop(DEMO_SESSION_TOKEN_KEY, None)
    request.session.pop(DEMO_SESSION_PAGES_KEY, None)
    # Only set demo session for demo-purpose tokens — onboarding tokens skip the demo banner.
    if demo_token.purpose == demo_token.PURPOSE_DEMO:
        request.session[DEMO_SESSION_TOKEN_KEY] = demo_token.pk
        request.session[DEMO_SESSION_PAGES_KEY] = []

    demo_token.last_used_at = timezone.now()
    demo_token.save(update_fields=["last_used_at"])

    AdminAuditLog.objects.create(
        actor=user,
        action="action",
        model_label="core.demoaccesstoken",
        object_id=str(demo_token.pk),
        object_repr=str(demo_token),
        extra={"name": "demo_access", "school": demo_token.school.slug},
    )

    destination = "scheduling:workspace" if demo_token.destination == "scheduling" else "school_dashboard"
    return redirect(destination, school_slug=demo_token.school.slug)
