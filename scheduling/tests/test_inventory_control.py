"""Stock policy transitions must not invent quantities or lose committed demand."""
from copy import deepcopy
import time
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError

from scheduling import inventory
from scheduling.editing import EDIT_SALT, protect_edit
from scheduling.inventory_control import StockControlBlocked, set_enforcement
from scheduling.inventory_forms import InventoryControlForm
from scheduling.models import Location, MaterialRequirement, StockAdjustment, StockAllocation
from .test_inventory import stock, reserve, confirm, url, selections

pytestmark = pytest.mark.django_db


def token(s):
    s.location.refresh_from_db()
    return protect_edit(InventoryControlForm(instance=s.location), s.profile)["edit_revision"].value()


def switch(s, enabled, *, counted=True):
    result = set_enforcement(s.user, s.school.slug, s.location.pk, enabled=enabled,
        revision=token(s), counted=counted)
    s.location.refresh_from_db()
    return result


def test_repeated_switch_preserves_frozen_recipes_and_counts(stock):
    s = stock
    item = reserve(s, 2)
    original = deepcopy(item.snapshot["materials"])
    for _ in range(3):
        switch(s, False)
        item.refresh_from_db()
        assert item.snapshot["manual_inventory"] and not item.stock_allocations.exists()
        switch(s, True)
        item.refresh_from_db()
        assert not item.snapshot.get("manual_inventory")
        assert item.snapshot["materials"] == original
        assert item.stock_allocations.get().quantity == 2
    s.level.refresh_from_db()
    assert s.level.on_hand == 5 and not StockAdjustment.objects.exists()


def test_manual_booking_without_stock_or_recipe_and_failed_enable_is_atomic(stock):
    s = stock
    switch(s, False)
    MaterialRequirement.objects.all().delete()
    s.level.on_hand = 0; s.level.save()
    item = reserve(s, 2)
    item.refresh_from_db()
    assert item.snapshot["manual_inventory"] and not item.stock_allocations.exists()
    assert inventory.availability_payload(s.offering)["variants"][0]["manual"]
    with pytest.raises(ValidationError, match="no material recipe"):
        switch(s, True)
    s.location.refresh_from_db(); item.refresh_from_db()
    assert not s.location.enforce_inventory and item.snapshot["manual_inventory"]
    MaterialRequirement.objects.create(variant=s.item, material=s.material, quantity=1)
    with pytest.raises(ValidationError, match="only 0"):
        switch(s, True)
    s.level.on_hand = 5; s.level.save()
    switch(s, True)
    assert StockAllocation.objects.get(reservation=item).quantity == 2


def test_failed_transition_rolls_back_every_booking(stock):
    s = stock
    switch(s, False)
    first, second = reserve(s, 3), reserve(s, 3)
    with pytest.raises(ValidationError, match="only 2"):
        switch(s, True)
    assert not StockAllocation.objects.exists()
    for item in (first, second):
        item.refresh_from_db()
        assert item.snapshot["manual_inventory"]
    s.location.refresh_from_db()
    assert not s.location.enforce_inventory


@pytest.mark.parametrize("token_age", [0, 60])
def test_blocked_enable_lists_all_bookings_and_retry_is_atomic(stock, token_age):
    from django.core import signing
    from core.models import AdminAuditLog
    from core.payments.models import PaymentAttempt
    s = stock
    switch(s, False)
    first, second, third = reserve(s, 3), reserve(s, 3), reserve(s, 3)
    audits = AdminAuditLog.objects.count()
    with patch.object(signing.TimestampSigner, "timestamp",
            return_value=signing.b62_encode(int(time.time()) - token_age)):
        revision = token(s)
    with pytest.raises(StockControlBlocked) as blocked:
        switch(s, True)
    assert [issue["booking"].pk for issue in blocked.value.issues] == [second.pk, third.pk]
    assert not StockAllocation.objects.exists()
    # Signing timestamps can change without changing the protected database state.
    original_state = signing.loads(revision, salt=EDIT_SALT)
    assert signing.loads(token(s), salt=EDIT_SALT) == original_state
    path = url(s, "settings") + f"?location={s.location.pk}"
    data = {"action": "stock_control", "enforce_inventory": "on",
        "counts_confirmed": "on", "edit_revision": revision}
    response = s.client.post(path, data)
    assert response.status_code == 400
    assert b"2 bookings need attention first" in response.content
    assert b"data-stock-control-errors" in response.content
    assert b"Try again" in response.content
    for item in (second, third):
        assert str(item.public_id).encode() in response.content
    for item in (first, second, third):
        item.refresh_from_db()
        assert item.snapshot["manual_inventory"]
    assert not StockAllocation.objects.exists()
    assert AdminAuditLog.objects.count() == audits
    assert not PaymentAttempt.objects.exists()
    s.level.on_hand = 9
    s.level.save()
    assert s.client.post(path, data).status_code == 302
    assert StockAllocation.objects.count() == 3
    assert signing.loads(token(s), salt=EDIT_SALT) != original_state
    assert s.client.post(path, data).status_code == 400
    assert StockAllocation.objects.count() == 3


