"""Synthetic school credentials: no provider interaction or real customer data."""
import json
import os
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.urls import resolve, reverse
from django.views.debug import SafeExceptionReporterFilter

from core.admin.schools import SchoolAdmin
from core.models import AdminAuditLog, OpsError, School, SchoolAdminMembership
from scheduling.models import SchedulingProfile

pytestmark = pytest.mark.django_db

SAVED = {
    "app_fee_stripe_secret_key": "sk_test_synthetic_original",
    "smtp_password": "synthetic-mail-original",
    "lead_webhook_token": "synthetic-webhook-original",
}
REPLACEMENTS = {
    "app_fee_stripe_secret_key": "sk_test_synthetic_replacement",
    "smtp_password": "synthetic-mail-replacement",
}


@pytest.fixture
def business():
    return School.objects.create(slug="credential-check", display_name="Synthetic Studio",
                                 plan="custom", **SAVED)


@pytest.fixture
def operator(client):
    user = User.objects.create_superuser("synthetic-ops")
    client.force_login(user)
    return user


def edit_data(business=None, **changes):
    if business:
        from core.forms_ops import OpsSchoolEditForm
        changes["access_revision"] = OpsSchoolEditForm(instance=business).access_revision
    return {"display_name": "Synthetic Studio", "plan": "custom", "is_active": "on",
            "feature_flags": "{}", **changes}


def assert_private(content):
    for value in (*SAVED.values(), *REPLACEMENTS.values()):
        assert value not in content


@pytest.mark.parametrize("profile", ["enrollment", "scheduling", "mixed"])
def test_school_edit_records_only_safe_values(client, operator, business, profile, mailoutbox):
    other = School.objects.create(slug="independent", display_name="Independent", **SAVED)
    if profile != "enrollment":
        SchedulingProfile.objects.create(school=business, enabled=True, capabilities=["workshops", "reservations"])
    if profile != "scheduling":
        SchoolAdminMembership.objects.create(school=business, user=User.objects.create_user("enrollment-owner"))
    url = reverse("ops_school_detail", args=[business.slug])
    business.feature_flags = {"extension": {"token": "synthetic-extension"}}
    business.save(update_fields=["feature_flags"])
    response = client.post(url, edit_data(business, display_name="Renamed Studio", **REPLACEMENTS))
    assert response.status_code == 302
    business.refresh_from_db()
    for key, value in REPLACEMENTS.items():
        assert getattr(business, key) == value
    event = AdminAuditLog.objects.get(model_label="core.school", object_id=str(business.pk),
                                      extra__name="edit_school")
    assert event.actor == operator
    payload = json.dumps([event.changes, event.extra, event.human_summary])
    assert_private(payload)
    assert "synthetic-extension" not in payload
    changes = event.extra["changes"]
    assert changes["display_name"] == {"old": "Synthetic Studio", "new": "Renamed Studio"}
    assert all(changes[field] == "Changed" for field in REPLACEMENTS)
    other.refresh_from_db()
    assert other.smtp_password == SAVED["smtp_password"]
    assert not mailoutbox
    assert_private(client.get(url).content.decode())


def test_school_audit_preserves_boolean_history_and_non_secret_fields(client, operator, business):
    business.feature_flags = {"enable_email_branding": True, "removed": False, "number": True,
                              "same": True, "extension": {"token": "old-synthetic-token"}}
    business.save(update_fields=["feature_flags"])
    flags = {"enable_email_branding": False, "added": True, "same": True,
             "extension": {"token": "new-synthetic-token"}, "number": 1, "explicit_null": None}
    fields = {
        "website_url": "https://studio.example.org/", "smtp_host": "mail.example.org",
        "smtp_username": "synthetic", "smtp_from_email": "info@example.org",
        "app_fee_stripe_public_key": "pk_test_example", "stripe_customer_id": "cus_example",
        "stripe_subscription_id": "sub_example",
    }
    url = reverse("ops_school_detail", args=[business.slug])
    from core.services.audit_display import flag_diff
    # Legacy diffs must remain redacted even though Ops no longer accepts raw JSON.
    legacy_changes = flag_diff(business.feature_flags, flags)
    assert client.post(url, edit_data(business, **fields)).status_code == 302
    entry = AdminAuditLog.objects.get(extra__name="edit_school")
    changes = entry.extra["changes"]
    assert "feature_flags" not in changes
    assert legacy_changes == {
        "enable_email_branding": {"old": True, "new": False},
        "removed": {"old": False, "new": None},
        "added": {"old": None, "new": True},
        "extension": "Changed", "number": "Changed", "explicit_null": "Changed",
    }
    for name, value in fields.items():
        assert changes[name] == {"old": "", "new": value}
    assert "synthetic-token" not in json.dumps(entry.extra)
    entry.extra["changes"]["feature_flags"] = legacy_changes
    entry.save(update_fields=["extra"])
    for route, args in (("ops_audit_log", []), ("admin:core_adminauditlog_change", [entry.pk])):
        response = client.get(reverse(route, args=args))
        assert response.status_code == 200
        assert "enable_email_branding" in response.content.decode()
        assert "synthetic-token" not in response.content.decode()
    assert "feature_flags.enable_email_branding" in client.get(url).content.decode()


