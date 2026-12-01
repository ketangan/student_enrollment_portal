import uuid
from datetime import date
from decimal import Decimal
from django import forms
from django.core.validators import MaxValueValidator
from .models import Location, Offering, Reservation
from .access import staff_locations
from .staff_notifications import NotificationFormMixin


class ReservationFilterForm(forms.Form):
    q = forms.CharField(label="Customer or workshop", required=False, max_length=100,
                        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Name, email or workshop"}))
    location = forms.ModelChoiceField(label="Studio", queryset=Location.objects.none(), required=False, empty_label="All studios")
    offering = forms.ModelChoiceField(label="Workshop", queryset=Offering.objects.none(), required=False, empty_label="All workshops")
    prep = forms.ChoiceField(label="Prep status", required=False, choices=[("", "All prep statuses"),
        ("pending", "Preparation pending"), ("complete", "Complete"), ("hold", "On hold"), ("not_required", "Not required")])
    hide_completed = forms.BooleanField(label="Hide completed workshops", required=False, initial=True)
    show_completed = forms.BooleanField(label="Show completed", required=False,
        widget=forms.CheckboxInput(attrs={"role": "switch"}))
    state = forms.ChoiceField(label="Status", required=False, choices=[("", "All statuses"), *Reservation.State.choices])
    date_from = forms.DateField(label="From", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="Through", required=False, widget=forms.DateInput(attrs={"type": "date"}),
                              validators=[MaxValueValidator(date(9999, 12, 30))])

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = staff_locations(profile)
        self.fields["offering"].queryset = Offering.objects.filter(location__in=staff_locations(profile)).select_related("location")
        self.fields["offering"].label_from_instance = lambda offering: f"{offering.name} ({offering.location.name})"

    def clean(self):
        data = super().clean()
        if data.get("date_from") and data.get("date_to") and data["date_from"] > data["date_to"]:
            self.add_error("date_to", "Choose a date on or after From.")
        return data


class QuoteForm(forms.Form):
    online = forms.BooleanField(required=False, label="Collect payment online")
    source_revision = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput)
    total = forms.DecimalField(label="Total (USD)", min_value=0, max_value=Decimal("999999.99"), decimal_places=2, max_digits=8)
    deposit = forms.DecimalField(label="Deposit (USD; zero means full payment required)", min_value=0, max_value=Decimal("999999.99"), decimal_places=2, max_digits=8, initial=0)
    confirm = forms.BooleanField(label="I approve this quote and the 30-minute capacity hold")

    def clean(self):
        data = super().clean()
        if data.get("deposit") is not None and data.get("total") is not None and data["deposit"] > data["total"]:
            self.add_error("deposit", "The deposit cannot exceed the total.")
        return data


class CancellationForm(NotificationFormMixin, forms.Form):
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    resolution = forms.ChoiceField(label="Payment handling", widget=forms.RadioSelect,
        choices=[("without_refund", "Cancel without refund"), ("with_refund", "Cancel and refund remaining payment")])
    reason = forms.CharField(label="Note (optional)", max_length=240, required=False,
        widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, unpaid=False, **kwargs):
        super().__init__(*args, **kwargs)
        if unpaid:
            self.fields["resolution"].widget = forms.HiddenInput()
            self.fields["resolution"].initial = "without_refund"
            self.fields["resolution"].required = False

    def clean_resolution(self):
        # Preserve explicit choices on retries, even after a refund reduces the balance to zero.
        return self.cleaned_data["resolution"] or "without_refund"


class RefundForm(forms.Form):
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    attempt = forms.ChoiceField(label="Original payment")
    amount = forms.DecimalField(label="Refund (USD)", min_value=Decimal("0.01"), max_value=Decimal("999999.99"), decimal_places=2, max_digits=8)
    reason = forms.CharField(label="Reason", max_length=240)
    confirm = forms.BooleanField(label="I approve returning this amount to the original payment method")

    def __init__(self, *args, order, **kwargs):
        super().__init__(*args, **kwargs)
        attempts = list(order.attempts.filter(state="paid").order_by("created_at"))
        self.fields["attempt"].choices = [(str(a.public_id), f"${a.amount:.2f} (payment ...{a.provider_intent[-8:]})")
            for a in attempts]


class BookingRefundForm(forms.Form):
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    expected_total = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    expected_net = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    expected_state = forms.ChoiceField(choices=Reservation.State.choices, widget=forms.HiddenInput)
    amount = forms.DecimalField(label="Amount to refund (USD)", min_value=Decimal("0.01"),
        max_value=Decimal("999999.99"), decimal_places=2, max_digits=8,
        widget=forms.NumberInput(attrs={"inputmode": "decimal", "placeholder": "0.00"}))
    description = forms.CharField(label="Description (optional)", required=False, max_length=240,
        widget=forms.Textarea(attrs={"rows": 2}))
