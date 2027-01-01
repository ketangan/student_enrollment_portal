"""
Integration tests for login / logout auth flows.
Covers redirect logic, session lifecycle, edge cases, and the /admin/login/ redirect fix.
"""
import pytest
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, School, SchoolAdminMembership


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(
        username="su", email="su@test.com", password="pass123"
    )


@pytest.fixture
def school(db):
    return School.objects.create(
        slug="auth-test-school", display_name="Auth Test School",
        plan="trial", trial_started_at=timezone.now(),
    )


@pytest.fixture
def school_b(db):
    return School.objects.create(
        slug="auth-test-school-b", display_name="School B",
        plan="trial", trial_started_at=timezone.now(),
    )


def _make_user(username, password="pass123", **kwargs):
    return User.objects.create_user(username=username, password=password, **kwargs)


def _membership(user, school, role="owner", is_active=True):
    return SchoolAdminMembership.objects.create(
        user=user, school=school, role=role, is_active=is_active
    )


# ── /admin/login/ redirect fix ────────────────────────────────────────────────

@pytest.mark.django_db
def test_admin_login_url_redirects_to_app_login(client):
    """Anyone hitting /admin/login/ (e.g. old bookmark) lands on /login/."""
    r = client.get("/admin/login/")
    assert r.status_code == 302
    assert r["Location"] == "/login/"


@pytest.mark.django_db
def test_admin_login_url_post_also_redirects(client):
    """/admin/login/ POST (e.g. Jazzmin form submit) also gets redirected."""
    r = client.post("/admin/login/", {"username": "x", "password": "y"})
    assert r.status_code == 302
    assert r["Location"] == "/login/"


@pytest.mark.django_db
def test_admin_root_unauthenticated_ultimately_reaches_login(client):
    """/admin/ when unauthenticated: Django redirects → /admin/login/ → our redirect → /login/."""
    r = client.get("/admin/", follow=True)
    final_url = r.redirect_chain[-1][0]
    assert final_url == "/login/"


# ── Login redirect logic ──────────────────────────────────────────────────────

@pytest.mark.django_db
def test_superuser_redirected_to_ops_dashboard(client, superuser):
    r = client.post(reverse("login"), {"username": "su", "password": "pass123"})
    assert r.status_code == 302
    assert r["Location"] == reverse("ops_dashboard")


@pytest.mark.django_db
def test_school_admin_redirected_to_their_dashboard(client, school, db):
    user = _make_user("sadmin")
    _membership(user, school)
    r = client.post(reverse("login"), {"username": "sadmin", "password": "pass123"})
    assert r.status_code == 302
    assert r["Location"] == reverse("school_dashboard", kwargs={"school_slug": school.slug})


@pytest.mark.django_db
def test_user_with_multiple_memberships_lands_on_first_active(client, school, school_b, db):
    """User with memberships at two schools lands on whichever .first() returns."""
    user = _make_user("multi")
    _membership(user, school)
    _membership(user, school_b)
    r = client.post(reverse("login"), {"username": "multi", "password": "pass123"})
    assert r.status_code == 302
    location = r["Location"]
    assert "/schools/" in location and "/admin/" in location


@pytest.mark.django_db
def test_user_with_no_membership_is_logged_out_and_returned_to_login(client, db):
    """A plain user with no school membership cannot land anywhere — gets logged out."""
    _make_user("nomem")
    r = client.post(reverse("login"), {"username": "nomem", "password": "pass123"})
    assert r.status_code == 302
    assert r["Location"] == reverse("login")
    # Session must not carry an authenticated user after this
    assert not client.session.get("_auth_user_id")


@pytest.mark.django_db
def test_user_with_only_inactive_membership_is_treated_as_no_membership(client, school, db):
    user = _make_user("inactive_mem")
    _membership(user, school, is_active=False)
    r = client.post(reverse("login"), {"username": "inactive_mem", "password": "pass123"})
    assert r.status_code == 302
    assert r["Location"] == reverse("login")


@pytest.mark.django_db
def test_login_respects_safe_next_param(client, school, db):
    """?next= pointing to a same-host path is respected."""
    user = _make_user("nextu")
    _membership(user, school)
    target = f"/schools/{school.slug}/admin/submissions/"
    r = client.post(reverse("login") + f"?next={target}", {
        "username": "nextu", "password": "pass123",
    })
    assert r.status_code == 302
    assert r["Location"] == target