def test_audit_uses_saved_overrides_when_founder_checkbox_removes_flag(client, operator, business):
    business.feature_flags = {"founder_pricing_enabled": True, "reports_enabled": True}
    business.save(update_fields=["feature_flags"])
    data = edit_data(business)
    assert client.post(reverse("ops_school_detail", args=[business.slug]), data).status_code == 302
    business.refresh_from_db()
    assert business.feature_flags == {"reports_enabled": True}
    changes = AdminAuditLog.objects.get(extra__name="edit_school").extra["changes"]
    assert changes["feature_flags"] == {"founder_pricing_enabled": {"old": True, "new": None}}


def test_invalid_email_override_cannot_silently_restore_delivery(client, operator, business):
    business.feature_flags = {"email_notifications_enabled": False}
    business.save(update_fields=["feature_flags"])
    url = reverse("ops_school_detail", args=[business.slug])
    response = client.post(url, edit_data(business, feature_flags=json.dumps({"email_notifications_enabled": "false"})))
    assert b"Use School Email Delivery" in response.content
    business.refresh_from_db()
    assert not business.allows_email() and business.email_notifications_since is None


def test_blank_edit_preserves_credentials_and_does_not_log_false_change(client, operator, business):
    url = reverse("ops_school_detail", args=[business.slug])
    response = client.post(url, edit_data(business, smtp_password="", display_name="Renamed Studio"))
    assert response.status_code == 302
    business.refresh_from_db()
    for field, value in SAVED.items():
        assert getattr(business, field) == value
    changes = AdminAuditLog.objects.get(extra__name="edit_school").extra["changes"]
    assert not changes.keys() & SAVED.keys()


def test_ops_render_and_failed_validation_never_echo_credentials(client, operator, business):
    url = reverse("ops_school_detail", args=[business.slug])
    assert_private(client.get(url).content.decode())
    response = client.post(url, edit_data(business, plan="invalid", **REPLACEMENTS))
    assert response.status_code == 200
    assert response.context["form"].errors["plan"]
    assert_private(str(SafeExceptionReporterFilter().get_post_parameters(response.wsgi_request)))
    assert_private(response.content.decode())
    business.refresh_from_db()
    assert business.smtp_password == SAVED["smtp_password"]
    assert not AdminAuditLog.objects.filter(extra__name="edit_school").exists()


def test_creation_ignores_injected_credentials(client, operator):
    response = client.post(reverse("ops_school_create"), edit_data(slug="new-studio", **SAVED))
    assert response.status_code == 302
    school = School.objects.get(slug="new-studio")
    assert not any(getattr(school, field) for field in SAVED)
    assert_private(json.dumps(AdminAuditLog.objects.get(extra__name="create_school").extra))


