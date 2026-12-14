"""Location stock policy transitions use the same lock as reservation writers."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.forms.models import model_to_dict

from .access import require_location_access, staff_locations
from .models import Location, Reservation, SchedulingProfile, StockAllocation
from .reservation_queries import reservation_location


MATERIAL_FIELDS = ("materials", "workshop_participant_materials", "party_material_recipes")


class StockControlBlocked(ValidationError):
    def __init__(self, issues):
        self.issues = issues
        super().__init__([f"Booking {row['booking'].public_id}: {message}"
            for row in issues for message in row["messages"]])


def restore_allocations(item, offering):
    from . import inventory
    saved = item.snapshot.get("enforced_material_snapshot")
    if (item.prepared_at or item.snapshot.get("participant_preparation")) and not (saved and saved.get("materials")):
        raise ValidationError("Already prepared. Reopen preparation or complete it before enabling stock checks.")
    if item.snapshot.get("manual_materials_used"):
        raise ValidationError("Materials were handed out manually. Complete this manually fulfilled booking first.")
    saved = item.snapshot.pop("enforced_material_snapshot", None)
    item.snapshot.pop("manual_inventory", None)
    if saved and saved.get("materials"):
        item.snapshot.update(saved)
        quantities = {row["material_id"]: Decimal(row["quantity"]) for row in saved["materials"]}
        for level, quantity in inventory.check_materials(offering, quantities, item.pk, starts_at=item.starts_at):
            StockAllocation.objects.create(reservation=item, level=level, quantity=quantity)
    else:
        inventory.allocate(item, allow_partial=True)


def offering_for(item):
    if item.workshop_request_id:
        return item.workshop_request.session.offering
    if item.party_request_id:
        return item.party_request.offering
    if item.camp_registration_id:
        return item.camp_registration.camp.offering
    return None


def mark_manual(item, *, preserve=False):
    if item.stock_allocations.filter(consumed_at__isnull=False).exists():
        raise ValidationError("Materials already used cannot be changed to manual stock control.")
    if preserve and not item.snapshot.get("manual_inventory"):
        item.snapshot["enforced_material_snapshot"] = {
            key: item.snapshot[key] for key in MATERIAL_FIELDS if key in item.snapshot}
    elif not preserve:
        item.snapshot.pop("enforced_material_snapshot", None)
    item.stock_allocations.all().delete()
    item.snapshot.update(manual_inventory=True, materials=[],
        workshop_participant_materials={}, party_material_recipes={})


@transaction.atomic
def set_enforcement(user, slug, location_id, *, enabled, revision, counted=False):
    from .editing import protect_edit
    from .inventory_forms import InventoryControlForm
    from .setup import _audit
    profile, _ = require_location_access(user, slug, "setup.edit")
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    profile, _ = require_location_access(user, slug, "setup.edit")
    from django.shortcuts import get_object_or_404
    location = get_object_or_404(staff_locations(profile), pk=location_id)
    form = protect_edit(InventoryControlForm({"enforce_inventory": enabled,
        "counts_confirmed": counted, "edit_revision": revision}, instance=location), profile)
    if not form.is_valid():
        raise ValidationError([message for errors in form.errors.values() for message in errors])
    enabled = form.cleaned_data["enforce_inventory"]
    previous = Location.objects.get(pk=location.pk)
    if previous.enforce_inventory == enabled:
        return previous
    before = model_to_dict(previous)
    location.save(update_fields=["enforce_inventory"])
    items = Reservation.objects.filter(profile=profile).filter(reservation_location(location)).exclude(
        state__in=["canceled", "completed"]).exclude(stock_allocations__consumed_at__isnull=False).select_related(
        "workshop_request__session__offering__location", "party_request__offering__location",
        "camp_registration__camp__offering__location").prefetch_related("workshop_request__participants").order_by("starts_at", "pk")
    issues = []
    for item in items:
        offering = offering_for(item)
        if not offering or not offering.inventory_catalog_id:
            continue
        if not enabled:
            mark_manual(item, preserve=True)
        elif item.snapshot.get("manual_inventory"):
            try:
                # Isolate each failed reconciliation so staff can review all blockers.
                # Any blocker still rolls back the entire outer transition.
                with transaction.atomic():
                    restore_allocations(item, offering)
                    item.save(update_fields=["snapshot"])
            except ValidationError as exc:
                issues.append({"booking": item, "offering": offering, "messages": exc.messages})
            continue
        item.save(update_fields=["snapshot"])
    if issues:
        raise StockControlBlocked(issues)
    _audit(user, profile, location, before, "change")
    return location
