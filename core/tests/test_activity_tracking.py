"""
Tests for activity tracking (page view logging) feature.

Covers:
- _log_page_view logs when activity_tracking_enabled=True
- _log_page_view skips when activity_tracking_enabled=False
- All 5 instrumented views write a log entry when tracking is on
- Ops toggle enables / disables tracking
- Toggle is superuser-only
"""
import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, School, SchoolAdminMembership, Submission

def test_legacy_edit_values_are_preserved_without_showing_secrets():
    log = AdminAuditLog(extra={"changes": {"plan": {"old": "starter", "new": "pro"},
                                         "password": {"old": "private", "new": "sensitive"}}})
    assert list(log.change_rows) == [
        {"field": "plan", "paired": True, "before": "starter", "after": "pro"},
        {"field": "password", "value": "Redacted"},
    ]



# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(
        username="act_super", email="act_super@test.com", password="testpass123"
    )


@pytest.fixture
def school_admin(db):
    return User.objects.create_user(
        username="act_admin", email="act_admin@test.com", password="testpass123",
        is_staff=True,
    )


@pytest.fixture
def tracking_school(db):
    return School.objects.create(
        slug="tracking-school", display_name="Tracking School",
        plan="starter", activity_tracking_enabled=True,
    )


@pytest.fixture
def non_tracking_school(db):
    return School.objects.create(
        slug="non-tracking-school", display_name="Non-Tracking School",
        plan="starter", activity_tracking_enabled=False,
    )


@pytest.fixture
def membership(db, school_admin, tracking_school):
    SchoolAdminMembership.objects.create(user=school_admin, school=tracking_school)
    return tracking_school


# ── Unit: _log_page_view helper ───────────────────────────────────────────────

@pytest.mark.django_db
def test_log_page_view_logs_when_enabled(rf, tracking_school, school_admin):
    from core.views_school_common import _log_page_view

    request = rf.get("/")
    request.user = school_admin

    _log_page_view(request, tracking_school, "dashboard")

    entry = AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(tracking_school.pk),
        action="action",
    ).first()
    assert entry is not None
    assert entry.extra.get("page") == "dashboard"
    assert entry.extra.get("name") == "page_view"


@pytest.mark.django_db
def test_log_page_view_skips_when_disabled(rf, non_tracking_school, school_admin):
    from core.views_school_common import _log_page_view

    request = rf.get("/")
    request.user = school_admin

    _log_page_view(request, non_tracking_school, "dashboard")

    assert not AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(non_tracking_school.pk),
        extra__page="dashboard",
    ).exists()


def test_level_is_scoped_idempotent_and_audited(client, superuser, non_tracking_school, tracking_school):
    client.force_login(superuser)
    school = non_tracking_school
    url = reverse("ops_activity_tracking_toggle", args=[school.slug])
    assert client.post(url, {"level": "off"}).status_code == 400
    prior = "standard"
    for index, level in enumerate(["essential", "detailed", "standard", "essential"], 1):
        for _ in range(2):
            assert client.post(url, {"level": level}).status_code == 302
        school.refresh_from_db()
        tracking_school.refresh_from_db()
        assert school.audit_level == level and tracking_school.audit_level == "detailed"
        events = AdminAuditLog.objects.filter(extra__name="audit_level_updated")
        assert events.count() == index
        event = events.latest("pk")
        assert event.actor == superuser and event.object_id == str(school.pk)
        assert event.changes["audit_level"] == {"from": prior, "to": level}
        prior = level


def test_audit_actor_snapshot_and_source_filters(client, superuser, school_admin):
    client.force_login(superuser)
    name, pk = school_admin.username, school_admin.pk
    log = AdminAuditLog.objects.create(actor=school_admin, action="change", object_repr="Manual change",
        ip_address="192.0.2.77", changes={"seats": {"from": 0, "to": 1}, "enabled": False})
    school_admin.username = "renamed"
    school_admin.save()
    assert AdminAuditLog.objects.get(pk=log.pk).actor_label == name
    school_admin.delete()
    log.refresh_from_db()
    assert log.actor_id is None and log.actor_reference == str(pk) and log.actor_label == name
    AdminAuditLog.objects.create(actor_type="customer", action="change", model_label="scheduling.reservation",
                                 changes={"action": "guest_list_submitted"})
    url = reverse("ops_audit_log")
    html = client.get(url, {"actor": name, "source": "staff"}).content.decode()
    assert "Manual change" in html and "Guest list submitted" not in html
    assert "<del>0</del>" in html and "<dd>False</dd>" in html
    assert ">IP</th>" not in html and html.count("192.0.2.77") == 1
    html = client.get(url, {"source": "customer"}).content.decode()
    assert "Guest list submitted" in html and "Manual change" not in html
    assert AdminAuditLog().actor_label == "Unknown"



