"""Shared staff session inputs; legacy lesson forms retain their existing rules."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import WEEKLY, rrule
from django import forms
from django.db.models import Q
from django.utils import timezone
from core.models import Submission

from .lesson_forms import SeriesForm
from .lesson_models import LessonTeacher
from .room_policy import validate_room
from .session_students import enrolled_students
from .teacher_formats import eligible_teachers


def calendar_start_initial(request, initial):
    """A calendar click prefills inputs only; the form still validates on save."""
    if request.method != "GET" or request.GET.get("mode"):
        return
    try:
        start = datetime.strptime(request.GET.get("start", ""), "%Y-%m-%dT%H:%M")
    except ValueError:
        return
    initial.update(first_date=start.date(), last_date=start.date(), start_time=start.time())


class SessionEditorForm(SeriesForm):
    date_errors_on_fields = True
    enrollment = forms.ModelChoiceField(queryset=Submission.objects.none(), required=False, widget=forms.HiddenInput)
    repeats = forms.ChoiceField(choices=[("once", "Does not repeat"), ("weekly", "Weekly"),
        ("biweekly", "Every two weeks")])
    weekdays = forms.TypedMultipleChoiceField(required=False, coerce=int,
        choices=list(enumerate(["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"])),
        widget=forms.CheckboxSelectMultiple)
    revision = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, profile, session_format, occurrence=None, **kwargs):
        self.profile, self.session_format, self.occurrence = profile, session_format, occurrence
        kwargs.setdefault("auto_id", "session_%s")
        if args and args[0] is not None:
            data = args[0].copy()
            if data.get("repeats") == "biweekly":
                data["interval_weeks"] = "2"
            elif data.get("repeats") == "weekly" and not data.get("interval_weeks"):
                data["interval_weeks"] = "1"
            if data.get("repeats") == "once" or occurrence:
                data["last_date"] = data.get("first_date", "")
                data["interval_weeks"] = "1"
            args = (data, *args[1:])
        super().__init__(*args, profile=profile, **kwargs)
        if not self.is_bound and not occurrence and not self.initial.get("service"):
            self.initial["service"] = self.fields["service"].queryset.values_list("pk", flat=True).first()
        if occurrence:
            from .lesson_models import LessonService
            self.fields["service"].queryset = LessonService.objects.filter(
                Q(pk__in=self.fields["service"].queryset.values("pk")) | Q(pk=occurrence.series.service_id),
                profile=profile).select_related("program")
        self.fields["student"].required = False
        self.fields["student"].widget = forms.HiddenInput()
        self.fields["teacher"].widget = forms.Select()
        self.fields["room"].widget = forms.Select()
        self.fields["room"].widget.choices = self.fields["room"].choices
        self.fields["teacher"].queryset = eligible_teachers(
            LessonTeacher.objects.filter(profile=profile, is_active=True).prefetch_related("services"),
            profile, session_format)
        service_id = self.data.get("service") if self.is_bound else self.initial.get("service")
        service = self.fields["service"].queryset.filter(pk=service_id).first() if str(service_id).isdigit() else None
        self.fields["enrollment"].queryset = Submission.objects.filter(
            school_id=profile.school_id, program_id=service.program_id, status="Enrolled"
        ) if service and service.program_id else Submission.objects.none()
        self.fields["student"].queryset = enrolled_students(profile, service.program) if service and service.program_id else self.fields["student"].queryset.none()
        if service:
            self.fields["teacher"].queryset = self.fields["teacher"].queryset.filter(services=service)
        if occurrence and occurrence.assigned_student_id and service and service.pk == occurrence.series.service_id:
            # Keep an existing assignment even when enrollment has since ended.
            from .lesson_models import LessonStudent
            self.fields["student"].queryset = LessonStudent.objects.filter(
                Q(pk__in=self.fields["student"].queryset.values("pk")) | Q(pk=occurrence.assigned_student_id),
                household__profile=profile).select_related("household")
        self.fields["room"].label = "Room"
        self.fields["service"].widget = forms.RadioSelect()
        self.fields["service"].empty_label = None
        self.fields["service"].widget.choices = self.fields["service"].choices
        # Reuse the standard time and integer widgets used by recurring sessions.
        # Keep seconds on existing precise values instead of silently rounding them.
        time_format = "%H:%M"
        current_time = self.data.get("start_time") if self.is_bound else self.initial.get("start_time")
        if current_time:
            try:
                parsed = self.fields["start_time"].clean(current_time)
                if parsed.second:
                    time_format = "%H:%M:%S"
            except forms.ValidationError:
                pass
        self.fields["start_time"].widget = forms.TimeInput(format=time_format,
            attrs={"type": "time", "step": 1 if time_format.endswith("%S") else 60})
        self.initial.setdefault("repeats", "once")
        self.initial.setdefault("interval_weeks", 1)
        self.initial.setdefault("duration_minutes", 30 if session_format == "trial" else 60)
        self.date_limits = self.get_date_limits()
        for name in ("first_date", "last_date"):
            self.fields[name].widget.attrs.update(min=self.date_limits.get("today", ""),
                max=self.date_limits.get("latest", ""))
        first = self.data.get("first_date") if self.is_bound else self.initial.get("first_date")
        try:
            first = self.fields["first_date"].clean(first)
            if first and self.date_limits:
                self.fields["last_date"].widget.attrs["min"] = max(first.isoformat(), self.date_limits["today"])
        except forms.ValidationError:
            pass

    def get_date_limits(self):
        raw = self.data.get("location") if self.is_bound else self.initial.get("location")
        locations = self.fields["location"].queryset
        location = locations.filter(pk=raw).first() if str(raw).isdigit() else None
        if not location and locations.count() == 1:
            location = locations.first()
        if not location:
            return {}
        today = timezone.localdate(timezone=ZoneInfo(location.timezone_name))
        return {"today": today.isoformat(), "latest": (today + timedelta(days=180)).isoformat()}

    def clean_first_date(self):
        value = self.cleaned_data["first_date"]
        if self.date_limits and value.isoformat() < self.date_limits["today"]:
            raise forms.ValidationError("Can't start in the past.", code="past_date")
        if self.date_limits and value.isoformat() > self.date_limits["latest"]:
            raise forms.ValidationError("Choose a date within 180 days from today.", code="date_horizon")
        return value

    def clean_last_date(self):
        value = self.cleaned_data["last_date"]
        if self.cleaned_data.get("first_date") and value < self.cleaned_data["first_date"]:
            raise forms.ValidationError("End date must be on or after the start date.")
        if self.date_limits and value.isoformat() > self.date_limits["latest"]:
            raise forms.ValidationError("Choose an end date within 180 days from today.")
        return value

    def clean_start_time(self):
        value = self.cleaned_data["start_time"]
        location, first = self.cleaned_data.get("location"), self.cleaned_data.get("first_date")
        if location and first and datetime.combine(first, value, ZoneInfo(location.timezone_name)) <= timezone.now():
            raise forms.ValidationError("Choose a time in the future.", code="past_time")
        return value

    def validation_payload(self):
        return {"errors": self.errors.get_json_data(), "date_limits": self.date_limits}

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        try:
            validate_room(self.profile, data.get("room"), data["service"], 1)
        except forms.ValidationError as exc:
            self.add_error("room", exc)
        if data.get("enrollment"):
            from .session_students import linked_student
            student = linked_student(self.profile, data["enrollment"])
            if data.get("student") and (not student or student.pk != data["student"].pk):
                self.add_error("student", "Choose one student.")
            data["student"] = student
        if self.occurrence and data["repeats"] != "once":
            raise forms.ValidationError("Edit only this session. Create a new series for repeating sessions.")
        if data["repeats"] != "once" and not data["weekdays"]:
            self.add_error("weekdays", "Select at least one weekday.")
        if self.session_format == "trial" and data["repeats"] != "once" and (data.get("student") or data.get("enrollment")):
            self.add_error("student", "Create open trial sessions, then assign a student to each date separately.")
        return data

    def dates(self):
        data = self.cleaned_data
        start = datetime.combine(data["first_date"], data["start_time"])
        if data["repeats"] == "once":
            return [start]
        return list(rrule(WEEKLY, dtstart=start, until=datetime.combine(data["last_date"], datetime.max.time()),
            interval=data["interval_weeks"], byweekday=data["weekdays"], wkst=0))
