import logging
import sys
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.db import DatabaseError
from django.http import HttpResponse
from django.urls import path, reverse

from core.models import AdminAuditLog, OpsError, School
from core.services.ops_errors import current_request, tag_sentry_event

pytestmark = pytest.mark.django_db
logger = logging.getLogger("core.ops_test")


def failing_view(request, school_slug):
    raise ValueError("not-for-ops@example.test")


def handled_view(request, school_slug):
    logger.error("Private input %s", request.GET["secret"])
    return HttpResponse("ok")


urlpatterns = [
    path("schools/<slug:school_slug>/crash/", failing_view, name="crash"),
    path("schools/<slug:school_slug>/handled/", handled_view, name="handled"),
]


@pytest.fixture
def operator(client):
    user = User.objects.create_superuser("operator", "", "not-a-real-password")
    client.force_login(user)
    return user


def test_real_request_redacts_context_and_clears_it(client, operator, settings):
    settings.ROOT_URLCONF = __name__
    school = School.objects.create(slug="school", audit_routine_checks=False)
    client.raise_request_exception = False
    assert client.get("/schools/school/crash/?secret=hidden").status_code == 500
    assert client.get("/schools/school/handled/?secret=hidden").status_code == 200
    assert client.get("/not-found/").status_code == 404
    assert current_request.get() is None
    assert OpsError.objects.count() == 2
    error = OpsError.objects.get(screen="crash")
    assert error.exception_type == "ValueError" and error.summary == "Request failed"
    assert error.actor_username == operator.username and error.school == school
    assert OpsError.objects.get(screen="handled").school == school
    assert "hidden" not in str(list(OpsError.objects.values()))
    assert "not-for-ops" not in str(list(OpsError.objects.values()))


def test_local_sentry_transport_matches_ops_reference():
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    events = []
    with sentry_sdk.isolation_scope():
        client = sentry_sdk.Client(
            dsn="https://public@example.invalid/1", transport=events.append, before_send=tag_sentry_event,
            default_integrations=False, integrations=[LoggingIntegration()], send_default_pii=False)
        sentry_sdk.get_isolation_scope().set_client(client)
        try:
            raise ValueError("synthetic")
        except ValueError:
            logger.exception("Synthetic failure")
        client.close()
    assert len(events) == 1
    assert events[0]["tags"]["pontora_reference"] == OpsError.objects.get().reference.hex


def test_event_reference_in_either_delivery_order():
    try:
        raise RuntimeError("sensitive")
    except RuntimeError:
        hint = {"exc_info": sys.exc_info()}
        tag = tag_sentry_event({}, hint)["tags"]["pontora_reference"]
        logger.exception("private")
        assert OpsError.objects.get().reference.hex == tag
    with patch("core.services.ops_errors._store") as store:
        logger.error("second")
        record = store.call_args.args[0]
        assert tag_sentry_event({}, {"log_record": record})["tags"]["pontora_reference"] == record.pontora_reference


def test_grouping_scope_resolution_and_recurrence(client, operator, settings):
    settings.PORTAL_DEPLOYMENT_ENV = "shared"
    first = School.objects.create(slug="first")
    second = School.objects.create(slug="second", is_demo=True)

    def report(school):
        logger.error("delivery error", extra={"ops_school_id": school.pk, "ops_code": "school_email_failed"})

    report(first)
    error = OpsError.objects.get()
    old = error.reference.hex
    report(first)
    report(second)
    assert OpsError.objects.count() == 2
    error.refresh_from_db()
    assert error.occurrences == 2 and error.reference.hex != old
    url = reverse("ops_errors")
    resolve = reverse("ops_error_resolve", args=[error.pk])
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    assert client.post(resolve, {"reference": old}).status_code == 404
    assert [row.school for row in client.get(url).context["page_obj"]] == [second]
    report(first)
    settings.PORTAL_DEPLOYMENT_ENV = "production"
    assert client.get(resolve).status_code == 405
    assert client.post(resolve, {"reference": old}).status_code == 302
    for query in [error.reference.hex, str(error.reference), "School email"]:
        assert client.get(url, {"school": first.slug, "q": query}).context["page_obj"].paginator.count == 1
    for _ in range(2):
        assert client.post(resolve, {"reference": error.reference.hex}).status_code == 302
    assert AdminAuditLog.objects.filter(extra__name="error_resolved", actor=operator).count() == 1
    assert client.get(url).context["page_obj"].paginator.count == 0
    assert [row.resolved_by for row in client.get(url, {"state": "resolved"}).context["page_obj"]] == [operator.username]
    report(first)
    error.refresh_from_db()
    assert error.occurrences == 3 and error.resolved_at is None and not error.resolved_by
    assert client.get(url, {"state": "all"}).context["page_obj"].paginator.count == 1
    client.force_login(User.objects.create_user("ordinary"))
    assert client.get(url).status_code == 302
    assert client.post(resolve, {"reference": error.reference.hex}).status_code == 302
    error.refresh_from_db()
    assert error.resolved_at is None


def test_index_failure_cannot_abort_business_write(capsys):
    with patch.object(OpsError.objects, "select_for_update", side_effect=DatabaseError("secret")):
        logger.error("test")
    assert "Ops error index unavailable" in capsys.readouterr().err
    assert School.objects.create(slug="still-working").pk
