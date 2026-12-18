"""Replacement-only credentials shared by the two school administration forms."""
from django import forms


SCHOOL_CREDENTIAL_FIELDS = ("app_fee_stripe_secret_key", "smtp_password", "lead_webhook_token")


class SchoolCredentialMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in SCHOOL_CREDENTIAL_FIELDS:
            if name in self.fields:
                self.initial.pop(name, None)
                field = self.fields[name]
                field.widget = forms.PasswordInput(attrs={**field.widget.attrs, "autocomplete": "new-password"})
                field.help_text = "Leave blank to keep the saved value."

    def clean(self):
        values = super().clean()
        for name in SCHOOL_CREDENTIAL_FIELDS:
            if not values.get(name):
                # Omit the field from ModelForm's assignment, including on partial POSTs.
                values.pop(name, None)
        return values
