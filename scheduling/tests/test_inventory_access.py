"""Inventory access is not a location stock-check preference."""
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.http import Http404
from django.utils import timezone

from core.models import AdminAuditLog
from core.tests.test_ops_access import access_url, proposal, reviewed
from scheduling import completion, inventory
from scheduling.forms import OfferingForm
from scheduling.models import IncomingDelivery, SchedulingMembership, StockAdjustment
from scheduling.tests.test_inventory import confirm, stock, reserve, url
from scheduling.tests.test_inventory_control import switch
from scheduling.tests.test_school_workflow_policy import configure

pytestmark = pytest.mark.django_db


@pytest.fixture
def detached(stock):
    # No live offer depends on this catalog. Retain actual materials, recipes and stock.
    stock.offering.inventory_catalog = None
    stock.offering.save(update_fields=["inventory_catalog"])
    return stock


@pytest.mark.parametrize("workflow, expected", [
    pytest.param({"optional_features": ["inventory"]}, 200, id="included"),
    pytest.param({"optional_features": []}, 404, id="omitted"),
    pytest.param(None, 200, id="no-workflow-section"),
])
def test_keep_inventory_preserves_workflow_on_unrelated_ops_save(
        detached, configure, admin_client, admin_user, workflow, expected):
    s = detached
    configure(workflows=workflow, legacy=workflow is None)
    assert "inventory_enabled" not in s.school.feature_flags
    assert s.client.get(url(s, "settings")).status_code == expected

    data = proposal(admin_client, s.school, plan="growth", reports_enabled="off")
    assert data["inventory_enabled"] == "keep"
    preview = admin_client.post(access_url(s.school), data)
    assert preview.context["preview"]
    assert not getattr(preview.context["form"], "inventory_change", None)
    assert b"<dt>Inventory</dt>" not in preview.content
    data.update(action="confirm", approval=preview.context["form"].approval)
    assert admin_client.post(access_url(s.school), data).status_code == 302

    s.school.refresh_from_db()
    assert s.school.plan == "growth"
    assert s.school.feature_flags["reports_enabled"] is False
    assert "inventory_enabled" not in s.school.feature_flags
    assert s.client.get(url(s, "settings")).status_code == expected
    audit = AdminAuditLog.objects.get(
        actor=admin_user, object_id=str(s.school.pk), model_label="core.school", action="change")
    assert "inventory_enabled" not in audit.extra["changes"]["feature_flags"]


def test_workflow_fallback_and_explicit_access(detached, configure, admin_client):
    s = detached
    configure(workflows={"optional_features": []})

    def check(enabled):
        response = s.client.get(url(s, "workshops"))
        assert response.status_code == 200
        assert (b"Materials Inventory" in response.content) == enabled
        assert ("inventory_catalog" in OfferingForm(profile=s.profile).fields) == enabled
        assert s.client.get(url(s, "settings")).status_code == (200 if enabled else 404)

    check(False)
    for value in ("on", "off"):
        data = reviewed(admin_client, s.school, inventory_enabled=value)
        assert admin_client.post(access_url(s.school), data).status_code == 302
        s.profile.school.refresh_from_db()
        check(value == "on")
    configure(workflows={"optional_features": ["inventory"]})
    check(False)
    form = OfferingForm({"inventory_catalog": s.catalog.pk}, profile=s.profile)
    assert "Catalog selection is unavailable. Reload the workshop." in form.non_field_errors()
    attempt = reviewed(admin_client, s.school, inventory_enabled="on")
    before = AdminAuditLog.objects.count()
    assert s.client.post(access_url(s.school), attempt).status_code == 302
    assert AdminAuditLog.objects.count() == before
    s.school.refresh_from_db()
    assert s.school.feature_flags == {"inventory_enabled": False}
    assert AdminAuditLog.objects.filter(extra__changes__feature_flags__inventory_enabled__new=False).count() == 1


def test_access_is_school_scoped(stock, booking_profile):
    s = stock
    SchedulingMembership.objects.create(profile=booking_profile, user=s.user, role="owner")
    s.school.feature_flags = {"inventory_enabled": False}
    s.school.save(update_fields=["feature_flags"])
    assert s.client.get(url(s, "settings")).status_code == 404
    assert s.client.get(url(booking_profile, "settings")).status_code == 200