def test_manual_still_rejects_inactive_variants_and_bad_choices(stock):
    s = stock
    switch(s, False)
    s.item.is_active = False; s.item.save()
    with pytest.raises(ValidationError, match="unavailable"):
        reserve(s)
    assert inventory.availability_payload(s.offering)["variants"] == []
    with pytest.raises(ValidationError):
        inventory.check_selections(s.offering, [{"selections": []}])


def test_switch_preserves_consumption_and_payment_history(stock):
    from scheduling import completion
    item = reserve(stock, 2)
    confirm(stock, item)
    completion.complete(stock.user, stock.school.slug, item.public_id)
    item.refresh_from_db()
    used = item.stock_allocations.get()
    assert used.consumed_at and used.quantity == 2
    adjustment = StockAdjustment.objects.get()
    assert adjustment.delta == -2
    snapshot = item.snapshot
    entries = list(item.order.entries.values())
    assert entries
    for enabled in (False, True):
        switch(stock, enabled)
        item.refresh_from_db()
        stock.level.refresh_from_db()
        assert item.snapshot == snapshot and item.state == "completed"
        assert stock.level.on_hand == 3 and StockAdjustment.objects.get().pk == adjustment.pk
        assert item.stock_allocations.get(pk=used.pk).consumed_at == used.consumed_at
        assert list(item.order.entries.values()) == entries


def test_manual_completion_never_deducts_stock_and_is_not_reallocated(stock):
    from scheduling import completion
    s = stock
    switch(s, False)
    item = reserve(s)
    confirm(s, item)
    completion.complete(s.user, s.school.slug, item.public_id)
    completion.complete(s.user, s.school.slug, item.public_id)
    switch(s, True)
    item.refresh_from_db(); s.level.refresh_from_db()
    assert item.state == "completed" and s.level.on_hand == 5
    assert not StockAllocation.objects.exists() and not StockAdjustment.objects.exists()


def test_counts_acknowledgment_stale_edit_and_other_location(stock):
    s = stock
    other = Location.objects.create(profile=s.profile, name="Other")
    stale = token(s)
    switch(s, False)
    with pytest.raises(ValidationError, match="changed"):
        set_enforcement(s.user, s.school.slug, s.location.pk, enabled=True, revision=stale, counted=True)
    with pytest.raises(ValidationError, match="physical stock"):
        switch(s, True, counted=False)
    other.refresh_from_db()
    assert other.enforce_inventory


def test_settings_post_repeat_and_failed_enable_displays_error(stock):
    s = stock
    path = url(s, "settings") + f"?location={s.location.pk}"
    for _ in range(3):
        for enabled in (False, True):
            response = s.client.get(path)
            revision = response.context["control_form"]["edit_revision"].value()
            data = {"action": "stock_control", "edit_revision": revision, "counts_confirmed": "on"}
            if enabled:
                data["enforce_inventory"] = "on"
            response = s.client.post(path, data)
            assert response.status_code == 302
            s.location.refresh_from_db()
            assert s.location.enforce_inventory == enabled
    switch(s, False)
    response = s.client.post(path, {"action": "stock_control", "edit_revision": token(s), "enforce_inventory": "on"})
    assert response.status_code == 400
    assert b"Confirm the physical stock" in response.content