@pytest.mark.django_db
def test_login_ignores_external_next_param(client, school, db):
    """?next= pointing to an external domain is ignored — falls back to normal redirect."""
    user = _make_user("extu")
    _membership(user, school)
    r = client.post(reverse("login") + "?next=https://evil.com/steal", {
        "username": "extu", "password": "pass123",
    })
    assert r.status_code == 302
    assert "evil.com" not in r["Location"]


@pytest.mark.django_db
def test_already_authenticated_get_to_login_redirects_away(client, school, db):
    """Visiting /login/ when already logged in bounces you to your dashboard."""
    user = _make_user("already")
    _membership(user, school)
    client.force_login(user)
    r = client.get(reverse("login"))
    assert r.status_code == 302
    assert r["Location"] == reverse("school_dashboard", kwargs={"school_slug": school.slug})


# ── Credential rejection ──────────────────────────────────────────────────────

@pytest.mark.django_db
def test_wrong_password_returns_200_with_error(client, db):
    _make_user("wrongpw")
    r = client.post(reverse("login"), {"username": "wrongpw", "password": "nope"})
    assert r.status_code == 200
    assert b"Invalid credentials" in r.content


@pytest.mark.django_db
def test_nonexistent_user_returns_200_with_error(client, db):
    r = client.post(reverse("login"), {"username": "ghost", "password": "x"})
    assert r.status_code == 200
    assert b"Invalid credentials" in r.content


@pytest.mark.django_db
def test_empty_credentials_returns_200_with_error(client, db):
    r = client.post(reverse("login"), {"username": "", "password": ""})
    assert r.status_code == 200
    assert b"Invalid credentials" in r.content


@pytest.mark.django_db
def test_inactive_user_cannot_log_in(client, db):
    _make_user("inactive_u", is_active=False)
    r = client.post(reverse("login"), {"username": "inactive_u", "password": "pass123"})
    assert r.status_code == 200
    assert not client.session.get("_auth_user_id")


# ── Logout ────────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_logout_post_clears_session_and_redirects(client, school, db):
    user = _make_user("logmeout")
    _membership(user, school)
    client.force_login(user)
    assert client.session.get("_auth_user_id")
    r = client.post(reverse("logout"))
    assert r.status_code == 302
    assert r["Location"] == reverse("login")
    assert not client.session.get("_auth_user_id")


@pytest.mark.django_db
def test_logout_get_rejected_405(client, school, db):
    user = _make_user("getlogout")
    _membership(user, school)
    client.force_login(user)
    r = client.get(reverse("logout"))
    assert r.status_code == 405


@pytest.mark.django_db
def test_logout_when_not_logged_in_still_redirects(client):
    r = client.post(reverse("logout"))
    assert r.status_code == 302
    assert r["Location"] == reverse("login")


# ── Session lifecycle (simulates multiple tabs / requests) ────────────────────

@pytest.mark.django_db
def test_session_persists_across_subsequent_requests(client, school, db):
    """After login, session keeps the user authenticated across requests.
    /login/ returns 302 (redirect away) when authenticated, 200 when not."""
    user = _make_user("persistent")
    _membership(user, school)
    client.post(reverse("login"), {"username": "persistent", "password": "pass123"})
    r1 = client.get(reverse("login"))
    r2 = client.get(reverse("login"))
    assert r1.status_code == 302
    assert r2.status_code == 302


@pytest.mark.django_db
def test_logout_invalidates_session_for_all_subsequent_requests(client, school, db):
    """After logout, the session is gone — /login/ returns 200 (not authenticated)."""
    user = _make_user("invalidate")
    _membership(user, school)
    client.force_login(user)
    client.post(reverse("logout"))
    r = client.get(reverse("login"))
    assert r.status_code == 200
    assert not client.session.get("_auth_user_id")


@pytest.mark.django_db
def test_two_separate_clients_have_independent_sessions(school, db):
    """Two browser sessions (different clients) are fully independent."""
    user_a = _make_user("user_a")
    user_b = _make_user("user_b")
    _membership(user_a, school)
    _membership(user_b, school)

    client_a = Client()
    client_b = Client()

    client_a.force_login(user_a)
    client_b.force_login(user_b)

    # Logging out client_a does not affect client_b — client_b still authenticated
    client_a.post(reverse("logout"))
    assert not client_a.session.get("_auth_user_id")
    assert client_b.session.get("_auth_user_id") == str(user_b.pk)


