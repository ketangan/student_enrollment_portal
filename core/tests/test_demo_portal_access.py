from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from time import monotonic, sleep
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections, transaction
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, DemoAccessToken, Lead, School, SchoolAdminMembership, Submission, OpsIncident
from core.services.demo_access import generate_demo_link, resolve_recipient
from scheduling.models import SchedulingMembership, SchedulingProfile

pytestmark = pytest.mark.django_db


@pytest.fixture
def portals(settings):
    settings.APP_BASE_URL = "https://app.example.com"
    settings.DEMO_BASE_URL = "https://demo.example.com"
    settings.ALLOWED_HOSTS = ["app.example.com", "demo.example.com", "testserver"]
    demo = School.objects.create(slug="prospect", display_name="Demo Company", is_demo=True)
    live = School.objects.create(slug="live-school", display_name="Live Company", plan="custom")
    owner = get_user_model().objects.create_user("demo-owner", password="admin")
    operator = get_user_model().objects.create_superuser("operator", "", "operator-password")
    profile = SchedulingProfile.objects.create(school=demo, enabled=True)
    membership = SchedulingMembership.objects.create(profile=profile, user=owner, role="owner")
    return SimpleNamespace(demo=demo, live=live, owner=owner, operator=operator, profile=profile, membership=membership)


def test_one_click_history_is_scoped_and_never_stores_link(client, portals):
    host = {"HTTP_HOST": "demo.example.com", "HTTP_USER_AGENT": "iPhone Safari/605.1"}
    old = generate_demo_link(portals.demo, portals.operator)
    current = generate_demo_link(portals.demo, portals.operator)
    client.force_login(portals.operator)
    assert client.get(reverse("demo_access", args=[old.token]), **host).status_code == 200
    failed = AdminAuditLog.objects.get(extra__name="demo_access_fail")
    assert failed.extra["reason"] == "Expired or revoked"
    assert failed.actor_id is None and failed.object_id == str(portals.owner.pk)
    client.logout()
    url = reverse("demo_access", args=[current.token])
    assert client.get(url, HTTP_HOST="app.example.com").status_code == 302
    assert not AdminAuditLog.objects.filter(extra__name="demo_access").exists()
    assert client.get(url, **host).status_code == 302
    success = AdminAuditLog.objects.get(extra__name="demo_access")
    assert success.actor == portals.owner and success.object_id == str(current.pk)
    for entry, link in ((failed, old), (success, current)):
        assert entry.path == "/demo-access/" and entry.environment == "demo"
        assert str(link.token) not in str(vars(entry))
    user_url = reverse("ops_user_detail", args=[portals.owner.pk])
    assert client.get(user_url, **host).status_code == 302
    client.force_login(portals.operator)
    history = client.get(user_url, **host).context["login_history"]
    assert [(row.login_method, row.login_success, row.device) for row in history] == [
        ("One-click", True, "Safari / iPhone"), ("One-click", False, "Safari / iPhone")]
    assert client.get(user_url, HTTP_HOST="app.example.com").status_code == 404


@pytest.mark.parametrize("cause", ["unknown", "inactive", "membership", "unbound"])
def test_one_click_denial_is_not_a_success(client, portals, cause):
    import uuid
    link = generate_demo_link(portals.demo, portals.operator)
    token = link.token
    if cause == "unknown":
        token = uuid.uuid4()
    elif cause == "inactive":
        get_user_model().objects.filter(pk=portals.owner.pk).update(is_active=False)
    else:
        if cause == "unbound":
            DemoAccessToken.objects.filter(pk=link.pk).update(recipient=None)
        SchedulingMembership.objects.filter(pk=portals.membership.pk).update(is_active=False)
    response = client.get(reverse("demo_access", args=[token]), HTTP_HOST="demo.example.com")
    assert response.status_code == (404 if cause == "unknown" else 200)
    assert "_auth_user_id" not in client.session
    event = AdminAuditLog.objects.get(extra__name="demo_access_fail")
    assert str(token) not in str(vars(event))
    assert event.extra["reason"] == {"inactive": "Account disabled", "unknown": "Link not found"}.get(
        cause, "Workspace access unavailable")
    assert event.object_id == ("" if cause in ("unknown", "unbound") else str(portals.owner.pk))
    link.refresh_from_db()
    assert link.last_used_at is None


