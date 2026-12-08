"""
ModelForms for the /ops/ superadmin portal.
Using ModelForm means new model fields auto-appear without code changes.
"""
import json

from django import forms
from django.contrib.auth.models import User

from core.models import OpsIncident, School
from core.services.billing_stripe import FOUNDER_PRICING_FLAG

_INPUT_STYLE = (
    "width:100%;padding:8px 10px;border:1px solid var(--dash-border,#e2e8f0);"
    "border-radius:6px;font-size:13px;box-sizing:border-box;"
    "background:var(--dash-bg,#fff);color:var(--dash-text,#0f172a);"
)
_TEXTAREA_STYLE = _INPUT_STYLE + "resize:vertical;"
_SELECT_CLASS = "dash-select"


def _apply_dash_attrs(form):
    """Apply consistent dash styling to all visible widgets after form init."""
    for name, field in form.fields.items():
        w = field.widget
        if isinstance(w, forms.CheckboxInput):
            continue
        elif isinstance(w, forms.Textarea):
            existing = w.attrs.get("style", "")
            w.attrs["style"] = _TEXTAREA_STYLE + existing
        elif isinstance(w, (forms.Select, forms.SelectMultiple)):
            w.attrs["class"] = w.attrs.get("class", "") + " " + _SELECT_CLASS
            w.attrs["style"] = "width:100%;box-sizing:border-box;"
        else:
            w.attrs["style"] = _INPUT_STYLE


