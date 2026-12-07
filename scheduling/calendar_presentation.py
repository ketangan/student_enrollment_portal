"""Calendar vocabulary only. Capabilities and permissions still own behavior."""
from django.core.exceptions import ValidationError

from core.services.config_loader import load_school_config


DEFAULT_LABELS = {
    "offerings": "Workshops", "session": "Session", "reservation": "Reservation",
    "party": "Party", "camp": "Camp", "lesson": "Lesson", "class": "Class",
    "program_session": "Program session", "recurring": "Recurring lessons",
    "trial": "Trial lesson", "availability": "Availability",
    "group_class": "Group class",
}


def session_occupancy(occupied, capacity, *, blocked="", available=True):
    """Display capacity already determined by the inventory services, never infer payments."""
    state = "empty" if occupied == 0 else "full" if occupied >= capacity else "partial"
    label = blocked or ("Open" if state == "empty" and available else
                        "Empty" if state == "empty" else "Full" if state == "full" else f"{occupied}/{capacity}")
    return {"occupied": occupied, "capacity": capacity, "occupancyState": state,
            "occupancyLabel": label, "openSpots": available and not blocked and occupied < capacity,
            "occupancyPercent": min(100, round(100 * occupied / capacity)) if capacity else 0}


def session_tooltip(program, start, end, participants):
    """Times arrive in the location's timezone, not the staff browser's timezone."""
    def clock(value):
        return str(value.hour % 12 or 12) + (f":{value.minute:02d}" if value.minute else "")
    first_period, last_period = start.strftime('%p').lower(), end.strftime('%p').lower()
    first = clock(start) + (f" {first_period}" if first_period != last_period else "")
    return f"{program} \u00b7 {first}\u2013{clock(end)} {last_period}\n" + (', '.join(participants) or 'No participants')


def _calendar_settings(school):
    config = load_school_config(school.slug)
    scheduling = (config.raw if config else {}).get("scheduling", {})
    if not isinstance(scheduling, dict):
        raise ValidationError("Choose supported scheduling settings.")
    calendar = scheduling.get("calendar", {})
    if not isinstance(calendar, dict) or set(calendar) - {"labels", "display"}:
        raise ValidationError("Choose supported calendar settings.")
    return calendar


def calendar_display(school):
    display = _calendar_settings(school).get('display', {})
    if not isinstance(display, dict) or set(display) - {'start_hour', 'end_hour', 'slot_height', 'scroll_outside_hours_only'}:
        raise ValidationError('Choose supported calendar display settings.')
    if not display:
        return {}
    scroll = display.get('scroll_outside_hours_only', False)
    if type(scroll) is not bool:
        raise ValidationError('Calendar scroll setting must be true or false.')
    start, end, height = (display.get(key) for key in ('start_hour', 'end_hour', 'slot_height'))
    if (any(type(value) is not int for value in (start, end, height))
            or not 0 <= start < end <= 24 or not 24 <= height <= 80):
        raise ValidationError('Calendar display requires ordered hours from 0 to 24 and slot height from 24 to 80.')
    return {'slotMinTime': f'{start:02d}:00:00', 'slotMaxTime': f'{end:02d}:00:00', 'slotHeight': height,
            **({'scrollOutsideHoursOnly': True} if scroll else {})}


def calendar_labels(school):
    calendar = _calendar_settings(school)
    labels = calendar.get("labels", {})
    if not isinstance(labels, dict) or set(labels) - DEFAULT_LABELS.keys():
        raise ValidationError("Choose supported calendar labels.")
    if any(not isinstance(value, str) or not value.strip() or len(value) > 60
           or any(ord(char) < 32 for char in value) for value in labels.values()):
        raise ValidationError("Calendar labels must contain 1 to 60 characters on one line.")
    return {**DEFAULT_LABELS, **{key: value.strip() for key, value in labels.items()}}
