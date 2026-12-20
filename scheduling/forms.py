from datetime import timedelta, timezone as datetime_timezone
from decimal import Decimal

from django import forms

from .models import InventoryCatalog, LessonAvailability, LessonSeries, Location, Offering, PartyRequest, Room, Session
from .capabilities import has_capability
from .access import staff_locations
from .timezones import US_TIMEZONE_CHOICES


class LocationForm(forms.ModelForm):
    timezone_name = forms.ChoiceField(label="Time zone", choices=US_TIMEZONE_CHOICES)

    class Meta:
        model = Location
        fields = ["name", "address", "timezone_name", "default_tax_rate"]
        labels = {"name": "Location name", "default_tax_rate": "Default sales tax (%)"}
        help_texts = {"default_tax_rate": "Used by workshop checkout and party packages without a tax override. Changes apply to new bookings only. Enter 0 for no tax."}
        widgets = {"default_tax_rate": forms.NumberInput(attrs={"step": "0.001", "inputmode": "decimal"})}

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.profile = profile
        saved_zone = self.instance.timezone_name
        if self.instance.pk and saved_zone not in dict(US_TIMEZONE_CHOICES):
            # Preserve legacy records without offering worldwide zones to new locations.
            self.fields["timezone_name"].choices = [
                *US_TIMEZONE_CHOICES, (saved_zone, f"Current: {saved_zone.replace('_', ' ')}")]
        if self.is_bound and "default_tax_rate" not in self.data:
            self.fields["default_tax_rate"].disabled = True
        self.fields["timezone_name"].initial = self.instance.timezone_name
        if self.instance.pk and (Session.objects.filter(offering__location=self.instance).exists() or PartyRequest.objects.filter(offering__location=self.instance).exists() or LessonAvailability.objects.filter(location=self.instance).exists() or LessonSeries.objects.filter(location=self.instance).exists()):
            self.fields["timezone_name"].disabled = True


class RoomForm(forms.ModelForm):
    class Meta:
        model = Room
        fields = ["name", "location", "capacity"]
        labels = {"name": "Room name", "capacity": "Room capacity"}

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = staff_locations(profile)
        self.fields["location"].disabled = bool(self.instance.pk)


class OfferingForm(forms.ModelForm):
    payment_at_booking = forms.ChoiceField(label="Payment at booking", required=False,
        choices=[("full", "Full payment"), ("deposit", "Deposit")])

    class Meta:
        model = Offering
        fields = ["name", "location", "description", "inventory_catalog", "allow_deferred_selections", "price_per_participant", "payment_at_booking", "deposit_per_participant", "accepts_requests"]
        labels = {"name": "Workshop name", "inventory_catalog": "Catalog",
                  "price_per_participant": "Price per participant (USD)",
                  "deposit_per_participant": "Deposit per participant (USD)",
                  "allow_deferred_selections": "Allow participants to choose designs at the studio"}
        widgets = {"description": forms.Textarea(attrs={"rows": 4}),
                   "price_per_participant": forms.NumberInput(attrs={"min": "0", "step": "0.01", "inputmode": "decimal"}),
                   "deposit_per_participant": forms.NumberInput(attrs={"min": "0.50", "step": "0.01", "inputmode": "decimal"})}

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and "price_per_participant" not in self.data:
            self.fields["price_per_participant"].disabled = True
        self.initial["payment_at_booking"] = "deposit" if self.instance.deposit_per_participant else "full"
        self.fields["deposit_per_participant"].required = False
        self.fields["location"].queryset = staff_locations(profile)
        self.fields["location"].disabled = bool(self.instance.pk)
        if not has_capability(profile, "parties"):
            self.instance.accepts_party_requests = False
        self.fields["inventory_catalog"].queryset = InventoryCatalog.objects.filter(profile=profile)
        # Existing uncatalogued bookings must keep their original selection source.
        legacy_choices = self.instance.pk and not self.instance.inventory_catalog_id and (
            self.instance.sessions.filter(requests__isnull=False).exists()
            or self.instance.party_requests.exists()
            or self.instance.camps.filter(registrations__isnull=False).exists()
        )
        if legacy_choices or not self.fields["inventory_catalog"].queryset.exists():
            del self.fields["inventory_catalog"]
        else:
            self.fields["inventory_catalog"].required = True
        from .school_navigation import school_policy
        policies = school_policy(profile.school)
        workflow = policies["workflows"]
        if policies["navigation"]["simplified"]:
            self.fields["name"].label = "Class name"
        if workflow["class_setup"] == "requests":
            self.fields["accepts_requests"].label = "Accept registration requests"
            self.fields.pop("payment_at_booking", None)
            self.fields.pop("deposit_per_participant", None)
        else:
            self.fields.pop("accepts_requests", None)
        if workflow["class_setup"] == "schedule":
            for name in ("price_per_participant", "payment_at_booking", "deposit_per_participant"):
                self.fields.pop(name, None)
            if not self.instance.pk:
                self.instance.price_per_participant = Decimal(0)
                self.instance.deposit_per_participant = Decimal(0)
                self.instance.accepts_requests = False
        if "inventory" not in workflow["optional_features"]:
            self.fields.pop("inventory_catalog", None)
        if "participant_choices" not in workflow["optional_features"]:
            self.fields.pop("allow_deferred_selections", None)

    def clean(self):
        data = super().clean()
        if "inventory_catalog" not in self.fields and self.data.get(self.add_prefix("inventory_catalog")):
            raise forms.ValidationError("Catalog selection is unavailable. Reload the workshop.")
        if "payment_at_booking" not in self.fields:
            return data
        if "payment_at_booking" not in self.data and "deposit_per_participant" not in self.data:
            data["deposit_per_participant"] = self.instance.deposit_per_participant
            return data
        if data.get("payment_at_booking") == "full":
            data["deposit_per_participant"] = Decimal(0)
        else:
            deposit = data.get("deposit_per_participant")
            if deposit is None or deposit < Decimal("0.50"):
                self.add_error("deposit_per_participant", "Enter a deposit of at least $0.50 per participant.")
        return data