class OpsSchoolCreateForm(forms.ModelForm):
    class Meta:
        model = School
        fields = [
            "slug", "display_name", "website_url",
            "plan", "is_active",
            "trial_end_date",
            "feature_flags",
        ]
        widgets = {
            "feature_flags": forms.Textarea(attrs={"rows": 6, "style": "font-family:monospace;font-size:12px;"}),
            "trial_end_date": forms.DateInput(attrs={"type": "date"}),
        }
        help_texts = {
            "slug": "URL-safe identifier, e.g. 'maple-dance-studio'. Cannot be changed after creation.",
            "feature_flags": "JSON overrides on top of plan defaults. Leave {} unless you need per-school overrides.",
            "trial_end_date": "Override the default trial length for this school.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_dash_attrs(self)

    def clean_slug(self):
        slug = self.cleaned_data.get("slug", "").strip().lower()
        if not slug:
            raise forms.ValidationError("Slug is required.")
        if School.objects.filter(slug=slug).exists():
            raise forms.ValidationError(f"A school with slug '{slug}' already exists.")
        return slug

    def clean_feature_flags(self):
        v = self.cleaned_data.get("feature_flags")
        if v is None:
            return {}
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except (ValueError, TypeError):
                raise forms.ValidationError("Invalid JSON.")
        if not isinstance(v, dict):
            raise forms.ValidationError("Must be a JSON object.")
        return v


class OpsSchoolEditForm(forms.ModelForm):
    founder_pricing_enabled = forms.BooleanField(
        required=False,
        label="Founder pricing enabled",
        help_text="Shows the private $24.99/month founder pricing option on this school's billing page.",
    )

    class Meta:
        model = School
        fields = [
            "display_name", "website_url",
            "plan", "is_active", "is_demo",
            "trial_end_date",
            "founder_pricing_enabled",
            "feature_flags",
            "stripe_customer_id", "stripe_subscription_id",
            "stripe_subscription_status",
            "stripe_cancel_at_period_end", "stripe_current_period_end",
            "app_fee_stripe_public_key", "app_fee_stripe_secret_key",
            "smtp_host", "smtp_port", "smtp_username", "smtp_password",
            "smtp_from_email", "smtp_use_tls",
        ]
        widgets = {
            "feature_flags": forms.Textarea(attrs={"rows": 8, "style": "font-family:monospace;font-size:12px;"}),
            "trial_end_date": forms.DateInput(attrs={"type": "date"}),
            "stripe_current_period_end": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "app_fee_stripe_secret_key": forms.PasswordInput(render_value=True),
            "smtp_password": forms.PasswordInput(render_value=True),
        }
        help_texts = {
            "is_demo": "Demo schools show the Demo Access Link card and magic-link generator.",
            "feature_flags": "JSON overrides on top of plan defaults. Leave {} to use plan defaults.",
            "trial_end_date": "Superadmin override for trial end. Clears itself when plan changes off trial.",
            "app_fee_stripe_public_key": "School's own Stripe publishable key (pk_live_… or pk_test_…). Required for application fee collection.",
            "app_fee_stripe_secret_key": "School's own Stripe secret key (sk_live_… or sk_test_…). Stored encrypted-at-rest. Never share.",
            "smtp_host": "Custom SMTP host (e.g. smtp.gmail.com). Leave blank to use Pontora's default email service.",
            "smtp_password": "SMTP password or app password. Stored as-is — not hashed.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.services.portal_environment import deployment_environment
        if deployment_environment():
            self.fields["is_demo"].disabled = True
            self.fields["is_demo"].initial = deployment_environment() == "demo"
        flags = getattr(self.instance, "feature_flags", None) or {}
        self.fields["founder_pricing_enabled"].initial = bool(flags.get(FOUNDER_PRICING_FLAG))
        self.fields["plan"].help_text = "Controls plan defaults and feature access, not the amount charged in Stripe."
        self.fields["founder_pricing_enabled"].help_text = (
            "Legacy $24.99/month offer. A school-specific subscription agreement takes precedence."
        )
        self.fields["stripe_customer_id"].help_text = "The school's customer record in Pontora's Stripe account, not its payment-collection account."
        self.fields["stripe_subscription_id"].help_text = "Existing Pontora subscription reference. Editing this does not create or change a subscription in Stripe."
        self.fields["stripe_subscription_status"].help_text = "Synced from Stripe. A manual correction here does not change the subscription in Stripe."
        self.fields["stripe_cancel_at_period_end"].help_text = "Stored Stripe state. Checking this does not request cancellation in Stripe."
        self.fields["stripe_current_period_end"].help_text = "Stored Stripe billing-period end, not the school's trial end date."
        _apply_dash_attrs(self)

    def field_groups(self):
        """Group existing controls without changing how the school form saves."""
        groups = (
            ("School details", "", ("display_name", "website_url", "is_active", "is_demo")),
            ("Access and trial", "Feature access is separate from negotiated subscription pricing.",
             ("plan", "trial_end_date", "feature_flags")),
            ("Payments from families", "The school's Stripe credentials for collecting application fees. These do not set its Pontora subscription price.",
             ("app_fee_stripe_public_key", "app_fee_stripe_secret_key")),
            ("Email delivery", "", ("smtp_host", "smtp_port", "smtp_username", "smtp_password", "smtp_from_email", "smtp_use_tls")),
            ("Pontora subscription", "Current subscription references and legacy pricing. Configure the agreed checkout price directly below this form.",
             ("founder_pricing_enabled", "stripe_customer_id", "stripe_subscription_id", "stripe_subscription_status", "stripe_cancel_at_period_end", "stripe_current_period_end")),
        )
        return [{"title": title, "description": description, "fields": [self[name] for name in names]}
                for title, description, names in groups]

    def clean_feature_flags(self):
        v = self.cleaned_data.get("feature_flags")
        if v is None:
            return {}
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except (ValueError, TypeError):
                raise forms.ValidationError("Invalid JSON.")
        if not isinstance(v, dict):
            raise forms.ValidationError("Must be a JSON object.")
        return v

    def clean(self):
        from core.forms_trial import validate_deferred_trial_edit
        from core.services.portal_environment import validate_deployment_stripe_key
        values = super().clean()
        validate_deferred_trial_edit(self.instance, values)
        for field, public in (("app_fee_stripe_secret_key", False), ("app_fee_stripe_public_key", True)):
            try:
                validate_deployment_stripe_key(values.get(field), publishable=public)
            except forms.ValidationError as exc:
                self.add_error(field, exc)
        return values

    def save(self, commit=True):
        instance = super().save(commit=False)
        flags = dict(self.cleaned_data.get("feature_flags") or {})
        if self.cleaned_data.get("founder_pricing_enabled"):
            flags[FOUNDER_PRICING_FLAG] = True
        else:
            flags.pop(FOUNDER_PRICING_FLAG, None)
        instance.feature_flags = flags
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class OpsUserCreateForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput,
        min_length=8,
        help_text="Minimum 8 characters.",
    )
    password_confirm = forms.CharField(
        widget=forms.PasswordInput,
        label="Confirm password",
    )
    school = forms.ModelChoiceField(
        queryset=School.objects.order_by("display_name", "slug"),
        required=False,
        empty_label="— No school (superuser / staff only) —",
        help_text="Assigns this user as a school admin. Leave blank for superusers.",
    )

    class Meta:
        model = User
        fields = ["username", "email", "first_name", "last_name", "is_staff", "is_superuser"]
        help_texts = {
            "is_staff": "Allows login to Django admin.",
            "is_superuser": "Full access to everything including the ops portal.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Render school labels as "Display Name (slug)" for clarity
        self.fields["school"].label_from_instance = lambda s: (
            f"{s.display_name} ({s.slug})" if s.display_name else s.slug
        )
        _apply_dash_attrs(self)

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get("password")
        pw2 = cleaned.get("password_confirm")
        if pw and pw2 and pw != pw2:
            raise forms.ValidationError("Passwords do not match.")
        return cleaned


class OpsIncidentForm(forms.ModelForm):
    class Meta:
        model = OpsIncident
        fields = [
            "title", "occurred_at", "severity", "status",
            "affected_school", "affected_user",
            "symptoms", "root_cause", "resolution", "prevention_notes",
            "resolved_at",
        ]
        widgets = {
            "occurred_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "resolved_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "symptoms": forms.Textarea(attrs={"rows": 4}),
            "root_cause": forms.Textarea(attrs={"rows": 4}),
            "resolution": forms.Textarea(attrs={"rows": 4}),
            "prevention_notes": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "symptoms": "What was observed or reported — copy the email or error message here.",
            "root_cause": "The specific technical reason this occurred.",
            "resolution": "What was done to fix it.",
            "prevention_notes": "Code or config change to prevent recurrence.",
            "resolved_at": "Leave blank if still open.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["affected_school"].queryset = School.objects.order_by("display_name", "slug")
        self.fields["affected_school"].label_from_instance = lambda s: (
            f"{s.display_name} ({s.slug})" if s.display_name else s.slug
        )
        self.fields["affected_user"].queryset = User.objects.order_by("username")
        self.fields["affected_user"].label_from_instance = lambda u: (
            f"{u.username} ({u.email})" if u.email else u.username
        )
        # Pre-format datetime-local values
        for fname in ("occurred_at", "resolved_at"):
            if self.instance and getattr(self.instance, fname):
                self.initial[fname] = getattr(self.instance, fname).strftime("%Y-%m-%dT%H:%M")
        _apply_dash_attrs(self)


class OpsUserEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["username", "email", "first_name", "last_name", "is_active", "is_staff", "is_superuser"]
        help_texts = {
            "is_staff": "Allows login to Django admin.",
            "is_superuser": "Full access to everything including the ops portal.",
            "is_active": "Uncheck to deactivate (block login) without deleting.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_dash_attrs(self)