@pytest.mark.django_db
def test_log_page_view_includes_extra_fields(rf, tracking_school, school_admin):
    from core.views_school_common import _log_page_view

    request = rf.get("/")
    request.user = school_admin

    _log_page_view(request, tracking_school, "submission_detail",
                   submission_id=42, student="Jane Doe")

    entry = AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(tracking_school.pk),
        action="action",
    ).first()
    assert entry is not None
    assert entry.extra.get("page") == "submission_detail"
    assert entry.extra.get("submission_id") == 42
    assert entry.extra.get("student") == "Jane Doe"


# ── Integration: dashboard view logs page view ────────────────────────────────

@pytest.mark.django_db
def test_dashboard_view_logs_page_view(client, membership, school_admin):
    client.force_login(school_admin)
    client.get(reverse("school_dashboard", kwargs={"school_slug": "tracking-school"}))

    assert AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(membership.pk),
        extra__page="dashboard",
    ).exists()


@pytest.mark.django_db
def test_submissions_list_logs_page_view(client, membership, school_admin):
    client.force_login(school_admin)
    client.get(reverse("school_submissions", kwargs={"school_slug": "tracking-school"}))

    assert AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(membership.pk),
        extra__page="submissions_list",
    ).exists()


def test_ops_groups_only_routine_views_and_keeps_all_evidence(client, membership, school_admin, superuser):
    client.force_login(school_admin)
    for _ in range(7):
        client.get(reverse("school_submissions", args=[membership.slug]))
    for _ in range(2):
        AdminAuditLog.objects.create(actor=school_admin, model_label="core.school", action="action",
                                     object_id=str(membership.pk), extra={"name": "page_view", "page": "submission_detail"})
    for extra in ({}, {"name": "export_csv"}, {"name": "login_fail"}, {"name": "login_fail"}):
        AdminAuditLog.objects.create(action="action", extra=extra)
    url = reverse("ops_audit_log")
    client.force_login(superuser)
    response = client.get(url)
    assert response.context["total_count"] == 13
    assert [len(row.view_requests) for row in response.context["audit_rows"]] == [1] * 6 + [7]
    assert response.content.count(b"<dt>Recorded IP</dt>") == 1
    assert response.content.count(b"Viewed submissions list") == 1
    assert response.content.count(b"<time ") == 7
    assert client.get(url, {"hide_page_views": "0"}).context["total_count"] == 13
    hidden = client.get(url, {"hide_page_views": "1"})
    assert hidden.context["total_count"] == 6
    assert b"Viewed submissions list" not in hidden.content
    views = client.get(url, {"q": "page_view"})
    assert views.context["total_count"] == 9
    assert views.content.count(b"Viewed submissions list") == 1
    assert views.content.count(b"<time ") == 7
    assert AdminAuditLog.objects.count() == 13


def test_routine_only_day_is_visible_with_actor_and_date_filters(client, superuser, membership, school_admin):
    client.force_login(school_admin)
    client.get(reverse("school_submissions", args=[membership.slug]))
    client.force_login(superuser)
    day = timezone.localdate().isoformat()
    filters = {"actor": school_admin.username, "date_from": day, "date_to": day}
    url = reverse("ops_audit_log")
    result = client.get(url, filters)
    assert result.context["total_count"] == 1
    assert b"Viewed submissions list" in result.content
    filters["hide_page_views"] = "1"
    assert client.get(url, filters).context["total_count"] == 0
    assert client.get(url, {**filters, "q": "page_view"}).context["total_count"] == 1