class SessionForm(forms.ModelForm):
    class Meta:
        model = Session
        fields = ["starts_at", "ends_at", "room", "capacity", "lesson_service", "teacher"]
        labels = {"starts_at": "Starts", "ends_at": "Ends", "room": "Room (optional)", "capacity": "Participant capacity"}
        widgets = {name: forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}) for name in ["starts_at", "ends_at"]}

    def __init__(self, *args, offering, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.offering = offering
        self.fields["room"].queryset = Room.objects.filter(location=offering.location)
        from .group_lessons import configure_teacher_fields
        configure_teacher_fields(self, offering.location.profile)


class WorkshopSessionForm(SessionForm):
    duration_minutes = forms.IntegerField(label="Duration (min)", min_value=1, initial=120)

    class Meta:
        model = Session
        fields = ["starts_at", "duration_minutes", "room", "capacity", "lesson_service", "teacher"]
        labels = {"starts_at": "Start time", "room": "Room (optional)", "capacity": "Capacity"}
        widgets = {"starts_at": forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"})}

    def __init__(self, *args, offering, **kwargs):
        super().__init__(*args, offering=offering, **kwargs)
        self._original_start = self.instance.starts_at
        self._original_end = self.instance.ends_at
        self._original_duration = None
        if self._original_start and self._original_end:
            elapsed = self._original_end.astimezone(datetime_timezone.utc) - self._original_start.astimezone(datetime_timezone.utc)
            self._original_duration = max(1, round(elapsed.total_seconds() / 60))
            self.initial["duration_minutes"] = self._original_duration

    def clean(self):
        cleaned = super().clean()
        return clean_session_time(self, cleaned)


def clean_session_time(self, cleaned):
    """Shared elapsed-time calculation for setup and reviewed session changes."""
    start, duration = cleaned.get("starts_at"), cleaned.get("duration_minutes")
    # A minute-resolution editor must not alter legacy seconds on a capacity-only edit.
    unchanged_start = start and self._original_start and start == self._original_start.replace(second=0, microsecond=0)
    if unchanged_start:
        start = cleaned["starts_at"] = self._original_start
    self.instance.ends_at = self._original_end if unchanged_start else None
    if start and duration:
        if unchanged_start and duration == self._original_duration:
            self.instance.ends_at = self._original_end
        else:
            try:
                # Duration is elapsed time, including sessions spanning a DST transition.
                self.instance.ends_at = start.astimezone(datetime_timezone.utc) + timedelta(minutes=duration)
            except OverflowError:
                self.add_error("duration_minutes", "Enter a shorter duration.")
    return cleaned
