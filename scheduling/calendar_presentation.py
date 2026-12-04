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


def calendar_labels(school):
    config = load_school_config(school.slug)
    scheduling = (config.raw if config else {}).get("scheduling", {})
    if not isinstance(scheduling, dict):
        raise ValidationError("Choose supported scheduling settings.")
    calendar = scheduling.get("calendar", {})
    if not isinstance(calendar, dict) or set(calendar) - {"labels"}:
        raise ValidationError("Choose supported calendar settings.")
    labels = calendar.get("labels", {})
    if not isinstance(labels, dict) or set(labels) - DEFAULT_LABELS.keys():
        raise ValidationError("Choose supported calendar labels.")
    if any(not isinstance(value, str) or not value.strip() or len(value) > 60
           or any(ord(char) < 32 for char in value) for value in labels.values()):
        raise ValidationError("Calendar labels must contain 1 to 60 characters on one line.")
    return {**DEFAULT_LABELS, **{key: value.strip() for key, value in labels.items()}}