def test_routine_views_keep_each_recorded_address_without_splitting_the_visit(client, superuser, school_admin):
    now = timezone.now()
    addresses = ["192.0.2.1", "2001:db8::1", None] * 3
    for age, address in zip((0, 0, 0, 1, 1, 2, 2, 6, 13), addresses):
        event = AdminAuditLog.objects.create(actor=school_admin, model_label="core.school", object_id="1",
            action="action", extra={"name": "page_view", "page": "submissions_list"}, ip_address=address)
        AdminAuditLog.objects.filter(pk=event.pk).update(created_at=now - timezone.timedelta(seconds=age))
    records = AdminAuditLog.objects.filter(actor=school_admin).order_by("-created_at", "-pk")
    before = list(records.values_list("pk", "created_at", "ip_address"))
    client.force_login(superuser)
    response = client.get(reverse("ops_audit_log"), {"q": "page_view"})
    assert response.context["total_count"] == 9
    assert response.content.count(b"Viewed submissions list") == 1
    assert response.content.count(b"<time ") == 9
    assert b"<dt>Recorded IP</dt>" not in response.content
    for label in (b"192.0.2.1", b"2001:db8::1", b"Not recorded"):
        assert response.content.count(label) == 3
    [row] = response.context["audit_rows"]
    assert row.view_requests == [{"time": time, "ip": ip} for _, time, ip in before]
    assert list(records.values_list("pk", "created_at", "ip_address")) == before


@pytest.mark.parametrize("difference", [
    {"actor_id": 2}, {"object_id": "2"}, {"environment": "production"},
    {"user_agent": "Other"}, {"path": "/other/"}, {"changes": {"value": "changed"}},
    {"extra": {"name": "page_view", "page": "reports"}}, {"extra": {"name": "login_ok"}},
])
def test_routine_views_do_not_merge_across_context_or_intervening_events(difference):
    from core.services.audit_display import group_page_views
    values = dict(created_at=timezone.now(), actor_id=1, object_id="1", action="action",
                  model_label="core.school", environment="demo", extra={"name": "page_view", "page": "dashboard"})
    events = [AdminAuditLog(**values), AdminAuditLog(**(values | difference)), AdminAuditLog(**values)]
    assert group_page_views(events) == events


def test_routine_view_window_does_not_slide():
    from core.services.audit_display import group_page_views
    now = timezone.now()
    events = [AdminAuditLog(created_at=now - timezone.timedelta(seconds=age), actor_id=1, object_id="1",
                            model_label="core.school", action="action", extra={"name": "page_view", "page": "leads_list"})
              for age in (0, 15, 30, 31, 62)]
    assert [len(row.view_requests) for row in group_page_views(events)] == [3, 1, 1]


# ── Ops toggle ────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_ops_toggle_enables_tracking(client, superuser, non_tracking_school):
    client.force_login(superuser)
    resp = client.post(
        reverse("ops_activity_tracking_toggle", kwargs={"slug": non_tracking_school.slug})
    )
    assert resp.status_code == 302
    non_tracking_school.refresh_from_db()
    assert non_tracking_school.activity_tracking_enabled is True


@pytest.mark.django_db
def test_ops_toggle_disables_tracking(client, superuser, tracking_school):
    client.force_login(superuser)
    resp = client.post(
        reverse("ops_activity_tracking_toggle", kwargs={"slug": tracking_school.slug})
    )
    assert resp.status_code == 302
    tracking_school.refresh_from_db()
    assert tracking_school.activity_tracking_enabled is False


@pytest.mark.django_db
def test_ops_toggle_requires_superuser(client, school_admin, tracking_school):
    client.force_login(school_admin)
    try:
        client.post(
            reverse("ops_activity_tracking_toggle", kwargs={"slug": tracking_school.slug})
        )
    except PermissionError:
        pass
    tracking_school.refresh_from_db()
    assert tracking_school.activity_tracking_enabled is True


@pytest.mark.django_db
def test_ops_toggle_logs_audit_entry(client, superuser, non_tracking_school):
    client.force_login(superuser)
    client.post(
        reverse("ops_activity_tracking_toggle", kwargs={"slug": non_tracking_school.slug})
    )
    assert AdminAuditLog.objects.filter(
        model_label="core.school",
        object_id=str(non_tracking_school.pk),
        extra__name="activity_tracking_enabled",
    ).exists()