def test_historical_school_changes_are_safe_to_read_without_rewriting(client, operator, business, settings):
    original = {"name": "edit_school", "changes": {
        name: {"old": SAVED[name], "new": value} for name, value in REPLACEMENTS.items()}}
    original["changes"]["feature_flags"] = {"old": "{}", "new": SAVED["lead_webhook_token"]}
    entry = AdminAuditLog.objects.create(actor=operator, model_label="core.school",
        object_id=str(business.pk), action="change", extra=original)
    for route, args in (("ops_school_detail", [business.slug]), ("ops_audit_log", []),
                        ("admin:core_adminauditlog_change", [entry.pk])):
        response = client.get(reverse(route, args=args))
        assert response.status_code == 200
        assert_private(response.content.decode())
    search = client.get(reverse("ops_audit_log"), {"q": SAVED["smtp_password"]})
    assert search.context["total_count"] == 0
    settings.ANTHROPIC_API_KEY = "synthetic"
    with patch("anthropic.Anthropic") as fake:
        create = fake.return_value.messages.create
        create.return_value.content = []
        client.post(reverse("ops_diagnostics"), {"affected_school": business.pk, "input_text": "Example"})
        create.assert_called_once()
        prompt = create.call_args.kwargs["messages"][0]["content"]
        assert "Edit School" in prompt
        assert_private(prompt)
    entry.refresh_from_db()
    assert entry.extra == original


def test_staff_cannot_access_ops_or_read_credentials_via_admin(client, business):
    staff = User.objects.create_user("read-only", is_staff=True)
    SchoolAdminMembership.objects.create(school=business, user=staff, role="viewer")
    client.force_login(staff)
    assert client.get(reverse("ops_school_detail", args=[business.slug])).status_code == 302
    assert client.post(reverse("ops_school_detail", args=[business.slug]), edit_data(business, **REPLACEMENTS)).status_code == 302
    response = client.get(reverse("admin:core_school_change", args=[business.pk]))
    assert response.status_code == 200
    assert_private(response.content.decode())
    assert client.post(response.wsgi_request.path, REPLACEMENTS).status_code == 403
    business.refresh_from_db()
    assert business.smtp_password == SAVED["smtp_password"]
    other = School.objects.create(slug="other-studio", display_name="Other Studio")
    assert client.get(reverse("admin:core_school_change", args=[other.pk])).status_code == 302


def test_legacy_school_editor_never_echoes_credentials(client, operator, business):
    response = client.get(reverse("admin:core_school_change", args=[business.pk]))
    assert response.status_code == 200
    assert_private(response.content.decode())
    url = response.wsgi_request.path
    data = edit_data(slug=business.slug, default_follow_up_days=2)
    invalid = client.post(url, {**data, **REPLACEMENTS, "plan": "invalid"})
    assert invalid.status_code == 200
    assert_private(invalid.content.decode())
    assert client.post(url, {**data, **REPLACEMENTS}).status_code == 302
    assert client.post(url, {**data, "smtp_password": ""}).status_code == 302
    business.refresh_from_db()
    for name, value in {**SAVED, **REPLACEMENTS}.items():
        assert getattr(business, name) == value
    assert_private(str(list(AdminAuditLog.objects.values())))
    assert_private(str(list(LogEntry.objects.values())))
    assert AdminAuditLog.objects.filter(actor=operator, changes__smtp_password="Changed").count() == 1


def test_legacy_blank_edit_preserves_intervening_replacement(client, operator, business, monkeypatch):
    save = SchoolAdmin.save_model

    def replace_before_save(admin, request, obj, form, change):
        School.objects.filter(pk=obj.pk).update(**REPLACEMENTS, feature_flags={"email_notifications_enabled": False})
        save(admin, request, obj, form, change)

    monkeypatch.setattr(SchoolAdmin, "save_model", replace_before_save)
    data = edit_data(slug=business.slug, default_follow_up_days=2, display_name="Updated")
    assert client.post(reverse("admin:core_school_change", args=[business.pk]), data).status_code == 302
    business.refresh_from_db()
    assert business.display_name == "Updated"
    assert not business.allows_email()
    for name, value in REPLACEMENTS.items():
        assert getattr(business, name) == value


def test_ops_edit_preserves_latest_secret_before_validation(client, operator, business):
    def replace_during_context(*args):
        School.objects.filter(pk=business.pk).update(**REPLACEMENTS)

    with patch("core.views_school_pricing.school_pricing_context", replace_during_context):
        url = reverse("ops_school_detail", args=[business.slug])
        assert client.post(url, edit_data(business, display_name="Updated")).status_code == 302
    business.refresh_from_db()
    assert business.display_name == "Updated"
    for name, value in REPLACEMENTS.items():
        assert getattr(business, name) == value