@pytest.mark.parametrize("proxied", [False, True])
def test_failed_link_audit_volume_is_bounded_without_blocking_sign_in(client, portals, settings, monkeypatch, proxied):
    import uuid
    from ipaddress import ip_network
    from unittest.mock import Mock
    from django.core.cache import cache
    settings.RATELIMIT_ENABLE = True
    clock = Mock()
    clock.time.return_value = 10000
    monkeypatch.setattr("django_ratelimit.core.time", clock)
    cache.clear()
    try:
        host = {"HTTP_HOST": "demo.example.com", "REMOTE_ADDR": "192.0.2.91"}
        other = dict(host, REMOTE_ADDR="192.0.2.92")
        if proxied:
            settings.TRUSTED_INGRESS_NETWORKS = (ip_network("192.0.2.91"),)
            host["HTTP_CF_CONNECTING_IP"] = "1.1.1.1"
            other = dict(host, HTTP_CF_CONNECTING_IP="8.8.8.8")
        failures = AdminAuditLog.objects.filter(extra__name="demo_access_fail")
        for _ in range(50):
            assert client.get(reverse("demo_access", args=[uuid.uuid4()]), **host).status_code == 404
        assert failures.count() == 1
        old = generate_demo_link(portals.demo, portals.operator)
        current = generate_demo_link(portals.demo, portals.operator)
        for _ in range(12):
            assert client.get(reverse("demo_access", args=[old.token]), **host).status_code == 200
        assert failures.filter(extra__reason="Expired or revoked").count() == 10
        client.get(reverse("demo_access", args=[uuid.uuid4()]), **other)
        clock.time.return_value += 61
        client.get(reverse("demo_access", args=[uuid.uuid4()]), **host)
        assert failures.filter(extra__reason="Link not found").count() == 3
        assert client.get(reverse("demo_access", args=[current.token]), **host).status_code == 302
        assert client.session["_auth_user_id"] == str(portals.owner.pk)
        success = AdminAuditLog.objects.get(extra__name="demo_access")
        assert success.ip_address == ("1.1.1.1" if proxied else "192.0.2.91")
    finally:
        cache.clear()


