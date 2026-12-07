from datetime import date, timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from zoneinfo import ZoneInfo

from .models import Location, Room
from .lesson_models import (LessonService, LessonTeacher, LessonAvailability, LessonClosure,
                            LessonHousehold, LessonStudent)


class ServiceForm(forms.ModelForm):
    class Meta:
        model = LessonService
        fields = ["name", "subject", "duration_minutes", "is_active"]
        labels = {"duration_minutes": "Duration (minutes)", "is_active": "Active"}


class TeacherForm(forms.ModelForm):
    login_username = forms.CharField(required=False, max_length=150, label="Teacher login username",
        help_text="Assign an existing active account. This grants access only to this teacher's self-service pages.")
    login_verified = forms.BooleanField(required=False,
        label="I have verified that this login belongs to this teacher")

    class Meta:
        model = LessonTeacher
        fields = ["name", "services", "buffer_minutes", "travel_minutes", "is_active", "booking_host"]
        labels = {"buffer_minutes": "Gap between lessons (minutes)", "travel_minutes": "Gap when changing locations (minutes)", "booking_host": "Same person as visit host (optional)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .terminology import staff_message
        for name in ('login_username', 'login_verified'):
            self.fields[name].label = staff_message(self.instance.profile.school, self.fields[name].label)
            self.fields[name].help_text = staff_message(self.instance.profile.school, self.fields[name].help_text)
        if self.instance.profile.school.unified_program_catalog:
            from .teacher_formats import CHOICES
            self.fields['email'] = forms.EmailField(required=False, label='Email', initial=self.instance.email)
            self.fields['formats'] = forms.MultipleChoiceField(choices=CHOICES,
                widget=forms.CheckboxSelectMultiple(), label='Formats',
                initial=[key for key, _ in CHOICES if getattr(self.instance, f'allows_{key}')])
        from .school_navigation import school_policy
        policy = school_policy(self.instance.profile.school)
        if policy["navigation"]["simplified"]:
            self.fields["services"].widget = forms.CheckboxSelectMultiple()
            self.fields["services"].label = "Lesson types"
            self.fields["is_active"].label = "Active"
            if policy["navigation"]["single_location"]:
                # Omitted settings retain the instance/default value on save.
                self.fields.pop("travel_minutes")
        if "visits" not in policy["navigation"]["features"]:
            self.fields.pop("booking_host")
        if not policy["workflows"]["teacher_self_service"]:
            self.fields.pop("login_username")
            self.fields.pop("login_verified")
        elif self.instance.login_user_id:
            self.initial["login_username"] = self.instance.login_user.get_username()

    def clean(self):
        data = super().clean()
        if 'formats' in data:
            from .teacher_formats import CHOICES
            for key, _ in CHOICES:
                setattr(self.instance, f'allows_{key}', key in data['formats'])
        if 'email' in data:
            self.instance.email = data['email']
        if "login_username" not in self.fields:
            return data
        username = data.get("login_username", "")
        account = None
        if username:
            account = get_user_model().objects.filter(username=username, is_active=True).first()
            if account is None or LessonTeacher.objects.filter(profile=self.instance.profile,
                    login_user=account).exclude(pk=self.instance.pk).exists():
                from .terminology import staff_message
                self.add_error("login_username", staff_message(self.instance.profile.school, "Choose an active account not already assigned to another teacher in this school."))
                return data
            if account.pk != self.instance.login_user_id and not data.get("login_verified"):
                from .terminology import staff_message
                self.add_error("login_verified", staff_message(self.instance.profile.school, "Verify the account holder before granting teacher access."))
                return data
        self.instance.login_user = account
        return data

    def _save_m2m(self):
        super()._save_m2m()
        if "programs" in self.cleaned_data:
            from .program_catalog import adapter
            # Archiving a program must not erase its existing teacher assignments.
            retained = list(self.instance.services.filter(
                Q(program__is_active=False) | Q(program__in=self.cleaned_data["programs"])))
            assigned_programs = {service.program_id for service in retained}
            added = [adapter(self.instance.profile, p) for p in self.cleaned_data["programs"]
                     if p.pk not in assigned_programs]
            self.instance.services.set(retained + added)


class AvailabilityForm(forms.ModelForm):
    class Meta:
        model = LessonAvailability
        fields = ["teacher", "location", "weekday", "start_time", "end_time"]
        widgets = {key: forms.TimeInput(attrs={"type": "time"}) for key in ["start_time", "end_time"]}


class ClosureForm(forms.ModelForm):
    class Meta:
        model = LessonClosure
        fields = ["location", "teacher", "first_date", "last_date", "reason"]
        labels = {"teacher": "Teacher (blank means all teachers)"}
        widgets = {key: forms.DateInput(attrs={"type": "date"}) for key in ["first_date", "last_date"]}

    def clean_last_date(self):
        value = self.cleaned_data["last_date"]
        if value == date.max:
            raise forms.ValidationError("Choose an earlier last date.")
        return value


class HouseholdForm(forms.ModelForm):
    class Meta:
        model = LessonHousehold
        fields = ["name", "email"]


class StudentForm(forms.ModelForm):
    class Meta:
        model = LessonStudent
        fields = ["household", "name"]


SETUP_FORMS = {"services": ServiceForm, "teachers": TeacherForm, "availability": AvailabilityForm,
               "closures": ClosureForm, "households": HouseholdForm, "students": StudentForm}


class ServiceTeacherSelect(forms.Select):
    """Expose existing assignments to the picker without extra per-teacher queries."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value and hasattr(value, "instance"):
            assigned = list(value.instance.services.all())
            ids = {service.pk for service in assigned}
            programs = {service.program_id for service in assigned if service.program_id}
            ids.update(pk for pk, program in getattr(self, 'program_services', ()) if program in programs)
            option["attrs"]["data-services"] = " ".join(str(pk) for pk in sorted(ids))
        return option


class SeriesForm(forms.Form):
    date_errors_on_fields = False
    student = forms.ModelChoiceField(queryset=LessonStudent.objects.none())
    service = forms.ModelChoiceField(queryset=LessonService.objects.none(),
        widget=forms.Select(attrs={"data-lesson-service": ""}))
    teacher = forms.ModelChoiceField(queryset=LessonTeacher.objects.none(),
        widget=ServiceTeacherSelect(attrs={"data-service-teacher": ""}))
    location = forms.ModelChoiceField(queryset=Location.objects.none())
    room = forms.ModelChoiceField(queryset=Room.objects.none(), required=False, label="Room (optional)")
    first_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    last_date = forms.DateField(label="Last date (inclusive)", widget=forms.DateInput(attrs={"type": "date"}))
    start_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}))
    duration_minutes = forms.IntegerField(min_value=10, max_value=180, initial=60, label="Duration (minutes)")
    interval_weeks = forms.TypedChoiceField(label="Repeats", choices=[(1, "Every week"), (2, "Every two weeks")], coerce=int)

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        from .terminology import label_teacher_field
        label_teacher_field(self, profile.school)
        self.fields["student"].queryset = LessonStudent.objects.filter(household__profile=profile).select_related("household")
        self.fields["service"].queryset = LessonService.objects.filter(profile=profile, is_active=True)
        self.fields["teacher"].queryset = LessonTeacher.objects.filter(profile=profile, is_active=True).prefetch_related("services")
        from .teacher_formats import eligible_teachers
        self.fields['teacher'].queryset = eligible_teachers(self.fields['teacher'].queryset, profile, 'private')
        self.fields["location"].queryset = Location.objects.filter(profile=profile)
        self.fields["room"].queryset = Room.objects.filter(location__profile=profile).select_related("location")
        from .program_catalog import enabled, configure_choice
        configure_choice(self.fields["service"], profile)
        from .program_catalog import configure_teacher_choices
        configure_teacher_choices(self, profile)
        from .room_policy import configure_rooms
        configure_rooms(self, profile)
        if not enabled(profile):
            self.fields.pop("duration_minutes")

        from .school_navigation import school_policy
        navigation = school_policy(profile.school)["navigation"]
        if navigation["simplified"]:
            self.fields["service"].label = "Program" if enabled(profile) else "Lesson type"
            for name in ("service", "teacher", "location", "room"):
                options = list(self.fields[name].queryset[:2])
                if len(options) == 1:
                    self.initial.setdefault(name, options[0].pk)
                    if name == "location" and navigation["single_location"]:
                        self.fields[name].widget = forms.HiddenInput()

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        first, last = data["first_date"], data["last_date"]
        today = timezone.localdate(timezone=ZoneInfo(data["location"].timezone_name))
        date_errors = []
        if first < today:
            date_errors.append(("first_date", f"Start date is in the past. Choose {today:%b %d, %Y} or later."))
        if last < first:
            date_errors.append(("last_date", "End date must be on or after the start date."))
        if last > today + timedelta(days=180):
            date_errors.append(("last_date", f"End date must be on or before {today + timedelta(days=180):%b %d, %Y} (180 days from today)."))
        if date_errors and self.date_errors_on_fields:
            for field, message in date_errors:
                self.add_error(field, message)
            return data
        if date_errors:
            raise forms.ValidationError("Choose a future schedule ending within 180 days. The last date must not precede the first.")
        if data["room"] and data["room"].location_id != data["location"].pk:
            raise forms.ValidationError("Choose a room at the selected location.")
        from .program_catalog import teacher_offers
        if not teacher_offers(data["teacher"], data["service"]):
            from .terminology import staff_message
            self.add_error("teacher", staff_message(self.profile.school, "Choose a teacher who offers this lesson type."))
        return data


class CancelLessonForm(forms.Form):
    scope = forms.ChoiceField(choices=[("one", "Only this lesson"), ("future", "This and future lessons")])
    origin = forms.ChoiceField(label="Requested by", choices=[("family", "Family"), ("studio", "Studio")])
    reason = forms.CharField(max_length=200)

    def __init__(self, *args, occurrence=None, **kwargs):
        super().__init__(*args, **kwargs)
        if occurrence is not None:
            from .lesson_change_forms import single_lesson_changes
            if single_lesson_changes(occurrence.series.profile):
                self.fields["scope"].choices = [("one", "Only this lesson")]
                self.fields["scope"].widget = forms.HiddenInput()
                self.fields["scope"].initial = "one"
                snapshot = occurrence.series.snapshot
                if ("booking_offer" in snapshot and not snapshot.get("makeup_eligible", False)
                        and not hasattr(occurrence, "redeemed_credit")):
                    self.fields["origin"].widget = forms.HiddenInput()
                    self.fields["origin"].initial = "family"