@contextmanager
def _capture_events(*integrations):
    import sentry_sdk
    from sentry_sdk.transport import Transport

    from core.services.ops_errors import school_event_scrubber, tag_sentry_event

    events = []
    envelopes = []

    class MemoryTransport(Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope.serialize())
            # The WSGI integration may also emit session health without an error event.
            if (event := envelope.get_event()) is not None:
                events.append(event)

    with sentry_sdk.isolation_scope() as scope:
        transport = sentry_sdk.Client(
            dsn="https://public@example.invalid/1", transport=MemoryTransport(), environment="test",
            before_send=tag_sentry_event, event_scrubber=school_event_scrubber(),
            integrations=list(integrations), default_integrations=False, send_default_pii=False)
        scope.set_client(transport)
        try:
            yield events
        finally:
            transport.close()
        for payload in envelopes:
            assert_private(payload.decode("utf-8", errors="replace"))


@pytest.fixture
def captured_events():
    with _capture_events() as events:
        yield events


@pytest.mark.django_db(transaction=True)
def test_django_collects_sanitized_school_save_failure(client, rf, settings, business):
    """Exercise WSGI and Django's exception signal without manually capturing or editing an event."""
    from django.core.handlers.wsgi import WSGIHandler
    from sentry_sdk.integrations.django import DjangoIntegration

    owner = User.objects.create_user("wsgi-owner", is_staff=True)
    SchoolAdminMembership.objects.create(user=owner, school=business, role="owner")
    client.force_login(owner)
    rf.cookies.update(client.cookies)
    rf.cookies[settings.CSRF_COOKIE_NAME] = "z" * 32
    request = rf.post(reverse("school_settings", args=[business.slug]), {
        "csrfmiddlewaretoken": "z" * 32,
        "action": "update_stripe", "app_fee_stripe_public_key": "pk_test_example",
        "app_fee_stripe_secret_key": REPLACEMENTS["app_fee_stripe_secret_key"],
    })

    def fail_at_write(school, **kwargs):
        candidate = school.app_fee_stripe_secret_key
        assert candidate == REPLACEMENTS["app_fee_stripe_secret_key"]
        raise RuntimeError("Synthetic Django integration failure")

    statuses = []
    with _capture_events(DjangoIntegration()) as events, patch.object(School, "save", fail_at_write):
        response = WSGIHandler()(request.environ, lambda status, headers: statuses.append(status))
        try:
            assert_private(b"".join(response).decode())
        finally:
            response.close()

    assert statuses == ["500 Internal Server Error"]
    error = OpsError.objects.get(screen="school_settings", exception_type="RuntimeError")
    assert len(events) == 1
    event = events[0]
    assert event["tags"]["pontora_reference"] == error.reference.hex
    assert event["transaction"] == "school_settings"
    assert "fail_at_write" in str(event["exception"])
    assert "request" not in event
    assert "Synthetic Django integration failure" not in str(event)
    assert_private(str(event))
    business.refresh_from_db()
    assert business.app_fee_stripe_secret_key == SAVED["app_fee_stripe_secret_key"]


def test_school_stripe_save_failure_excludes_body_locals_and_message(client, business, captured_events):
    import sentry_sdk

    owner = User.objects.create_user("synthetic-owner", is_staff=True)
    SchoolAdminMembership.objects.create(user=owner, school=business, role="owner")
    client.force_login(owner)
    data = {"action": "update_stripe", "app_fee_stripe_public_key": "pk_test_example",
            "app_fee_stripe_secret_key": REPLACEMENTS["app_fee_stripe_secret_key"]}

    def fail_save(school, **kwargs):
        candidate = school.app_fee_stripe_secret_key
        assert candidate == data["app_fee_stripe_secret_key"]
        try:
            raise RuntimeError("Synthetic save failure")
        except RuntimeError:
            def add_context(event, hint):
                event["request"] = {"data": data}
                event["message"] = candidate
                return event

            with sentry_sdk.new_scope() as scope:
                scope.add_event_processor(add_context)
                sentry_sdk.capture_exception()
            raise

    client.raise_request_exception = False
    with patch.object(School, "save", fail_save):
        response = client.post(reverse("school_settings", args=[business.slug]), data)
    assert response.status_code == 500
    business.refresh_from_db()
    assert business.app_fee_stripe_secret_key == SAVED["app_fee_stripe_secret_key"]
    event = captured_events[0]
    assert_private(str(event))
    assert "request" not in event
    assert "fail_save" in str(event["exception"])
    assert event["transaction"] == "school_settings"