@pytest.mark.django_db
def test_login_from_two_accounts_sequentially_on_same_client(client, school, db):
    """Logging in as a second user on the same client replaces the first session."""
    user_a = _make_user("seq_a")
    user_b = _make_user("seq_b")
    _membership(user_a, school)
    _membership(user_b, school)

    client.post(reverse("login"), {"username": "seq_a", "password": "pass123"})
    session_a_key = client.session.session_key

    client.post(reverse("logout"))
    client.post(reverse("login"), {"username": "seq_b", "password": "pass123"})
    session_b_key = client.session.session_key

    # New session key issued after re-login (session fixation protection)
    assert session_a_key != session_b_key
    assert client.session.get("_auth_user_id") == str(user_b.pk)


# ── Email-based login (EmailBackend) ─────────────────────────────────────────

@pytest.mark.django_db
def test_login_with_email_succeeds(client, school, db):
    """A user can log in using their email address instead of username."""
    user = _make_user("emily", email="emily@sbmc.org")
    _membership(user, school)
    r = client.post(reverse("login"), {"username": "emily@sbmc.org", "password": "pass123"})
    assert r.status_code == 302
    assert client.session.get("_auth_user_id") == str(user.pk)


@pytest.mark.django_db
def test_login_with_email_is_case_insensitive(client, school, db):
    """Email lookup is case-insensitive — EMILY@SBMC.ORG matches emily@sbmc.org."""
    user = _make_user("emily2", email="emily@sbmc.org")
    _membership(user, school)
    r = client.post(reverse("login"), {"username": "EMILY@SBMC.ORG", "password": "pass123"})
    assert r.status_code == 302
    assert client.session.get("_auth_user_id") == str(user.pk)


@pytest.mark.django_db
def test_login_with_username_still_works_after_email_backend(client, school, db):
    """Adding EmailBackend does not break username login."""
    user = _make_user("admin_user", email="admin@example.com")
    _membership(user, school)
    r = client.post(reverse("login"), {"username": "admin_user", "password": "pass123"})
    assert r.status_code == 302
    assert client.session.get("_auth_user_id") == str(user.pk)


@pytest.mark.django_db
def test_login_with_email_wrong_password_fails(client, db):
    """Correct email but wrong password must not authenticate."""
    _make_user("em3", email="em3@example.com")
    r = client.post(reverse("login"), {"username": "em3@example.com", "password": "wrong"})
    assert r.status_code == 200
    assert not client.session.get("_auth_user_id")


@pytest.mark.django_db
def test_login_with_unknown_email_fails(client, db):
    """Email that matches no user must not authenticate."""
    r = client.post(reverse("login"), {"username": "nobody@nowhere.com", "password": "pass123"})
    assert r.status_code == 200
    assert not client.session.get("_auth_user_id")


@pytest.mark.django_db
def test_login_email_inactive_user_blocked(client, db):
    """An inactive user cannot log in via email."""
    _make_user("inact_em", email="inact@example.com", is_active=False)
    r = client.post(reverse("login"), {"username": "inact@example.com", "password": "pass123"})
    assert r.status_code == 200
    assert not client.session.get("_auth_user_id")


# ── Login audit logging ───────────────────────────────────────────────────────

@pytest.mark.django_db
def test_successful_login_creates_login_ok_audit_entry(client, school, db):
    """A successful login writes a login_ok entry tied to the user."""
    user = _make_user("audit_ok")
    _membership(user, school)
    client.post(reverse("login"), {"username": "audit_ok", "password": "pass123"})
    entry = AdminAuditLog.objects.filter(
        model_label="auth.user",
        object_id=str(user.pk),
        extra__name="login_ok",
    ).first()
    assert entry is not None
    assert entry.actor == user  # login() sets request.user before we log


@pytest.mark.django_db
def test_failed_login_known_user_creates_login_fail_entry(client, db):
    """A failed login for a known username writes a login_fail entry tied to that user."""
    user = _make_user("audit_fail")
    client.post(reverse("login"), {"username": "audit_fail", "password": "wrong"})
    entry = AdminAuditLog.objects.filter(
        model_label="auth.user",
        object_id=str(user.pk),
        extra__name="login_fail",
    ).first()
    assert entry is not None
    assert entry.actor_type == "visitor" and entry.actor_id is None
    assert entry.extra["username_attempted"] == "audit_fail"


@pytest.mark.django_db
def test_failed_login_unknown_user_still_creates_audit_entry(client, db):
    """A failed login for a non-existent username still writes an audit entry (no object_id)."""
    client.post(reverse("login"), {"username": "doesnotexist", "password": "not-a-real-password"})
    entry = AdminAuditLog.objects.filter(
        extra__name="login_fail",
    ).first()
    assert entry is not None
    assert entry.object_id == ""
    # Never store arbitrary input (including a pasted link) as a username.
    assert entry.extra == {"name": "login_fail", "reason": "Invalid credentials"}


