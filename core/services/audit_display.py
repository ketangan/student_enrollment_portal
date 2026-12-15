"""Presentation shared by the Ops log and reservation history."""

LABELS = {
    "materials_recalculated": "Materials recalculated; preparation reset",
    "participant_prepared": "Participant prepared",
    "participant_prep_reopened": "Participant preparation reopened",
    "participant_name_changed": "Participant name updated",
    "terminal_payment_corrected": "Payment record corrected",
    "workshop_selections_completed": "Participant selections saved",
    "workshop_selections_changed": "Participant selections changed",
    "workshop_participant_named": "Participant name updated",
    "internal_notes_updated": "Internal notes updated",
    "internal_note_added": "Internal note added",
    "created": "Reservation created", "checkout_status": "Checkout status updated",
    "canceled": "Reservation canceled", "verified_test_payment": "Payment verified",
    "close_checkout_requested": "Checkout closure requested", "payment_review_confirmed": "Reservation confirmed after payment review",
    "terminal_payment_requested": "Terminal payment requested",
    "refund_approved": "Refund approved", "cancellation_decision": "Cancellation instructions saved",
    "refund_status": "Refund status updated",
    "completed": "Reservation completed",
    "guest_list_submitted": "Guest list submitted",
    "guest_list_draft_saved": "Guest-list progress saved",
    "imported_review": "Reservation imported for review",
    "verified_payment": "Payment verified",
    "customer_updated_unpaid_booking": "Customer updated unpaid booking",
    "terminal_payment_voided": "Terminal payment reversed",
    "terminal_payment_recorded": "Terminal payment recorded",
    "offline_settlement": "Offline payment recorded",
    "staff_booking_updated": "Staff updated booking",
    "payment_requested": "Payment requested",
}


def booking_summary(changes):
    action = changes.get("action")
    if isinstance(action, str) and action:
        return LABELS.get(action, action.replace("_", " ").capitalize())
    for key in ("schedule_action", "trial_checkout", "lesson_booking", "family_access"):
        if isinstance(changes.get(key), str):
            return f'{key.replace("_", " ").capitalize()}: {changes[key].replace("_", " ")}'
    return ""


def _display(value):
    return "(empty)" if value is None or value == "" else value


def change_rows(changes, extra):
    """Only render a diff for an actual change pair, not for standalone facts."""
    legacy = (extra or {}).get("changed") or []
    fields = {row["field"]: row for row in legacy if isinstance(row, dict) and row.get("field")}
    edits = (extra or {}).get("changes")
    if isinstance(edits, dict):
        fields.update(edits)
    fields.update(changes or {})
    # Booking edits retain full evidence (including signed links). Only show known business fields.
    before = extra.get("before") if extra else None
    if isinstance(before, dict):
        after = extra.get("after") or extra
        for key in ("start", "end", "session", "room", "quantity", "total", "deposit", "total_cents", "deposit_cents"):
            if key in before and key in after and before[key] != after[key]:
                label = key + "_cents" if key in ("total", "deposit") else key
                fields[label] = {"from": before[key], "to": after[key]}
        if isinstance(after.get("snapshot"), dict) and isinstance(before.get("snapshot"), dict):
            for key in ("name", "phone", "email", "workshop"):
                old, new = before["snapshot"].get(key), after["snapshot"].get(key)
                if old != new:
                    fields[key] = {"from": old, "to": new}
    for field, value in fields.items():
        if any(key in field.lower() for key in ("password", "token", "secret", "credential")):
            yield {"field": field, "value": "Redacted"}
            continue
        if isinstance(value, dict) and "old" in value and "new" in value:
            value = {"from": value["old"], "to": value["new"]}
        if isinstance(value, dict) and ("from" in value or "to" in value):
            yield {"field": field, "paired": True, "before": _display(value.get("from")),
                   "after": _display(value.get("to"))}
        else:
            yield {"field": field, "value": _display(value)}