def test_sentry_scrubs_nested_school_credentials_outside_protected_routes(captured_events):
    import sentry_sdk

    sentry_sdk.capture_event({
        "message": "Unrelated route",
        "request": {"data": {"nested": [{**SAVED, "password": "synthetic-default"}]}},
        "extra": {"nested": [dict(REPLACEMENTS)], "safe": "preserved"},
    })
    event = captured_events[0]
    assert event["extra"]["safe"] == "preserved"
    assert_private(str(event))
    assert "synthetic-default" not in str(event)


@pytest.mark.parametrize("route,params", [
    ("school_smtp_test", []), ("school_email_template_create", []),
    ("school_email_template_edit", [1]), ("scheduling:email_settings", []),
])
def test_delivery_routes_strip_unstructured_diagnostics(rf, route, params):
    from core.services.ops_errors import current_request, tag_sentry_event

    request = rf.post(reverse(route, args=["studio", *params]))
    request.resolver_match = resolve(request.path)
    token = current_request.set(request)
    try:
        event = tag_sentry_event({"message": SAVED["smtp_password"], "extra": SAVED}, {})
    finally:
        current_request.reset(token)
    assert_private(str(event))
    assert event["transaction"] == route


def test_failed_audit_rolls_back_edit_and_keeps_diagnostics_safe(client, operator, business, captured_events):
    import sentry_sdk

    def fail_audit(*args, **kwargs):
        candidate = args[0].POST["smtp_password"]
        assert candidate == REPLACEMENTS["smtp_password"]
        try:
            raise RuntimeError("Synthetic audit failure")
        except RuntimeError:
            sentry_sdk.capture_exception()
            raise

    client.raise_request_exception = False
    with patch("core.views_ops._log", fail_audit):
        response = client.post(reverse("ops_school_detail", args=[business.slug]), edit_data(business, **REPLACEMENTS))
    assert response.status_code == 500
    assert_private(response.content.decode())
    business.refresh_from_db()
    assert business.smtp_password == SAVED["smtp_password"]
    error = OpsError.objects.get(screen="ops_school_detail")
    assert_private(str(list(OpsError.objects.values())))
    assert captured_events[0]["tags"]["pontora_reference"] == error.reference.hex
    assert captured_events[0]["exception"]["values"][0]["type"] == "RuntimeError"
    assert "fail_audit" in str(captured_events[0])
    assert_private(str(captured_events))


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")
@pytest.mark.parametrize("width,height,browser_page", [(1440, 900, False), (390, 844, True)],
                         indirect=["browser_page"])
def test_replacement_controls_in_browser(live_server, browser_page, width, height):
    from testing.browser import assert_fits, db_call, sign_in

    user = db_call(lambda: User.objects.create_superuser("browser-ops"))
    school = db_call(lambda: School.objects.create(slug="browser", display_name="Browser", plan="custom", **SAVED))
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse("ops_school_detail", args=[school.slug]))
    editor = page.locator('section[aria-labelledby="edit-title"]')
    submit = editor.get_by_role("button", name="Save changes")
    assert_private(page.content())
    for name, replacement in REPLACEMENTS.items():
        field = editor.locator(f'[name="{name}"]')
        assert field.get_attribute("type") == "password"
        assert field.get_attribute("autocomplete") == "new-password"
        assert field.input_value() == ""
        field.fill(replacement)
    with page.expect_navigation():
        if width == 390:
            submit.tap()
        else:
            submit.press("Enter")
    assert_fits(page)
    assert_private(page.content())
    recent = page.locator('section[aria-labelledby="changes-title"]').inner_text()
    for name, replacement in REPLACEMENTS.items():
        assert name in recent
        assert editor.locator(f'[name="{name}"]').input_value() == ""
        assert db_call(lambda: getattr(School.objects.get(pk=school.pk), name)) == replacement
