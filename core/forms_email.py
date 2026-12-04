"""Shared school email delivery and branding settings."""
from django import forms

from core.models import School


class SchoolEmailSettingsForm(forms.ModelForm):
    def __init__(self, data=None, *args, **kwargs):
        if data is not None and data.get('delivery_mode') == 'pontora':
            data = data.copy()
            for name in self.Meta.fields:
                data[name] = 'on' if name == 'smtp_use_tls' else ''
        super().__init__(data, *args, **kwargs)

    @property
    def custom_delivery(self):
        if self.is_bound and 'delivery_mode' in self.data:
            return self.data.get('delivery_mode') == 'custom'
        return bool(self.instance.smtp_host)

    smtp_port = forms.IntegerField(label="Port", required=False, min_value=1, max_value=65535,
        widget=forms.NumberInput(attrs={"placeholder": "587"}))
    smtp_password = forms.CharField(label="Password / app password", required=False,
        max_length=255, strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Leave blank to keep the saved password.")

    class Meta:
        model = School
        fields = ("smtp_host", "smtp_port", "smtp_username", "smtp_password", "smtp_from_email", "smtp_use_tls")
        labels = {"smtp_host": "SMTP host", "smtp_username": "Username",
            "smtp_from_email": "From email", "smtp_use_tls": "Use TLS"}
        widgets = {"smtp_username": forms.TextInput(attrs={"autocomplete": "off"})}

    def clean_smtp_password(self):
        return self.cleaned_data["smtp_password"] or self.instance.smtp_password

    def clean(self):
        data = super().clean()
        mode = self.data.get('delivery_mode')
        if mode not in {None, 'pontora', 'custom'}:
            raise forms.ValidationError('Choose an email service.')
        if mode == 'custom' and not data.get('smtp_host'):
            self.add_error('smtp_host', 'Enter your SMTP host.')
        return data

    def save(self, commit=True):
        school = super().save(commit=False)
        if self.data.get('delivery_mode') == 'pontora':
            school.smtp_host = school.smtp_username = school.smtp_password = school.smtp_from_email = ''
            school.smtp_port = None
            school.smtp_use_tls = True
        if commit:
            school.save(update_fields=self.Meta.fields)
        return school


def clear_delivery(school):
    school.smtp_host = school.smtp_username = school.smtp_password = school.smtp_from_email = ""
    school.smtp_port = None
    school.smtp_use_tls = True
    school.save(update_fields=SchoolEmailSettingsForm.Meta.fields)


class EmailBrandForm(forms.ModelForm):
    email_background_enabled = forms.TypedChoiceField(
        label='Background', choices=((True, 'Base color'), (False, 'White')),
        coerce=lambda value: value == 'True', widget=forms.RadioSelect)

    def __init__(self, data=None, *args, **kwargs):
        # Older clients may post only the original branding controls.
        if data is not None and kwargs.get('instance'):
            data = data.copy()
            for name in self.Meta.fields[3:]:
                if name not in data:
                    data[name] = getattr(kwargs['instance'], name)
        super().__init__(data, *args, **kwargs)

    class Meta:
        model = School
        fields = ('email_brand_name', 'email_brand_color', 'email_signoff', 'email_background_enabled')
        labels = {'email_brand_name': 'Business name', 'email_brand_color': 'Brand color', 'email_signoff': 'Sign-off'}
        widgets = {'email_brand_color': forms.HiddenInput(), 'email_signoff': forms.Textarea(attrs={'rows': 3})}


class EmailBrandPresetForm(EmailBrandForm):
    """Operator-only preset validation; these fields are not staff controls."""

    def clean_email_logo_url(self):
        value = self.cleaned_data['email_logo_url']
        if value and not value.startswith('https://'):
            raise forms.ValidationError('Use an HTTPS image URL.')
        return value

    class Meta(EmailBrandForm.Meta):
        fields = EmailBrandForm.Meta.fields + ('email_body_font', 'email_heading_font',
            'email_background_color', 'email_text_color', 'email_accent_color', 'email_logo_url')
