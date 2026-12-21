"""Compare the Ops explanation with the readers, not an assumed plan matrix."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, School
from core.services import feature_flags as ff
from core.services.ops_access import access_summary, feature_rows
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, UserFactory
from scheduling.models import SchedulingMembership, SchedulingProfile

pytestmark = pytest.mark.django_db


@pytest.fixture
def superuser():
    return UserFactory(is_superuser=True, is_staff=True)


def access_url(school):
    return reverse("ops_school_access", args=[school.slug])


@pytest.mark.parametrize("plan", [*ff.ALL_PLANS, "", "unknown"])
@pytest.mark.parametrize("override", [None, True, False, "invalid"])
def test_all_settings_match_school_readers(plan, override):
    flags = {} if override is None else dict.fromkeys(ff.ALL_FLAGS, override)
    school = School(plan=plan, feature_flags=flags)
    rows = list(feature_rows(plan, flags))
    assert {row["key"] for row in rows} == set(ff.ALL_FLAGS)
    for row in rows:
        assert row["enabled"] is getattr(school.features, row["key"])
        assert row["default"] is getattr(School(plan=plan).features, row["key"])
        assert row["invalid"] == (override == "invalid")
        if row["invalid"]:
            assert row["enabled"] is row["default"]
        assert row["override"] is (override if isinstance(override, bool) else None)


@pytest.mark.parametrize("state", ["expired", "pending", "grace", "overdue", "inactive", "demo"])
def test_account_restrictions_match_staff_endpoint(client, superuser, state):
    now = timezone.now()
    school = SchoolFactory(
        is_demo=state == "demo", is_active=state != "inactive", trial_requires_activation=state == "pending",
        trial_started_at=now - timedelta(days=100) if state in {"expired", "demo"} else None,
        payment_grace_ends_at={"grace": now + timedelta(days=1), "overdue": now}.get(state),
    )
    member = SchoolAdminMembershipFactory(school=school)
    if state == "overdue":
        SchedulingProfile.objects.create(school=school, enabled=True)
    client.force_login(superuser)
    response = client.get(access_url(school))
    assert response.status_code == 200
    assert {"expired": "Expired", "pending": "Awaiting go-live", "grace": "Grace until",
            "overdue": "restricted", "inactive": "Inactive", "demo": "No expiry for demos"}[state].lower() in response.content.decode().lower()
    if state == "overdue":
        assert b"Enabled, restricted by billing" in response.content
    else:
        assert response.context["schedule"] is None
    client.force_login(member.user)
    page = client.get(reverse("school_dashboard", args=[school.slug]))
    assert (page.status_code == 200) == (state in {"demo", "pending", "grace"})


@pytest.mark.parametrize("enabled,activated,restricted", [
    (False, True, False), (True, False, False), (True, True, False), (True, True, True),
])
def test_schedule_grant_is_not_activation_or_location_access(client, enabled, activated, restricted):
    school = SchoolFactory()
    user = UserFactory()
    profile = SchedulingProfile.objects.create(school=school, enabled=enabled, capabilities=["lessons"],
                                               calendar_enabled=True, lessons_enabled=activated)
    SchedulingMembership.objects.create(user=user, profile=profile, all_locations=not restricted)
    schedule = access_summary(school)["schedule"]
    assert schedule["grants"] == ["Lessons"]
    assert schedule["lessons"] is activated and not schedule["calendar"]
    assert schedule["team"] == {"active": 1, "restricted": int(restricted)}
    client.force_login(user)
    page = client.get(reverse("scheduling:lessons", args=[school.slug]))
    assert page.status_code == (200 if enabled and activated and not restricted else 404)


def test_explanation_scope_and_privacy(client, settings, superuser, mailoutbox):
    school = SchoolFactory(feature_flags={"private_extension": "do-not-print", "leads_enabled": False})
    member = SchoolAdminMembershipFactory(school=school)
    client.force_login(member.user)
    url = access_url(school)
    assert client.get(url).status_code == 302
    client.force_login(superuser)
    count = AdminAuditLog.objects.count()
    page = client.get(url)
    assert b"Pipeline and conversion tracking off" in page.content
    assert b"private_extension" not in page.content and b"do-not-print" not in page.content
    assert AdminAuditLog.objects.count() == count and not mailoutbox
    settings.APP_BASE_URL = "https://app.example.org"
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    assert client.get(url).status_code in (302, 404)
    assert client.post(url, {}).status_code == 403


def proposal(client, school, **changes):
    form = client.get(access_url(school) + "?edit=1").context["form"]
    return {**{field.name: field.value() for field in form}, "action": "preview",
            "revision": form.revision, "reason": "correction", **changes}


def reviewed(client, school, **changes):
    data = proposal(client, school, **changes)
    page = client.post(access_url(school), data)
    assert page.context["preview"], page.context["form"].errors
    return {**data, "action": "confirm", "approval": page.context["form"].approval}


@pytest.mark.parametrize("pending", [True, False])
def test_prepare_workspace_preserves_access(client, admin_client, mailoutbox, pending):
    from core.management.commands.compare_school_access import compare
    from core.views_ops import _school_admin_url
    from scheduling.message_models import BookingMessage
    from scheduling.navigation import school_entry
    from scheduling.trial_notifications import eligible_profile

    school = SchoolFactory(trial_requires_activation=pending, feature_flags={"external": "sentinel"})
    member = SchoolAdminMembershipFactory(school=school)
    client.force_login(member.user)
    url = access_url(school)

    def snapshot():
        school.refresh_from_db()
        rights = compare(school, {"leads": True, "scheduling": False, "inventory": False})
        assert not school_entry(member.user, school)
        for route in ("scheduling:workspace", "scheduling:public_schedule", "scheduling:settings"):
            assert client.get(reverse(route, args=[school.slug])).status_code == 404
        assert client.get(reverse("school_dashboard", args=[school.slug])).status_code == 200
        return (_school_admin_url(school, True), school.trial_started_at, school.trial_pending_activation,
                school.automatic_email_preferences, school.allows_email(), rights["current"], rights["review"])

    before = snapshot()
    data = reviewed(admin_client, school, prepare_scheduling="prepare")
    assert client.post(url, data).status_code == 302
    assert not SchedulingProfile.objects.filter(school=school).exists()
    for _ in range(2):
        assert admin_client.post(url, data).status_code == 302
    profile = SchedulingProfile.objects.get(school=school)
    assert not (profile.enabled or profile.capabilities or profile.lessons_enabled or profile.calendar_enabled
                or profile.native_reservations_enabled or profile.memberships.exists() or eligible_profile(profile))
    assert snapshot() == before
    assert school.feature_flags == {"external": "sentinel", "inventory_enabled": False}
    assert not BookingMessage.objects.exists() and not mailoutbox
    audit = AdminAuditLog.objects.get(model_label="core.school", object_id=str(school.pk), action="change")
    assert audit.extra["changes"]["scheduling_profile"] == {"old": "absent", "new": "inactive"}
    assert "sentinel" not in str(audit.extra)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("activate", [False, True])
def test_concurrent_workspace_confirmations_apply_once(superuser, activate):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections, connection
    from django.test import Client

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    school = SchoolFactory(plan="pro", feature_flags={"inventory_enabled": False})
    clients = [Client(), Client()]
    for client in clients:
        client.force_login(superuser)
    if activate:
        SchedulingProfile.objects.create(school=school)
        owner = SchoolAdminMembershipFactory(school=school)
        data = reviewed(clients[0], school, workspace=str(owner.user_id))
    else:
        data = reviewed(clients[0], school, prepare_scheduling="prepare")
    gate = Barrier(2)

    def confirm(client):
        close_old_connections()
        try:
            gate.wait(timeout=10)
            return client.post(access_url(school), data).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert list(workers.map(confirm, clients)) == [302, 302]
    profile = SchedulingProfile.objects.get(school=school)
    assert profile.enabled is activate
    assert profile.memberships.count() == int(activate)
    assert AdminAuditLog.objects.filter(model_label="core.school", object_id=str(school.pk), action="change").count() == 1


@pytest.fixture
def prepared():
    school = SchoolFactory(plan="pro", feature_flags={"inventory_enabled": False})
    return SchedulingProfile.objects.create(school=school), SchoolAdminMembershipFactory(school=school)


def test_workspace_switch_inventory():
    from django.db.models import BooleanField, JSONField
    from scheduling.features import WORKFLOW_SWITCHES

    # Review each new switch or preference store before allowing restoration.
    fields = {field.name for field in SchedulingProfile._meta.concrete_fields
              if isinstance(field, (BooleanField, JSONField))}
    assert fields == {*WORKFLOW_SWITCHES, "enabled", "branded_booking_email", "capabilities",
                      "notification_preferences", "notification_event_since"}


@pytest.mark.django_db(transaction=True)
def test_workspace_confirmation_waits_for_new_affiliation(prepared, admin_client):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep
    from django.db import connection, connections, transaction
    from core.models import SchoolAdminMembership

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    profile, owner = prepared
    data = reviewed(admin_client, profile.school, workspace=str(owner.user_id))

    def confirm():
        try:
            return admin_client.post(access_url(profile.school), data).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            type(owner.user).objects.select_for_update().get(pk=owner.user_id)
            SchoolAdminMembership.objects.create(school=SchoolFactory(), user=owner.user, is_active=False)
            pending = pool.submit(confirm)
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
                    pytest.fail("Workspace confirmation did not wait for the account update")
        assert pending.result(timeout=10) == 200
    profile.refresh_from_db()
    assert not profile.enabled and not profile.memberships.exists()


def test_restore_only_reviewed_roles_and_locations(prepared, admin_client, mailoutbox):
    from django.http import Http404
    from scheduling.access import require_location_access, staff_locations

    profile, owner = prepared
    school = profile.school
    url = access_url(school)
    first = profile.locations.create(name="North")
    second = profile.locations.create(name="South")
    room = first.rooms.create(name="Studio", capacity=10)
    profile.memberships.create(user=owner.user, role="owner")
    staff = profile.memberships.create(user=UserFactory(), role="scheduler", all_locations=False)
    paused = profile.memberships.create(user=UserFactory(), role="viewer", is_active=False)
    staff.locations.add(first)
    other = SchedulingProfile.objects.create(school=SchoolFactory())
    for change in ("role", "scope", "foreign"):
        data = reviewed(admin_client, school, workspace="on")
        if change == "role":
            staff.role = "viewer"
            staff.save()
        else:
            staff.locations.add(second if change == "scope" else other.locations.create(name="Elsewhere"))
        assert admin_client.post(url, data).status_code == 200
        profile.refresh_from_db()
        assert not profile.enabled
        staff.locations.set([first])
    for action in ("on", "off", "on"):
        data = reviewed(admin_client, school, workspace=action)
        assert admin_client.post(url, data).status_code == 302
        profile.refresh_from_db()
        assert profile.enabled == (action == "on")
        assert profile.memberships.count() == 3 and first.rooms.get() == room
        with pytest.raises(Http404):
            require_location_access(paused.user, school.slug)
        with pytest.raises(Http404):
            require_location_access(staff.user, school.slug, "sessions.edit")
        if profile.enabled:
            scoped, role = require_location_access(staff.user, school.slug)
            assert role == "viewer" and list(staff_locations(scoped)) == [first]
        else:
            with pytest.raises(Http404):
                require_location_access(staff.user, school.slug)
    other.refresh_from_db()
    assert not mailoutbox and not other.enabled and not other.memberships.exists()


@pytest.mark.parametrize("route", ["ops_school_workflows", "scheduling:features"])
def test_grants_do_not_restore_intake_or_bypass_account_hold(prepared, admin_client, client, route):
    profile, owner = prepared
    school = profile.school
    profile.enabled = profile.lessons_enabled = True
    profile.save()
    profile.memberships.create(user=owner.user, role="owner")
    url = reverse(route, args=[school.slug])
    token = admin_client.get(url, follow=True).context["form"]["edit_revision"].value()
    data = {"capabilities": ["lessons"], "edit_revision": token}
    client.force_login(owner.user)
    assert client.post(url, data).status_code == 404
    assert admin_client.post(url, data).status_code == 400
    School.objects.filter(pk=school.pk).update(is_active=False)
    assert admin_client.get(url).status_code == admin_client.post(url, data).status_code == 404
    profile.refresh_from_db()
    assert profile.capabilities == []


@pytest.mark.parametrize("reason", ["expired", "superseded"])
def test_old_workflow_form_cannot_overwrite_ops(prepared, admin_client, mailoutbox, reason):
    from unittest.mock import patch
    from scheduling.editing import EDIT_ERROR, EDIT_MAX_AGE
    from scheduling.features import feature_form

    profile, _ = prepared
    profile.enabled = True
    profile.save(update_fields=["enabled"])
    slug = profile.school.slug
    old = reverse("scheduling:features", args=[slug])
    ops = reverse("ops_school_workflows", args=[slug])
    logs = AdminAuditLog.objects.filter(model_label=profile._meta.label_lower, object_id=str(profile.pk))

    # Simulate a tab opened before the redirect, without publishing a second form.
    age = EDIT_MAX_AGE + 1 if reason == "expired" else 0
    issued = timezone.now().timestamp() - age
    with patch("django.core.signing.time.time", return_value=issued):
        token = feature_form(profile)["edit_revision"].value()
    if reason == "superseded":
        current = admin_client.get(ops).context["form"]["edit_revision"].value()
        assert admin_client.post(ops, {"edit_revision": current, "capabilities": ["lessons"]}).status_code == 302

    response = admin_client.post(old, {"edit_revision": token, "capabilities": ["workshops"]})
    assert response.status_code == 400
    assert EDIT_ERROR.encode() in response.content
    assert f'href="{ops}">Reload saved settings</a>'.encode() in response.content
    profile.refresh_from_db()
    assert profile.capabilities == (["lessons"] if reason == "superseded" else [])
    assert logs.count() == (1 if reason == "superseded" else 0)
    assert not mailoutbox


def test_workspace_round_trip(prepared, admin_client, client, mailoutbox):
    from scheduling.message_models import BookingMessage

    profile, owner = prepared
    school = profile.school
    other = SchoolAdminMembershipFactory(school=school)
    url = access_url(school)
    workspace = reverse("scheduling:workspace", args=[school.slug])
    grants = reverse("ops_school_workflows", args=[school.slug])
    first = reviewed(admin_client, school, workspace=str(owner.user_id))
    client.force_login(owner.user)
    assert client.post(url, first).status_code == 302
    assert client.get(workspace).status_code == 404
    assert not profile.memberships.exists()
    for step in ("first", "off", "restore"):
        active = step != "off"
        action = "on" if active else "off"
        data = first if step == "first" else reviewed(admin_client, school, workspace=action)
        assert admin_client.post(url, data).status_code == 302
        profile.refresh_from_db()
        assert profile.enabled is active
        assert not profile.capabilities and not profile.native_reservations_enabled
        member = profile.memberships.get()
        assert member.user_id == owner.user_id and member.role == "owner" and member.all_locations and member.is_active
        client.force_login(other.user)
        assert client.get(workspace).status_code == 404
        client.force_login(owner.user)
        assert client.get(workspace).status_code == (200 if active else 404)
        assert client.get(grants).status_code == 404
        assert admin_client.get(grants).status_code == (200 if active else 404)
        assert client.get(reverse("school_dashboard", args=[school.slug])).status_code == 200
        assert client.get(reverse("scheduling:public_schedule", args=[school.slug])).status_code == 404
        assert client.get(reverse("scheduling:catalogs", args=[school.slug])).status_code == 404
    logs = AdminAuditLog.objects.filter(model_label="core.school", object_id=str(school.pk), action="change")
    assert logs.count() == 3
    assert logs.earliest("pk").extra["changes"]["initial_scheduling_owner_id"]["new"] == owner.user_id
    assert all(owner.user.email not in str(row.extra) for row in logs)
    assert not mailoutbox and not BookingMessage.objects.exists()


@pytest.mark.parametrize("change", [
    "demoted", "shared", "new_team", "paused", "login", "inactive", "pending", "grants", "calendar",
    "inventory", "room_setup", "email", "public",
])
def test_recheck_before_enabling_workspace(prepared, admin_client, change):
    from scheduling.models import Location

    profile, owner = prepared
    school = profile.school
    data = reviewed(admin_client, school, workspace=str(owner.user_id))
    if change == "demoted":
        owner.role = "editor"
        owner.save()
    elif change == "shared":
        SchoolAdminMembershipFactory(user=owner.user, is_active=False)
    elif change == "new_team":
        SchedulingMembership.objects.create(profile=profile, user=owner.user, role="owner", all_locations=False)
    elif change == "paused":
        owner.user.is_active = False
        owner.user.save()
    elif change == "login":
        owner.user.username = "updated-login"
        owner.user.save()
    elif change == "inactive":
        School.objects.filter(pk=school.pk).update(is_active=False)
    elif change == "pending":
        School.objects.filter(pk=school.pk).update(plan="trial", trial_requires_activation=True, trial_started_at=None)
    elif change == "inventory":
        School.objects.filter(pk=school.pk).update(feature_flags={})
    elif change == "room_setup":
        Location.objects.create(profile=profile, name="Example")
    else:
        values = {"grants": {"capabilities": ["workshops"]}, "calendar": {"calendar_enabled": True},
                  "email": {"notification_preferences": {"party_confirmation": True}},
                  "public": {"native_reservations_enabled": True}}
        SchedulingProfile.objects.filter(pk=profile.pk).update(**values[change])
    admin_client.post(access_url(school), data)
    profile.refresh_from_db()
    assert not profile.enabled and not profile.memberships.filter(all_locations=True).exists()
    assert not AdminAuditLog.objects.filter(model_label="core.school", action="change").exists()


def test_workspace_review_preserves_school_page_publication(prepared, admin_client, client, monkeypatch):
    from core.services.config_loader import SchoolConfig
    from scheduling import school_navigation

    profile, owner = prepared
    school = profile.school
    nav = {"layout": "school", "simplified": True, "public_page_enabled": False}
    config = SchoolConfig({"school": {"slug": school.slug}, "scheduling": {"navigation": nav}})
    monkeypatch.setattr(school_navigation, "load_school_config", lambda slug: config)
    data = reviewed(admin_client, school, workspace=str(owner.user_id))
    nav["public_page_enabled"] = True
    response = admin_client.post(access_url(school), data)
    assert b"Review publication first" in response.content
    profile.refresh_from_db()
    assert not profile.enabled and not profile.memberships.exists()
    nav["public_page_enabled"] = False
    data = reviewed(admin_client, school, workspace=str(owner.user_id))
    assert admin_client.post(access_url(school), data).status_code == 302
    assert client.get(reverse("scheduling:school_public", args=[school.slug])).status_code == 404
    client.force_login(owner.user)
    assert client.get(reverse("scheduling:school_schedule", args=[school.slug])).status_code == 200
    assert client.get(reverse("scheduling:features", args=[school.slug])).status_code == 404


def test_cannot_mix_or_cross_workspace_approvals(prepared, admin_client):
    profile, owner = prepared
    school = profile.school
    other = SchoolAdminMembershipFactory()
    for changes in ({"workspace": str(other.user_id)}, {"workspace": "off"},
                    {"workspace": str(owner.user_id), "inventory_enabled": "on"}):
        response = admin_client.post(access_url(school), proposal(admin_client, school, **changes))
        assert response.context["form"].errors
    first = reviewed(admin_client, school, workspace=str(owner.user_id))
    substitute = SchoolAdminMembershipFactory(school=school)
    admin_client.post(access_url(school), {**first, "workspace": str(substitute.user_id)})
    profile.refresh_from_db()
    assert not profile.enabled and not profile.memberships.exists()


def test_pause_rechecks_saved_records(prepared, admin_client):
    from scheduling.models import LessonClosure, Location

    profile, owner = prepared
    profile.enabled = True
    profile.save()
    profile.memberships.create(user=owner.user, role="owner")
    data = reviewed(admin_client, profile.school, workspace="off")
    studio = Location.objects.create(profile=profile, name="Booked studio")
    LessonClosure.objects.create(location=studio, first_date=timezone.localdate(), last_date=timezone.localdate())
    response = admin_client.post(access_url(profile.school), data)
    assert b"servicing review" in response.content
    profile.refresh_from_db()
    assert profile.enabled and profile.locations.exists()


def test_prepare_refuses_mixed_or_stale_grants(admin_client):
    school = SchoolFactory(plan="starter")
    url = access_url(school)
    data = proposal(admin_client, school, prepare_scheduling="prepare")
    for extra in ({"enabled": "on"}, {"capabilities": "lessons"}, {"plan": "growth"},
                  {"reports_enabled": "on"}, {"inventory_enabled": "on"}):
        assert admin_client.post(url, {**data, **extra}).context["form"].errors
    change = reviewed(admin_client, school, prepare_scheduling="prepare")
    profile = SchedulingProfile.objects.create(school=school, enabled=True, capabilities=["lessons"])
    assert admin_client.post(url, change).status_code == 302
    profile.refresh_from_db()
    school.refresh_from_db()
    assert profile.enabled and profile.capabilities == ["lessons"]
    assert not school.feature_flags and not AdminAuditLog.objects.exists()


@pytest.mark.parametrize("plan", ff.ALL_PLANS)
def test_preview_save_and_retry(client, superuser, plan, mailoutbox):
    client.force_login(superuser)
    flags = {"other": {"token": "not-visible"}, "student_tags_enabled": False,
             "email_notifications_enabled": False, "file_uploads_enabled": 1, "founder_pricing_enabled": True}
    school = SchoolFactory(plan=plan, feature_flags=flags)
    url = access_url(school)
    assert b"not-visible" not in client.get(url + "?edit=1").content
    data = reviewed(client, school, reports_enabled="off")
    school.refresh_from_db()
    assert school.feature_flags == flags and not AdminAuditLog.objects.exists()
    for _ in range(2):
        assert client.post(url, data).status_code == 302
    school.refresh_from_db()
    assert school.feature_flags == {**flags, "reports_enabled": False}
    event = AdminAuditLog.objects.get()
    assert event.actor == superuser
    assert event.extra["changes"] == {"feature_flags": {"reports_enabled": {"old": None, "new": False}}}
    assert "not-visible" not in str(event.extra)
    assert b"No changes" in client.post(url, proposal(client, school)).content
    assert AdminAuditLog.objects.count() == 1 and not mailoutbox


def test_plan_upgrade_is_reviewed_without_activating_ai_or_other_services(client, superuser, mailoutbox):
    client.force_login(superuser)
    school = SchoolFactory(plan="starter", feature_flags={"status_enabled": False})
    data = reviewed(client, school, plan="growth")
    assert client.post(access_url(school), data).status_code == 302
    school.refresh_from_db()
    assert school.plan == "growth" and school.features.custom_statuses_enabled
    assert school.feature_flags == {"status_enabled": False, "ai_summary_enabled": False}
    assert not SchedulingProfile.objects.exists() and not mailoutbox
    changes = AdminAuditLog.objects.get().extra["changes"]
    assert changes["plan"] == {"old": "starter", "new": "growth"}
    assert changes["feature_flags"]["ai_summary_enabled"] == {"old": None, "new": False}


@pytest.mark.parametrize("started", [True, False])
def test_return_to_expired_trial_is_blocked(client, superuser, started):
    client.force_login(superuser)
    school = SchoolFactory(
        plan="pro", trial_started_at=timezone.now() - timedelta(days=400) if started else None,
        trial_end_date=None if started else timezone.now().date() - timedelta(days=2),
    )
    data = proposal(client, school, plan="trial")
    for action in ("preview", "confirm"):
        page = client.post(access_url(school), {**data, "action": action})
        assert b"trial would already be expired" in page.content
        assert not page.context["preview"]
    school.refresh_from_db()
    assert school.plan == "pro" and not AdminAuditLog.objects.exists()


def test_trial_expiring_between_preview_and_confirmation(client, superuser, monkeypatch):
    client.force_login(superuser)
    now = timezone.now()
    school = SchoolFactory(plan="pro", trial_started_at=now, trial_duration_days=1)
    data = reviewed(client, school, plan="trial")
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(days=2))
    assert b"trial would already be expired" in client.post(access_url(school), data).content
    school.refresh_from_db()
    assert school.plan == "pro" and not AdminAuditLog.objects.exists()


def test_subscription_change_invalidates_plan_review(client, superuser):
    client.force_login(superuser)
    school = SchoolFactory(plan="pro")
    data = reviewed(client, school, plan="starter")
    School.objects.filter(pk=school.pk).update(stripe_subscription_id="synthetic-binding")
    assert client.post(access_url(school), data).status_code == 302
    school.refresh_from_db()
    assert school.plan == "pro" and not AdminAuditLog.objects.exists()
    page = client.post(access_url(school), proposal(client, school, plan="starter"))
    assert b"linked Stripe subscription" in page.content and b"synthetic-binding" not in page.content


def test_protected_inputs_and_deferred_trial(client, superuser):
    client.force_login(superuser)
    school = SchoolFactory(trial_requires_activation=True)
    url = access_url(school)
    data = proposal(client, school, leads_enabled="off")
    for attempted in [
        {"plan": "pro"}, {"ai_summary_enabled": "on"}, {"payment_provider": "stripe"},
        {"reports_enabled": ["on", "off"]}, {"email_notifications_enabled": "on"},
        {"leads_conversion_enabled": "on"}, {"new_key": "off"}, {"status_enabled": "invalid"},
        {"feature_flags": "{}"}, {"action": "confirm"}, {"leads_enabled": ""},
        {"inventory_enabled": "on"},
    ]:
        page = client.post(url, {**data, **attempted})
        assert page.status_code == 200 and not page.context["preview"]
        assert page.context["form"].errors
    school.refresh_from_db()
    assert not school.feature_flags and not AdminAuditLog.objects.exists()


def test_review_bound_to_operator_tenant_and_proposal(client, superuser):
    client.force_login(superuser)
    school = SchoolFactory()
    other = SchoolFactory()
    data = reviewed(client, school, leads_enabled="off")
    url = access_url(school)
    assert b"proposal changed" in client.post(url, {**data, "status_enabled": "off"}).content
    assert client.post(access_url(other), data).status_code == 302
    client.force_login(UserFactory(is_staff=True, is_superuser=True))
    assert client.post(url, data).status_code == 302
    member = SchoolAdminMembershipFactory(school=school)
    client.force_login(member.user)
    assert client.post(url, data).status_code == 302
    client.force_login(superuser)
    School.objects.filter(pk=school.pk).update(feature_flags={"external": "changed"})
    assert client.post(url, data).status_code == 302
    school.refresh_from_db()
    other.refresh_from_db()
    assert school.feature_flags == {"external": "changed"} and other.feature_flags == {}
    assert not AdminAuditLog.objects.exists()


@pytest.mark.parametrize("legacy", [True, False])
def test_ordinary_edit_cannot_overwrite_access(client, superuser, legacy):
    client.force_login(superuser)
    school = SchoolFactory(plan="starter", feature_flags={"unknown": 42, "founder_pricing_enabled": False})
    url = reverse("admin:core_school_change", args=[school.pk]) if legacy else reverse("ops_school_detail", args=[school.slug])
    data = dict(slug=school.slug, display_name=school.display_name, default_follow_up_days=2, is_active="on")
    page = client.get(url)
    assert b"id_feature_flags" not in page.content
    if not legacy:
        data["access_revision"] = page.context["form"].access_revision
    for attempt in [{"plan": "growth"}, {"feature_flags": '{"reports_enabled":true}'}]:
        assert client.post(url, {**data, **attempt}).status_code == 200
    assert client.post(url, data).status_code == 302
    school.refresh_from_db()
    assert school.plan == "starter" and school.feature_flags == {"unknown": 42, "founder_pricing_enabled": False}


def test_legacy_post_preserves_trial_dates_and_access(client, superuser):
    client.force_login(superuser)
    end = timezone.localdate() + timedelta(days=14)
    school = SchoolFactory(trial_end_date=end, feature_flags={"reports_enabled": False})
    url = reverse("admin:core_school_change", args=[school.pk])
    original_start = school.trial_started_at
    page = client.get(url)
    assert b'name="trial_end_date"' not in page.content and b'name="trial_started_at' not in page.content
    result = client.post(url, {"slug": school.slug, "display_name": "Corrected", "default_follow_up_days": 2,
                               "trial_end_date": "", "trial_started_at": "", "is_active": "on"})
    assert result.status_code == 302
    school.refresh_from_db()
    assert school.trial_end_date == end and school.trial_started_at == original_start
    assert school.display_name == "Corrected" and school.feature_flags == {"reports_enabled": False}


@pytest.mark.parametrize("injection", [{"feature_flags": '{"reports_enabled":true}'}, {"plan": ""}])
def test_create_requires_known_default_and_no_raw_access(client, superuser, injection):
    client.force_login(superuser)
    url = reverse("ops_school_create")
    response = client.post(url, {"slug": "new-studio", "display_name": "New", "plan": "starter", **injection})
    assert response.context["form"].errors and b"id_feature_flags" not in response.content
    assert not School.objects.filter(slug="new-studio").exists()


def test_stale_school_details_cannot_revert_plan_exceptions_or_terms(client, superuser):
    client.force_login(superuser)
    end = timezone.localdate() + timedelta(days=10)
    school = SchoolFactory(plan="trial", trial_end_date=end)
    url = reverse("ops_school_detail", args=[school.slug])
    old = client.get(url).context["form"]
    assert old.fields["plan"].disabled and "feature_flags" not in old.fields
    data = reviewed(client, school, plan="starter", status_enabled="off")
    assert client.post(access_url(school), data).status_code == 302
    school.refresh_from_db()
    assert school.trial_end_date == end
    school.feature_flags["founder_pricing_enabled"] = True
    school.save(update_fields=["feature_flags"])
    result = client.post(url, {"display_name": "Other edit", "access_revision": old.access_revision})
    assert b"Access or terms changed" in result.content
    missing = client.post(url, {"display_name": "Stale edit", "trial_end_date": ""})
    assert b"Access or terms changed" in missing.content
    school.refresh_from_db()
    assert school.plan == "starter" and school.trial_end_date == end
    assert school.feature_flags == {"status_enabled": False, "founder_pricing_enabled": True}


def test_restoration_does_not_revalidate_an_old_confirmation(client, superuser):
    client.force_login(superuser)
    school = SchoolFactory()
    url = access_url(school)
    old = reviewed(client, school, leads_enabled="off")
    assert client.post(url, old).status_code == 302
    restore = reviewed(client, school, leads_enabled="inherit")
    assert client.post(url, restore).status_code == 302
    assert client.post(url, old).status_code == 302
    school.refresh_from_db()
    assert school.feature_flags == {} and AdminAuditLog.objects.count() == 2