def test_link_audit_write_failure_rolls_back_sign_in(client, portals, monkeypatch):
    link = generate_demo_link(portals.demo, portals.operator)

    def fail(**kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr("core.admin.audit.log_admin_audit", fail)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        client.get(reverse("demo_access", args=[link.token]), HTTP_HOST="demo.example.com")
    link.refresh_from_db()
    assert link.last_used_at is None
    assert "_auth_user_id" not in client.session


def test_password_failure_does_not_identify_another_portals_account(client, portals):
    client.post("/login/", {"username": portals.owner.username, "password": "wrong"}, HTTP_HOST="app.example.com")
    event = AdminAuditLog.objects.get(extra__name="login_fail")
    assert event.environment == "production" and not event.object_id
    assert not event.object_repr and "username_attempted" not in event.extra


@pytest.mark.parametrize("route", ["ops_user_detail", "admin:auth_user_change"])
def test_support_email_change_expires_previous_access(client, portals, route):
    client.force_login(portals.operator)
    user = portals.owner
    user.email = "original@example.test"
    user.save(update_fields=["email"])
    link = generate_demo_link(portals.demo, portals.operator)
    other = DemoAccessToken.objects.create(school=portals.demo, destination="scheduling",
                                          recipient=get_user_model().objects.create_user("other"),
                                          expires_at=link.expires_at)
    legacy = DemoAccessToken.objects.create(school=portals.demo, destination="scheduling",
                                           expires_at=link.expires_at)
    url = reverse(route, args=[user.pk])
    data = {"username": user.username, "email": user.email, "is_active": "on", "first_name": "Test"}
    assert client.post(url, data, HTTP_HOST="demo.example.com").status_code == 302
    link.refresh_from_db()
    assert not link.is_expired
    data["email"] = "corrected@example.test"
    assert client.post(url, data, HTTP_HOST="demo.example.com").status_code == 302
    user.refresh_from_db()
    assert user.email == data["email"]
    link.refresh_from_db()
    legacy.refresh_from_db()
    assert link.is_expired and legacy.is_expired
    other.refresh_from_db()
    assert not other.is_expired


@pytest.mark.django_db(transaction=True)
def test_support_correction_serializes_with_link_login(client, portals):
    client.force_login(portals.operator)
    link = generate_demo_link(portals.demo, portals.operator)
    user = portals.owner

    def sign_in():
        try:
            visitor = Client()
            visitor.get(reverse("demo_access", args=[link.token]), HTTP_HOST="demo.example.com")
            return visitor.session.get("_auth_user_id")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            response = client.post(reverse("ops_user_detail", args=[user.pk]), {
                "username": user.username, "is_active": "on", "email": "corrected@example.test",
            }, HTTP_HOST="demo.example.com")
            assert response.status_code == 302
            # The other transaction still sees the old link; prove it actually waits.
            pending = pool.submit(sign_in)
            deadline = monotonic() + 10
            with connection.cursor() as cursor:
                while not pending.done() and monotonic() < deadline:
                    cursor.execute("SELECT pg_stat_clear_snapshot()")
                    cursor.execute("SELECT EXISTS (SELECT FROM pg_stat_activity "
                                   "WHERE datname = current_database() AND pg_backend_pid() = ANY(pg_blocking_pids(pid)))")
                    if cursor.fetchone()[0]:
                        break
                    sleep(0.02)
                else:
                    pytest.fail("Concurrent sign-in did not wait for the correction")
        assert pending.result(timeout=10) is None


def test_operator_creates_scheduling_magic_link_without_enrollment_access(client, portals):
    client.force_login(portals.operator)
    response = client.post(reverse("ops_demo_token_generate", args=[portals.demo.slug]), HTTP_HOST="demo.example.com")
    assert response.status_code == 302
    token = DemoAccessToken.objects.get(school=portals.demo)
    assert token.recipient == portals.owner and token.destination == "scheduling"
    detail = client.get(response.url, HTTP_HOST="demo.example.com")
    link = "https://demo.example.com" + reverse("demo_access", args=[token.token])
    assert detail.context["demo_link"] == link and link.encode() in detail.content
    assert detail.context["demo_destinations"] == [("scheduling", "Scheduling")]
    client.logout()
    response = client.get(link)
    assert response.url == reverse("scheduling:workspace", args=[portals.demo.slug])
    assert client.session["_auth_user_id"] == str(portals.owner.pk)
    assert response.cookies["sessionid"]["domain"] == ""
    assert "no-store" in response.headers["Cache-Control"]
    assert client.get(response.url, HTTP_HOST="demo.example.com").status_code == 200
    assert client.get(reverse("school_dashboard", args=[portals.demo.slug]), HTTP_HOST="demo.example.com").status_code == 404
    assert client.get("/ops/", HTTP_HOST="demo.example.com").status_code == 302
    token.refresh_from_db()
    assert token.last_used_at and client.session["demo_token_id"] == token.pk


def test_wrong_host_magic_link_never_authenticates_on_production(client, portals):
    token = generate_demo_link(portals.demo, portals.operator)
    path = reverse("demo_access", args=[token.token])
    response = client.get(path, HTTP_HOST="app.example.com")
    assert response.url == "https://demo.example.com" + path
    assert "_auth_user_id" not in client.session
    assert client.post(path, HTTP_HOST="demo.example.com").status_code == 405
    preview = "/demo/plushumi/integrations/"
    assert client.get(preview, HTTP_HOST="app.example.com").url == "https://demo.example.com" + preview
    assert client.post(preview, HTTP_HOST="app.example.com").status_code == 403


@pytest.mark.parametrize("change", ["expired", "inactive_user", "inactive_membership", "disabled_profile", "inactive_school", "superuser", "cross_school", "recipient_removed"])
def test_magic_link_fails_closed_when_access_is_removed(client, portals, change):
    token = generate_demo_link(portals.demo, portals.operator)
    if change == "expired":
        token.expires_at = timezone.now()
        token.save()
    elif change in {"inactive_user", "superuser"}:
        setattr(portals.owner, "is_active" if change == "inactive_user" else "is_superuser", change == "superuser")
        portals.owner.save()
    elif change == "inactive_membership":
        portals.membership.is_active = False
        portals.membership.save()
    elif change == "disabled_profile":
        portals.profile.enabled = False
        portals.profile.save()
    elif change == "inactive_school":
        portals.demo.is_active = False
        portals.demo.save()
    elif change == "cross_school":
        SchoolAdminMembership.objects.create(school=portals.live, user=portals.owner)
    else:
        portals.membership.delete()
        another = get_user_model().objects.create_user("replacement")
        SchedulingMembership.objects.create(profile=portals.profile, user=another, role="owner")
    response = client.get(reverse("demo_access", args=[token.token]), HTTP_HOST="demo.example.com")
    assert response.status_code == 200 and "_auth_user_id" not in client.session
    token.refresh_from_db()
    assert token.last_used_at is None


def test_replacement_revokes_old_demo_link_and_keeps_onboarding_token(portals):
    original = generate_demo_link(portals.demo, portals.operator)
    onboarding = DemoAccessToken.objects.create(school=portals.demo, purpose="onboarding", expires_at=timezone.now()+timezone.timedelta(days=1))
    replacement = generate_demo_link(portals.demo, portals.operator)
    original.refresh_from_db()
    onboarding.refresh_from_db()
    assert original.is_expired and not replacement.is_expired and not onboarding.is_expired


def test_generator_rejects_live_invalid_and_privileged_accounts(client, portals):
    client.force_login(portals.operator)
    for school, destination, host in [(portals.live, None, "app.example.com"), (portals.demo, "bad", "demo.example.com")]:
        response = client.post(reverse("ops_demo_token_generate", args=[school.slug]), {"destination": destination or ""}, HTTP_HOST=host)
        assert response.status_code == 302
        assert not DemoAccessToken.objects.exists()
    portals.owner.is_superuser = True
    portals.owner.save()
    with pytest.raises(ValueError):
        generate_demo_link(portals.demo, portals.operator)


def test_legacy_enrollment_links_and_explicit_destination_still_work(client, portals):
    SchoolAdminMembership.objects.create(school=portals.demo, user=portals.owner)
    legacy = DemoAccessToken.objects.create(school=portals.demo, expires_at=timezone.now()+timezone.timedelta(days=1))
    assert resolve_recipient(legacy) == portals.owner
    token = generate_demo_link(portals.demo, portals.operator)
    assert token.destination == "enrollment" and token.recipient == portals.owner
    assert client.get(reverse("demo_access", args=[token.token]), HTTP_HOST="demo.example.com").url == reverse("school_dashboard", args=[portals.demo.slug])
    assert generate_demo_link(portals.demo, portals.operator, "scheduling").destination == "scheduling"


@pytest.mark.parametrize("host", ["app.example.com", "demo.example.com", "testserver"])
def test_superadmin_directory_discovers_all_schools_and_routes_to_correct_portal(client, portals, host):
    client.force_login(portals.operator)
    response = client.get("/ops/schools/", HTTP_HOST=host)
    assert response.status_code == 200
    schools = {school.pk: school for school in response.context["schools"]}
    assert set(schools) == {portals.demo.pk, portals.live.pk}
    assert schools[portals.demo.pk].ops_detail_url == "https://demo.example.com/ops/schools/prospect/"
    assert schools[portals.demo.pk].admin_url == "https://demo.example.com/bookings/prospect/"
    assert schools[portals.live.pk].admin_url == "https://app.example.com/schools/live-school/admin/"
    assert b'All environments' in response.content
    for school in schools.values():
        assert school.ops_detail_url.encode() in response.content
        assert school.admin_url.encode() in response.content
    detail = client.get(schools[portals.demo.pk].ops_detail_url, HTTP_HOST="demo.example.com")
    assert detail.status_code == 200
    assert detail.context["school_admin_url"] == schools[portals.demo.pk].admin_url
    assert detail.context["demo_destinations"] == [("scheduling", "Scheduling")]


@pytest.mark.parametrize("environment,expected", [("", "both"), ("demo", "demo"), ("production", "live"), ("invalid", "both")])
def test_directory_environment_filter_and_search_combine(client, portals, environment, expected):
    client.force_login(portals.operator)
    response = client.get("/ops/schools/", {"environment": environment}, HTTP_HOST="app.example.com")
    assert {s.pk for s in response.context["schools"]} == (
        {portals.demo.pk, portals.live.pk} if expected == "both" else {getattr(portals, expected).pk}
    )
    response = client.get("/ops/schools/", {"environment": environment, "q": "prospect"}, HTTP_HOST="app.example.com")
    assert {s.pk for s in response.context["schools"]} == (set() if expected == "live" else {portals.demo.pk})


@pytest.mark.parametrize("integrated", [False, True])
def test_directory_preserves_enrollment_destination_for_disabled_or_integrated_scheduling(client, portals, integrated):
    if integrated:
        SchoolAdminMembership.objects.create(school=portals.demo, user=portals.owner)
    else:
        portals.profile.enabled = False
        portals.profile.save()
    client.force_login(portals.operator)
    response = client.get("/ops/schools/", {"q": "prospect"})
    assert response.context["schools"][0].admin_url == "https://demo.example.com/schools/prospect/admin/"


@pytest.mark.parametrize("status,expected_count", [("active", 0), ("inactive", 1)])
def test_directory_combines_environment_status_and_plan_filters(client, portals, status, expected_count):
    portals.demo.is_active = False
    portals.demo.save()
    client.force_login(portals.operator)
    response = client.get("/ops/schools/", {
        "environment": "demo", "status": status, "plan": portals.demo.plan,
    }, HTTP_HOST="app.example.com")
    assert len(response.context["schools"]) == expected_count


def test_directory_is_superadmin_only(client, portals):
    for user in (None, portals.owner):
        if user:
            client.force_login(user)
        response = client.get("/ops/schools/", HTTP_HOST="demo.example.com")
        assert response.status_code == 302
        assert portals.live.display_name.encode() not in response.content


def test_ops_lists_counters_filters_reports_and_details_are_scoped(client, portals):
    client.force_login(portals.operator)
    for school in (portals.demo, portals.live):
        Submission.objects.create(school=school, form_key=school.slug, status=school.slug, data={})
        Lead.objects.create(school=school, name=school.display_name, email=school.slug+"@example.com")
        OpsIncident.objects.create(title=school.display_name, affected_school=school, created_by=portals.operator, occurred_at=timezone.now())
    for host, school, other in [("demo.example.com", portals.demo, portals.live), ("app.example.com", portals.live, portals.demo)]:
        dashboard = client.get("/ops/", HTTP_HOST=host)
        assert dashboard.context["total_schools"] == 1
        for path in ("/ops/submissions/", "/ops/leads/", "/ops/reports/", "/ops/incidents/", "/ops/diagnostics/"):
            response = client.get(path, HTTP_HOST=host)
            assert response.status_code == 200
            assert school.display_name.encode() in response.content
            assert other.display_name.encode() not in response.content
        submissions = client.get("/ops/submissions/", HTTP_HOST=host)
        assert list(submissions.context["form_key_choices"]) == [school.slug]
        assert list(submissions.context["status_choices"]) == [school.slug]
        assert client.get("/ops/submissions/", {"school":other.slug}, HTTP_HOST=host).context["total_count"] == 0
        wrong = reverse("ops_school_detail", args=[other.slug])
        assert client.get(wrong, HTTP_HOST=host).status_code == 302
        assert client.post(wrong, {}, HTTP_HOST=host).status_code == 403
        tracking = reverse("ops_activity_tracking_toggle", args=[other.slug])
        assert client.post(tracking, {"level": "essential"}, HTTP_HOST=host).status_code in (403, 404)
        other.refresh_from_db()
        assert other.audit_level == "standard"
    assert portals.owner.username.encode() not in client.get("/ops/users/", HTTP_HOST="app.example.com").content
    assert client.get(reverse("ops_user_detail", args=[portals.owner.pk]), HTTP_HOST="app.example.com").status_code == 404
    assert client.post(reverse("ops_user_toggle_active", args=[portals.owner.pk]), HTTP_HOST="app.example.com").status_code == 404


def test_django_admin_records_related_choices_and_recent_actions_are_scoped(client, portals):
    client.force_login(portals.operator)
    ct = ContentType.objects.get_for_model(School)
    for school in (portals.demo, portals.live):
        LogEntry.objects.create(user=portals.operator, content_type=ct, object_id=str(school.pk), object_repr=school.display_name, action_flag=CHANGE)
    for host, school, other in [("demo.example.com", portals.demo, portals.live), ("app.example.com", portals.live, portals.demo)]:
        for path in (reverse("admin:index"), reverse("admin:core_school_changelist")):
            response = client.get(path, HTTP_HOST=host)
            assert response.status_code == 200
            assert other.display_name.encode() not in response.content
        request = RequestFactory().get("/admin/", HTTP_HOST=host)
        request.user = portals.operator
        membership_admin = admin.site._registry[SchedulingMembership]
        assert list(membership_admin.get_form(request).base_fields["profile"].queryset)  # Instance scoping below, not shared class mutation.
        form = membership_admin.get_form(request)()
        assert set(form.fields["profile"].queryset.values_list("school_id", flat=True)) == ({portals.demo.pk} if school.is_demo else set())
        assert list(admin.site.get_log_entries(request).values_list("object_repr", flat=True)) == [school.display_name]


def test_account_maintenance_dry_run_then_rename_preserves_business_data(portals):
    audit = AdminAuditLog.objects.create(actor=portals.owner, action="change", object_repr="old test action")
    related = AdminAuditLog.objects.create(action="change", model_label="auth.user", object_id=str(portals.owner.pk))
    keep = AdminAuditLog.objects.create(actor=portals.operator, action="change", extra={"school_id":portals.live.pk})
    school_history = AdminAuditLog.objects.create(action="change", extra={"school_id":portals.demo.pk})
    ct = ContentType.objects.get_for_model(School)
    history = LogEntry.objects.create(user=portals.owner, content_type=ct, object_id=str(portals.demo.pk), action_flag=CHANGE)
    args = [portals.demo.slug, "--username", portals.owner.username, "--rename", "new_demo_admin"]
    with pytest.raises(CommandError, match="audit history"):
        call_command("maintain_demo_account", *args, "--delete-old-audit", "--apply")
    output = StringIO()
    call_command("maintain_demo_account", *args, stdout=output)
    assert "Dry run" in output.getvalue() and AdminAuditLog.objects.filter(pk=audit.pk).exists()
    call_command("maintain_demo_account", *args, "--apply", stdout=output)
    portals.owner.refresh_from_db()
    assert portals.owner.username == "new_demo_admin" and portals.owner.check_password("admin")
    assert AdminAuditLog.objects.filter(pk__in=[audit.pk, related.pk]).count() == 2
    assert AdminAuditLog.objects.get(pk=audit.pk).actor_label == args[2]
    assert LogEntry.objects.filter(pk=history.pk).exists()
    assert AdminAuditLog.objects.filter(pk__in=[keep.pk, school_history.pk]).count() == 2
    assert SchedulingMembership.objects.get(pk=portals.membership.pk).user_id == portals.owner.pk
    assert AdminAuditLog.objects.get(extra__name="demo_account_updated").environment == "demo"


@pytest.mark.parametrize("case", ["live", "missing", "privileged", "shared", "inactive", "collision", "invalid"])
def test_account_maintenance_refuses_unsafe_targets(portals, case):
    school = portals.live if case == "live" else portals.demo
    if case == "privileged":
        portals.owner.is_superuser = True
        portals.owner.save()
    if case == "shared":
        SchoolAdminMembership.objects.create(school=portals.live, user=portals.owner)
    if case == "inactive":
        portals.membership.is_active = False
        portals.membership.save()
    with pytest.raises(CommandError):
        call_command("maintain_demo_account", school.slug, "--username", "missing" if case == "missing" else portals.owner.username,
            "--rename", "invalid name" if case == "invalid" else portals.operator.username if case == "collision" else "new_demo_admin", "--apply")


def test_account_rename_without_cleanup_keeps_audit(portals):
    audit = AdminAuditLog.objects.create(actor=portals.owner, action="change")
    call_command("maintain_demo_account", portals.demo.slug, "--username", portals.owner.username,
        "--rename", "renamed_only", "--apply", stdout=StringIO())
    assert AdminAuditLog.objects.filter(pk=audit.pk).exists()


def test_add_member_by_email_respects_environment_and_rejects_ambiguity(client, portals):
    client.force_login(portals.operator)
    portals.owner.email = "demo-owner@example.com"
    portals.owner.save(update_fields=["email"])
    path = reverse("ops_school_member_add", args=[portals.live.slug])
    response = client.post(path, {"email": portals.owner.email}, HTTP_HOST="app.example.com")
    assert response.status_code == 302
    assert not SchoolAdminMembership.objects.filter(user=portals.owner, school=portals.live).exists()
    live_owner = get_user_model().objects.create_user("live-owner", email="live-owner@example.com")
    response = client.post(path, {"email": live_owner.email}, HTTP_HOST="app.example.com")
    assert response.status_code == 302
    assert SchoolAdminMembership.objects.filter(user=live_owner, school=portals.live).exists()
    get_user_model().objects.create_user("ambiguous-one", email="duplicate@example.com")
    get_user_model().objects.create_user("ambiguous-two", email="duplicate@example.com")
    response = client.post(path, {"email": "duplicate@example.com"}, HTTP_HOST="app.example.com", follow=True)
    assert b"More than one account uses this email" in response.content
    assert SchoolAdminMembership.objects.filter(school=portals.live).count() == 1


def test_pre_release_models_can_still_write_during_rolling_deployment(portals):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    previous = MigrationExecutor(connection).loader.project_state([("core", "0062_payment_notifications")]).apps
    audit = previous.get_model("core", "AdminAuditLog").objects.create(action="add", object_repr="Old worker")
    token = previous.get_model("core", "DemoAccessToken").objects.create(
        school_id=portals.demo.pk, expires_at=timezone.now()+timezone.timedelta(days=1))
    assert AdminAuditLog.objects.get(pk=audit.pk).environment == "unknown"
    current = DemoAccessToken.objects.get(pk=token.pk)
    assert current.destination == "enrollment" and current.recipient_id is None


def test_customer_demo_destination_is_configurable_and_rejects_external_paths(portals, settings, monkeypatch):
    from scheduling.experience_demo import config
    fallback = reverse("scheduling:experience_start", args=[portals.demo.slug])
    for path in ("", "//example.net", "https://example.net", "/\\example.net", None):
        monkeypatch.setattr(config, "configuration", lambda slug, value=path: {"customer_demo_path": value})
        assert config.customer_demo_url(portals.profile) == fallback
    monkeypatch.setattr(config, "configuration", lambda slug: {"customer_demo_path": "/demo/comparison/"})
    assert config.customer_demo_url(portals.profile) == "https://demo.example.com/demo/comparison/"


def test_demo_host_school_creation_cannot_create_a_production_school(client, portals):
    client.force_login(portals.operator)
    response = client.post(reverse("ops_school_create"), {"slug":"new-prospect", "display_name":"New Prospect",
        "plan":"trial", "is_active":"on", "feature_flags":"{}"}, HTTP_HOST="demo.example.com")
    assert response.status_code == 302
    assert School.objects.get(slug="new-prospect").is_demo


def test_legacy_school_staff_user_admin_queryset_still_uses_their_membership(portals):
    SchoolAdminMembership.objects.create(school=portals.demo, user=portals.owner)
    request = RequestFactory().get("/admin/", HTTP_HOST="demo.example.com")
    request.user = portals.owner
    assert list(admin.site._registry[get_user_model()].get_queryset(request)) == [portals.owner]
