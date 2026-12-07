"""Configurable scheduling vocabulary, independent of permissions and behavior."""
import re

from django.core.exceptions import ValidationError

from core.services.config_loader import load_school_config


def staff_terms(school):
    config = load_school_config(school.slug)
    scheduling = (config.raw if config else {}).get("scheduling", {})
    if not isinstance(scheduling, dict):
        raise ValidationError("Scheduling configuration must be a mapping.")
    raw = scheduling.get("terminology", {})
    if not isinstance(raw, dict) or set(raw) - {"instructor", "instructors"}:
        raise ValidationError("Choose supported scheduling terminology settings.")
    if raw and set(raw) != {"instructor", "instructors"}:
        raise ValidationError("Provide both singular and plural instructor labels.")
    if any(not isinstance(value, str) or not value.strip() or len(value.strip()) > 40
           or any(ord(char) < 32 for char in value) or any(char in value for char in "<>{}")
           for value in raw.values()):
        raise ValidationError("Scheduling terminology must be plain text, 1 to 40 characters on one line.")
    # Existing schools keep their wording until an explicit terminology choice.
    singular, plural = (raw.get("instructor", "Teacher").strip(),
                        raw.get("instructors", "Teachers").strip())
    return {"singular": singular, "plural": plural,
            "singular_lower": singular.lower(), "plural_lower": plural.lower(),
            "availability": plural + " & availability", "all": "All " + plural.lower()}


def label_teacher_field(form, school):
    if "teacher" in form.fields:
        terms = staff_terms(school)
        form.fields["teacher"].label = terms["singular"]
        form.fields["teacher"].widget.attrs.update({
            "data-staff-singular": terms["singular_lower"],
            "data-staff-plural": terms["plural_lower"]})


def staff_message(school, message):
    """Format developer-owned copy only; never rewrite names or saved content."""
    terms = staff_terms(school)
    words = {'Teacher': terms['singular'], 'Teachers': terms['plural'],
             'teacher': terms['singular_lower'], 'teachers': terms['plural_lower']}
    if terms['singular_lower'][0] in 'aeiou':
        message = re.sub(r'\ba teacher\b', 'an teacher', message)
    return re.sub(r'\b(?:Teachers?|teachers?)\b', lambda match: words[match[0]], message)