def test_staff_routes_and_writers_are_closed(stock):
    s = stock
    s.school.feature_flags = {"inventory_enabled": False}
    s.school.save(update_fields=["feature_flags"])
    catalog = {"catalog_pk": s.catalog.pk}
    for route, params in [
        ("settings", {}), ("inventory_stock", {"pk": s.level.pk}),
        ("material_new", {}), ("material_edit", {"pk": s.material.pk}),
        ("catalogs", {}), ("catalog_settings", catalog),
        ("inventory_catalog", catalog), ("inventory_catalog_new", {}), ("inventory_catalog_edit", catalog),
        ("inventory_group_new", catalog), ("inventory_group_edit", dict(catalog, pk=s.design.pk)),
        ("inventory_option_new", dict(catalog, group_pk=s.design.pk)),
        ("inventory_option_edit", dict(catalog, group_pk=s.design.pk, pk=s.cat.pk)),
        ("inventory_item_new", catalog), ("inventory_item_edit", dict(catalog, pk=s.item.pk)),
        ("catalog_design_new", catalog), ("catalog_design_edit", dict(catalog, pk=s.cat.pk)),
        ("catalog_recipe", dict(catalog, pk=s.item.pk)),
    ]:
        path = url(s, route, **params)
        assert s.client.get(path).status_code == 404, route
        assert s.client.post(path).status_code in (404, 405), route
    with pytest.raises(Http404):
        switch(s, False)
    with pytest.raises(Http404):
        inventory.adjust(s.user, s.school.slug, s.level.pk, on_hand=3, previous=5, reason="Count")
    assert not StockAdjustment.objects.exists()
    page = s.client.get(url(s, "workshop_detail", pk=s.offering.pk))
    assert page.status_code == 200 and b"View catalog" not in page.content
    assert page.content.count(b"<section") == page.content.count(b"</section>")
    s.school.feature_flags = {"inventory_enabled": "false"}
    s.school.save(update_fields=["feature_flags"])
    assert s.client.get(url(s, "settings")).status_code == 404


def test_scheduling_pause_cannot_close_a_confirmed_workshop(stock, admin_client):
    s = stock
    booking = reserve(s)
    confirm(s, booking)
    data = proposal(admin_client, s.school, workspace="off")
    response = admin_client.post(access_url(s.school), data)
    assert response.context["form"].errors
    assert b"reservations and receipt links" in response.content
    assert b"payment history or balances" in response.content
    s.profile.refresh_from_db()
    booking.refresh_from_db()
    assert s.profile.enabled and booking.state == booking.State.CONFIRMED


def test_pause_preserves_bookings_and_stock(stock, admin_client, mailoutbox):
    s = stock
    path = access_url(s.school)
    data = proposal(admin_client, s.school, inventory_enabled="off")
    assert b"materials catalog" in admin_client.post(path, data).content
    s.offering.is_published = False
    s.offering.save(update_fields=["is_published"])
    assert b"even if unpublished" in admin_client.post(path, data).content
    s.offering.is_published = True
    s.offering.save(update_fields=["is_published"])
    booking = reserve(s, 2)
    assert b"outstanding stock reservations" in admin_client.post(path, data).content
    s.school.refresh_from_db()
    assert s.school.feature_flags == {} and inventory.available(s.level) == 3
    assert booking.stock_allocations.get().quantity == 2 and not mailoutbox


def test_manual_demand_without_allocations_still_blocks_pause(stock, admin_client):
    s = stock
    switch(s, False)
    item = reserve(s)
    confirm(s, item)
    assert item.snapshot["manual_inventory"] and not item.stock_allocations.exists()
    data = proposal(admin_client, s.school, inventory_enabled="off")
    assert b"unfinished bookings with materials" in admin_client.post(access_url(s.school), data).content
    s.school.refresh_from_db()
    assert "inventory_enabled" not in s.school.feature_flags
    s.school.feature_flags = {"inventory_enabled": False}
    s.school.save(update_fields=["feature_flags"])
    with pytest.raises(ValidationError, match="inventory commitment"):
        completion.complete(s.user, s.school.slug, item.public_id)
    item.refresh_from_db()
    assert item.state == "confirmed" and not item.snapshot.get("manual_materials_used")


def test_review_without_pending_attempt_protects_materials(stock, admin_client):
    s = stock
    switch(s, False)
    item = reserve(s)
    item.state = "review"
    item.save(update_fields=["state"])
    data = proposal(admin_client, s.school, inventory_enabled="off")
    assert b"unfinished bookings with materials" in admin_client.post(access_url(s.school), data).content
    item.state = "canceled"
    item.save(update_fields=["state"])
    assert b"unfinished bookings with materials" not in admin_client.post(access_url(s.school), data).content


def test_recheck_delivery_before_confirm(detached, admin_client):
    s = detached
    data = reviewed(admin_client, s.school, inventory_enabled="off")
    IncomingDelivery.objects.create(level=s.level, quantity=3, arrives_on=timezone.localdate()+timedelta(days=1))
    response = admin_client.post(access_url(s.school), data)
    assert b"outstanding deliveries" in response.content
    s.school.refresh_from_db()
    assert s.school.feature_flags == {} and not AdminAuditLog.objects.exists()
