from decimal import Decimal

from django import forms

from .appointment_models import LessonBookingOffer
from .editing import protect_edit
from .lesson_models import LessonService, LessonTeacher, LessonStudent
from .models import Location, Room


class OfferForm(forms.ModelForm):
    price = forms.DecimalField(min_value=0, max_value=1000, decimal_places=2, initial=0,
        label="Price (USD, collected by studio)")

    class Meta:
        model = LessonBookingOffer
        fields = ["title", "service", "teacher", "location", "room", "public_trials", "family_booking",
            "makeup_eligible", "notice_hours", "horizon_days", "interval_minutes", "published"]
        labels = {"public_trials": "Allow public trial bookings", "family_booking": "Allow authorized families to book",
            "makeup_eligible": "Apply the studio's make-up credit policy to these bookings",
            "notice_hours": "Minimum booking notice (hours)", "horizon_days": "Book up to this many days ahead",
            "interval_minutes": "Start times every", "published": "Publish this offer"}

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        from .terminology import label_teacher_field
        label_teacher_field(self, profile.school)
        self.instance.profile = profile
        for name, model, path in [("service", LessonService, "profile"), ("teacher", LessonTeacher, "profile"),
                                 ("location", Location, "profile"), ("room", Room, "location__profile")]:
            self.fields[name].queryset = model.objects.filter(**{path: profile})
        self.fields["price"].initial = self.instance.price
        from .program_catalog import enabled, configure_choice
        configure_choice(self.fields["service"], profile)
        if enabled(profile):
            from .lesson_forms import ServiceTeacherSelect
            self.fields["service"].widget.attrs["data-lesson-service"] = ""
            self.fields["teacher"].widget = ServiceTeacherSelect(attrs={"data-service-teacher": ""})
            label_teacher_field(self, profile.school)
            self.fields["teacher"].queryset = self.fields["teacher"].queryset.filter(is_active=True).prefetch_related("services")
            from .teacher_formats import eligible_teachers
            self.fields['teacher'].queryset = eligible_teachers(self.fields['teacher'].queryset, profile, 'trial')
            self.fields["price"].label = "Price (USD)"
            self.fields["duration_minutes"] = forms.IntegerField(min_value=10, max_value=180,
                initial=self.instance.lesson_duration if self.instance.pk else 30, label="Duration (minutes)")
        from .room_policy import configure_rooms
        configure_rooms(self, profile)
        from .program_catalog import choices, configure_teacher_choices
        if enabled(profile) and self.instance.pk:
            self.fields['service'].queryset = choices(profile, self.instance.service)
        configure_teacher_choices(self, profile)
        protect_edit(self, profile)

    def clean(self):
        data = super().clean()
        if "price" in data:
            self.instance.fee_cents = int(data["price"] * 100)
        if "duration_minutes" in data:
            self.instance.duration_minutes = data["duration_minutes"]
        return data


class AvailabilityForm(forms.Form):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    student = forms.ModelChoiceField(queryset=LessonStudent.objects.none(), required=False)

    def __init__(self, *args, students=None, **kwargs):
        super().__init__(*args, **kwargs)
        if students is None:
            del self.fields["student"]
        else:
            self.fields["student"].queryset = students
            self.fields["student"].required = True


class TrialContactForm(forms.Form):
    contact_name = forms.CharField(max_length=100, label="Your name")
    contact_email = forms.EmailField(max_length=254, label="Your email")
    student_name = forms.CharField(max_length=100, label="Student name")
    authority = forms.BooleanField(label="I am booking for myself or a child I am authorized to book for.")

    def __init__(self, *args, require_authority=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not require_authority:
            del self.fields['authority']


class OfflineLessonPaymentForm(forms.Form):
    key = forms.UUIDField(widget=forms.HiddenInput)
    kind = forms.ChoiceField(choices=[("payment", "Payment received"), ("refund", "Refund issued")])
    amount = forms.DecimalField(min_value=Decimal("0.01"), max_value=1000, decimal_places=2, label="Amount (USD)")
    reference = forms.CharField(max_length=100, label="Receipt / reference")
    confirm = forms.BooleanField(label="I am recording a local test payment, not charging a customer.")
