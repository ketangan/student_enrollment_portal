"""Keep school delivery under the dedicated Ops action, not the JSON editors."""
import json

from django import forms

from core.services.feature_flags import SCHOOL_EMAIL_FLAG


class SchoolFlagsField(forms.JSONField):
    def prepare_value(self, value):
        if isinstance(value, dict):
            value = {key: flag for key, flag in value.items() if key != SCHOOL_EMAIL_FLAG}
        return super().prepare_value(value)

    def clean(self, value):
        flags = super().clean(value)
        if flags is None:
            return {}
        if isinstance(flags, str):
            try:
                flags = json.loads(flags)
            except ValueError:
                raise forms.ValidationError("Invalid JSON.")
        if not isinstance(flags, dict):
            raise forms.ValidationError("Must be a JSON object.")
        if SCHOOL_EMAIL_FLAG in flags:
            raise forms.ValidationError("Use School Email Delivery in Ops to change this setting.")
        return flags


def preserve_school_email(flags, saved):
    if SCHOOL_EMAIL_FLAG in saved:
        flags[SCHOOL_EMAIL_FLAG] = saved[SCHOOL_EMAIL_FLAG]
    else:
        flags.pop(SCHOOL_EMAIL_FLAG, None)
    return flags