def test_all_locations_show_scoped_status_without_bulk_switch(stock):
    s = stock
    other = Location.objects.create(profile=s.profile, name="Other studio")
    switch(s, False)
    response = s.client.get(url(s, "settings"))
    assert response.status_code == 200
    assert response.context["control_form"] is None
    assert b"Stock checks are off at" in response.content
    assert b"Not checked" in response.content
    assert f'Review {s.location.name}'.encode() in response.content
    assert b"Review Other studio" not in response.content
    assert f'?location={s.location.pk}'.encode() in response.content
    assert f'?location={other.pk}'.encode() not in response.content
    assert b'name="enforce_inventory"' not in response.content


def test_prepared_manual_booking_must_be_reopened_before_enabling(stock):
    from scheduling import participant_preparation
    s = stock
    switch(s, False)
    item = reserve(s); confirm(s, item)
    item.refresh_from_db()
    person = item.workshop_request.participants.get()
    participant_preparation.apply(item, s.user, str(person.pk), True)
    with pytest.raises(ValidationError, match="Reopen preparation"):
        switch(s, True)
    participant_preparation.apply(item, s.user, str(person.pk), False)
    switch(s, True)


def test_saved_recipe_survives_catalog_change_during_manual_mode(stock):
    s = stock
    item = reserve(s, 2)
    switch(s, False)
    MaterialRequirement.objects.update(quantity=3)
    switch(s, True)
    assert StockAllocation.objects.get(reservation=item).quantity == 2


def test_manual_choice_edit_invalidates_old_recipe_and_uses_current_recipe_on_enable(stock):
    from scheduling import workshop_selections
    from scheduling.models import ChoiceOption, CatalogVariant
    s = stock
    item = reserve(s); confirm(s, item)
    switch(s, False)
    red = ChoiceOption.objects.create(group=s.color, label="Red")
    variant = CatalogVariant(catalog=s.catalog, name="Red cat", option_ids=[s.cat.pk, red.pk])
    variant.full_clean(); variant.save()
    MaterialRequirement.objects.create(variant=variant, material=s.material, quantity=2)
    person = item.workshop_request.participants.get()
    workshop_selections.update(s.user, s.school.slug, item.public_id, person.pk, {
        f"choice_{s.design.pk}": s.cat.pk, f"choice_{s.color.pk}": red.pk,
        "selection_revision": workshop_selections.revision(person)})
    item.refresh_from_db()
    assert "enforced_material_snapshot" not in item.snapshot
    switch(s, True)
    assert StockAllocation.objects.get(reservation=item).quantity == 2


@pytest.mark.parametrize("role", ["viewer", "scheduler"])
def test_non_setup_staff_cannot_change_mode(stock, role):
    from scheduling.models import SchedulingMembership
    from django.http import Http404
    s = stock
    SchedulingMembership.objects.filter(user=s.user).update(role=role)
    with pytest.raises(Http404):
        switch(s, False)
    s.location.refresh_from_db()
    assert s.location.enforce_inventory


def test_cross_school_location_rejected(stock):
    from core.models import School
    from scheduling.models import SchedulingProfile
    from django.http import Http404
    s = stock
    other = Location.objects.create(profile=SchedulingProfile.objects.create(
        school=School.objects.create(slug="other-inventory-school")), name="Other tenant")
    with pytest.raises(Http404):
        set_enforcement(s.user, s.school.slug, other.pk, enabled=False, revision=token(s))


def test_manual_capacity_and_payments_still_apply(stock):
    s = stock
    switch(s, False)
    s.session.capacity = 1; s.session.save()
    item = reserve(s)
    with pytest.raises(ValidationError):
        reserve(s)
    confirm(s, item)
    item.refresh_from_db()
    assert item.state == "confirmed" and item.order.total_cents == 100


def test_previously_prepared_frozen_booking_can_toggle_without_losing_readiness(stock):
    from scheduling import participant_preparation
    s = stock
    item = reserve(s); confirm(s, item); item.refresh_from_db()
    person = item.workshop_request.participants.get()
    participant_preparation.apply(item, s.user, str(person.pk), True)
    prepared = item.prepared_at
    switch(s, False); switch(s, True)
    item.refresh_from_db()
    assert item.prepared_at == prepared and item.stock_allocations.get().quantity == 1