@pytest.mark.django_db
def test_login_failure_reasons_are_operator_only(client, school):
    user = _make_user("disabled", is_active=False)
    response = client.post("/login/", {"username": user.username, "password": "pass123"})
    assert b"Account disabled" not in response.content
    event = AdminAuditLog.objects.get(object_id=str(user.pk), extra__name="login_fail")
    assert event.extra["reason"] == "Account disabled; password unverified"
    user.is_active = True
    user.save()
    response = client.post("/login/", {"username": user.username, "password": "pass123"})
    assert response.url == "/login/" and "_auth_user_id" not in client.session
    assert not AdminAuditLog.objects.filter(extra__name="login_ok").exists()
    assert AdminAuditLog.objects.filter(extra__reason="Password accepted; no accessible workspace",
                                        object_id=str(user.pk)).count() == 1


@pytest.mark.django_db
def test_rate_limited_login_is_audited_without_authentication(client, settings, monkeypatch):
    from django.core.cache import cache
    from unittest.mock import Mock
    monkeypatch.setattr("django_ratelimit.core.time", Mock(time=lambda: 10000))
    settings.RATELIMIT_ENABLE = True
    cache.clear()
    try:
        for _ in range(10):
            assert client.post("/login/", {}, REMOTE_ADDR="192.0.2.97").status_code == 200
        monkeypatch.setattr("core.views_login.AuthenticationForm", lambda *a, **kw: pytest.fail("not blocked"))
        for _ in range(50):
            assert client.post("/login/", {}, REMOTE_ADDR="192.0.2.97").status_code == 403
        assert AdminAuditLog.objects.filter(extra__name="login_fail").count() == 11
        event = AdminAuditLog.objects.get(extra__reason="Too many attempts")
        assert event.actor_type == "visitor" and not event.object_id
    finally:
        cache.clear()


@pytest.mark.django_db
@pytest.mark.parametrize("source,other,proxied", [
    ("192.0.2.21", "192.0.2.22", False),
    ("2001:db8:1::21", "2001:db8:2::21", False),
    ("1.1.1.1", "8.8.8.8", True),
    ("2606:4700:4700::1111", "2001:4860:4860::8888", True),
])
def test_password_limit_isolates_sources_and_recovers_next_window(settings, monkeypatch, school, source, other, proxied):
    from ipaddress import ip_network
    from unittest.mock import Mock

    settings.RATELIMIT_ENABLE = True
    settings.TRUSTED_INGRESS_NETWORKS = (ip_network("10.0.0.0/28"),) if proxied else ()
    settings.CACHES = {"default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": f"login-window-{source}",
    }}
    clock = Mock()
    clock.time.return_value = 10000
    monkeypatch.setattr("django_ratelimit.core.time", clock)
    user = _make_user("school-staff")
    _membership(user, school)
    credentials = {"username": user.username, "password": "pass123"}
    login = reverse("login")

    def visitor(address):
        if proxied:
            return Client(REMOTE_ADDR="10.0.0.1", HTTP_CF_CONNECTING_IP=address)
        return Client(REMOTE_ADDR=address)

    browser = visitor(source)
    assert browser.get(login).status_code == 200
    for attempt in range(10):
        # One visitor can be served by different ingress peers within a window.
        peer = {"REMOTE_ADDR": "10.0.0.2"} if proxied and attempt % 2 else {}
        assert browser.post(login, {"username": user.username, "password": "incorrect"}, **peer).status_code == 200

    assert browser.post(login, credentials).status_code == 403
    assert AdminAuditLog.objects.get(extra__reason="Too many attempts").ip_address == source
    assert "_auth_user_id" not in browser.session
    assert browser.get(login).status_code == 200
    assert not AdminAuditLog.objects.filter(extra__name="login_ok").exists()
    assert visitor(other).post(login, credentials).url == reverse("school_dashboard", args=[school.slug])
    clock.time.return_value += 61
    assert browser.post(login, credentials).url == reverse("school_dashboard", args=[school.slug])
    assert browser.session["_auth_user_id"] == str(user.pk)
    successes = AdminAuditLog.objects.filter(extra__name="login_ok")
    assert set(successes.values_list("ip_address", flat=True)) == {source, other}


@pytest.mark.django_db
def test_ambiguous_login_failure_is_not_attached_to_either_account(client):
    _make_user("common@example.test")
    _make_user("other", email="common@example.test")
    client.post("/login/", {"username": "common@example.test", "password": "synthetic"})
    assert not AdminAuditLog.objects.get(extra__name="login_fail").object_id
