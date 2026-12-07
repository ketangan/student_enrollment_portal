"""Booking page activity shares enrollment's opt-in audit and tenant boundaries."""
from types import SimpleNamespace

import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from core.models import AdminAuditLog
from scheduling.middleware import BookingActivityMiddleware
from scheduling.tests.test_inventory import stock, reserve

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("page", ["workspace", "reservations", "studio_preparation",
    "locations", "workshops", "access", "integrations", "guest_communication", "email_settings", "school_billing"])
@pytest.mark.parametrize("enabled", [False, True])
def test_main_pages_share_opt_in_activity_tracking(stock, page, enabled):
    stock.school.activity_tracking_enabled = enabled
    stock.school.save(update_fields=["activity_tracking_enabled"])
    path = reverse("scheduling:" + page, args=[stock.school.slug])
    response = stock.client.get(path, {"search": "private-customer@example.invalid"})
    assert response.status_code == 200
    events = AdminAuditLog.objects.filter(extra__name="page_view")
    assert events.count() == int(enabled)
    if enabled:
        event = events.get()
        assert event.actor == stock.user and event.path == path
        assert event.object_id == str(stock.school.pk)
        assert event.environment == "production"
        assert event.extra == {"name": "page_view", "page": "bookings_" + page,
                               "scheduling_profile_id": stock.profile.pk}
        assert "private-customer" not in str(event.extra) + event.path


def test_reservation_history_is_durable_with_page_tracking_off(stock):
    item = reserve(stock)
    assert AdminAuditLog.objects.filter(model_label="scheduling.reservation", object_id=str(item.pk),
        actor=stock.user, changes__action="created", extra__scheduling_profile_id=stock.profile.pk).exists()
    stock.school.activity_tracking_enabled = True
    stock.school.is_demo = True
    stock.school.save(update_fields=["activity_tracking_enabled", "is_demo"])
    path = reverse("scheduling:reservation_detail", args=[stock.school.slug, item.public_id])
    assert stock.client.get(path).status_code == 200
    event = AdminAuditLog.objects.get(extra__name="page_view")
    assert event.environment == "demo" and event.path == path


def test_other_school_and_anonymous_access_do_not_log_views(stock, client):
    stock.school.activity_tracking_enabled = True
    stock.school.save(update_fields=["activity_tracking_enabled"])
    path = reverse("scheduling:workspace", args=[stock.school.slug])
    assert client.get(path).status_code == 302
    from django.contrib.auth import get_user_model
    other = get_user_model().objects.create_user("unrelated-user")
    client.force_login(other)
    assert client.get(path).status_code == 404
    assert not AdminAuditLog.objects.filter(extra__name="page_view").exists()


@pytest.mark.parametrize("method,status,content_type,namespace", [
    ("POST", 200, "text/html", "scheduling"), ("GET", 400, "text/html", "scheduling"),
    ("GET", 404, "text/html", "scheduling"), ("GET", 302, "text/html", "scheduling"),
    ("GET", 200, "application/json", "scheduling"), ("GET", 200, "text/html", "")])
def test_no_duplicate_post_polling_error_or_enrollment_views(stock, method, status, content_type, namespace):
    stock.school.activity_tracking_enabled = True
    request = RequestFactory().generic(method, "/bookings/test/")
    request.user = stock.user
    request._booking_activity_profile = stock.profile
    request.resolver_match = SimpleNamespace(namespace=namespace, url_name="workspace")
    response = HttpResponse(status=status, content_type=content_type)
    assert BookingActivityMiddleware(lambda request: response)(request) is response
    assert not AdminAuditLog.objects.exists()