def test_partial_party_demand_reconciles_without_requiring_all_guest_choices(stock):
    import uuid
    from datetime import timedelta
    from scheduling import reservations
    from scheduling.models import PartyRequest
    s = stock
    switch(s, False)
    party = PartyRequest.objects.create(offering=s.offering, organizer_name="Party", organizer_email="p@example.invalid",
        starts_at=s.session.starts_at+timedelta(days=3), ends_at=s.session.ends_at+timedelta(days=3), room=s.room,
        group_size=3, space="shared", status="reviewed", proposed_total=100, proposed_deposit=0,
        materials=[], offering_snapshot={"workshop": "Party", "timezone": "UTC"},
        submission_key=uuid.uuid4(), submission_digest="d", browser_digest="b")
    item = reservations.create_reservation(s.user, s.school.slug, "party", party.public_id)
    rows = [{"item_id": s.item.pk, "name": s.item.name, "quantity": 1}]
    inventory.allocate_party_selections(item, rows)
    party.materials = rows; party.save()
    item.save(update_fields=["snapshot"])
    switch(s, True)
    item.refresh_from_db()
    assert item.snapshot["guest_selections_pending"]
    assert item.stock_allocations.get().quantity == 1
    switch(s, False)
    item.refresh_from_db()
    frozen = deepcopy(item.snapshot["enforced_material_snapshot"])
    inventory.allocate_party_selections(item, [{**rows[0], "guest_name": "Updated name"}])
    assert item.snapshot["enforced_material_snapshot"] == frozen
    inventory.allocate_party_selections(item, [])
    assert "enforced_material_snapshot" not in item.snapshot


def test_fulfilled_manual_booking_cannot_be_edited(stock):
    from scheduling import booking_edits
    s = stock
    switch(s, False)
    item = reserve(s); confirm(s, item); item.refresh_from_db()
    inventory.consume(s.user, s.school.slug, item.public_id)
    with pytest.raises(ValidationError, match="unused materials"):
        booking_edits.save(s.user, s.school.slug, item.public_id, {})


@pytest.mark.django_db(transaction=True)
def test_booking_racing_enforcement_cannot_leave_untracked_demand(stock):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections
    from scheduling.models import Reservation
    s = stock
    switch(s, False)
    s.level.on_hand = 1; s.level.save()
    revision = token(s)
    barrier = Barrier(2)

    def run(action):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            if action == "enable":
                set_enforcement(s.user, s.school.slug, s.location.pk, enabled=True,
                    revision=revision, counted=True)
            else:
                reserve(s, 2)
            return True
        except ValidationError:
            return False
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(run, ["enable", "reserve"]))
    assert sum(results) == 1
    s.location.refresh_from_db()
    items = Reservation.objects.filter(profile=s.profile)
    if s.location.enforce_inventory:
        assert not items.exists()
    else:
        assert items.get().snapshot["manual_inventory"]
        assert not StockAllocation.objects.exists()


def test_canceled_manual_booking_is_not_reallocated(stock):
    from scheduling import reservations
    s = stock
    switch(s, False)
    item = reserve(s, 8)
    reservations.cancel_reservation(s.user, s.school.slug, item.public_id)
    switch(s, True)
    assert not StockAllocation.objects.exists()


def test_mode_change_is_audited_without_messages_or_money(stock):
    from core.models import AdminAuditLog
    from core.payments.models import PaymentAttempt, LedgerEntry
    from scheduling.message_models import BookingMessage
    s = stock
    reserve(s)
    messages_before = BookingMessage.objects.count()
    switch(s, False); switch(s, True)
    changes = list(AdminAuditLog.objects.filter(model_label="scheduling.location", object_id=str(s.location.pk))
        .order_by("pk").values_list("changes", flat=True))
    assert changes[-2]["enforce_inventory"] == {"from": True, "to": False}
    assert changes[-1]["enforce_inventory"] == {"from": False, "to": True}
    assert BookingMessage.objects.count() == messages_before
    assert not PaymentAttempt.objects.exists() and not LedgerEntry.objects.exists()
