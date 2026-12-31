"""Presentation shared by the Ops log and reservation history."""
from datetime import timedelta

ROUTINE_PAGES = ("dashboard", "submissions_list", "leads_list", "reports")


def group_page_views(entries):
    """Group adjacent routine views on this results page, keeping IPs as request evidence only."""
    rows = []
    previous = None
    for entry in entries:
        key = None
        if (entry.extra.get("name") == "page_view" and entry.extra.get("page") in ROUTINE_PAGES
                and entry.actor_id and entry.object_id and entry.model_label == "core.school"
                and entry.action == "action" and not entry.changes):
            key = (entry.environment, entry.actor_id, entry.object_id, entry.extra,
                   entry.path, entry.user_agent)
        request = {"time": entry.created_at, "ip": entry.ip_address}
        if key and key == previous and rows[-1].created_at - entry.created_at <= timedelta(seconds=30):
            group = rows[-1]
            group.view_requests.append(request)
            if group.ip_address != entry.ip_address:
                group.mixed_ips = True
        else:
            entry.view_requests = [request]
            entry.mixed_ips = False
            rows.append(entry)
        previous = key
    return rows


def login_device(agent):
    """Best-effort client label, not proof of who opened a link."""
    browser = next((label for marker, label in (
        ("Edg/", "Edge"), ("EdgiOS/", "Edge"), ("EdgA/", "Edge"), ("Firefox/", "Firefox"), ("FxiOS/", "Firefox"),
        ("Chrome/", "Chrome"), ("CriOS/", "Chrome"), ("Safari/", "Safari"),
    ) if marker in agent), "")
    device = next((label for marker, label in (
        ("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android"),
        ("Windows", "Windows"), ("Macintosh", "Mac"), ("Linux", "Linux"),
    ) if marker in agent), "")
    return " / ".join(filter(None, (browser, device))) or "Unknown"

# Additions to the school form must not automatically become audit payloads.
SCHOOL_VALUE_FIELDS = frozenset({
    "display_name", "website_url", "plan", "is_active", "is_demo", "trial_end_date",
    "founder_pricing_enabled", "stripe_subscription_status", "stripe_cancel_at_period_end",
    "smtp_host", "smtp_username", "smtp_from_email", "app_fee_stripe_public_key",
    "stripe_customer_id", "stripe_subscription_id",
    "stripe_current_period_end", "smtp_port", "smtp_use_tls",
})


def flag_diff(before, after):
    changes = {}
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if key in before and key in after and type(old) is type(new) and old == new:
            continue
        # Absence means inheritance; an explicit null or other extension is not a boolean.
        if (key not in before or isinstance(old, bool)) and (key not in after or isinstance(new, bool)):
            changes[key] = {"old": old, "new": new}
        else:
            changes[key] = "Changed"
    return changes


def school_edit_diff(form):
    """Use the saved overrides, including normalization by the founder pricing control."""
    changes = {
        name: {
            "old": str(form[name].initial),
            "new": str(form.cleaned_data[name]),
        } if name in SCHOOL_VALUE_FIELDS else "Changed"
        for name in form.changed_data if name != "feature_flags"
    }
    flags = flag_diff(form.initial.get("feature_flags") or {}, form.instance.feature_flags)
    if flags:
        changes["feature_flags"] = flags
    return changes


def _safe_flag_change(pair):
    if pair == "Changed":
        return True
    return (isinstance(pair, dict) and pair.keys() == {"old", "new"}
            and all(v is None or isinstance(v, bool) for v in pair.values()))


def visible_changes(changes, extra):
    """Apply the same boundary to pre-existing school edits without rewriting evidence."""
    if (extra or {}).get("name") != "edit_school":
        return changes
    visible = {}
    for key, value in (changes or {}).items():
        if key == "feature_flags" and isinstance(value, dict) and value:
            # Legacy entries contain whole serialized configurations. Never parse or display them.
            if all(_safe_flag_change(pair) for pair in value.values()):
                visible.update({f"feature_flags.{name}": pair for name, pair in value.items()})
                continue
        visible[key] = value if key in SCHOOL_VALUE_FIELDS else "Changed"
    return visible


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
    for field, value in visible_changes(fields, extra).items():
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
