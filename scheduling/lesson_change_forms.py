from django import forms

from .lesson_models import LessonOccurrence, LessonTeacher
from .models import Location, Room


def single_lesson_changes(profile):
    from .school_navigation import workflow_policy
    return workflow_policy(profile.school)["lesson_changes"] == "single"


def validate_change_scope(profile, scope):
    if single_lesson_changes(profile) and scope != "one":
        raise forms.ValidationError("Change only the selected lesson in this workspace.")


class RescheduleForm(forms.Form):
    scope = forms.ChoiceField(choices=[("one", "Only this lesson"), ("future", "This and later scheduled lessons")])
    first_date = forms.DateField(label="New date for this lesson", widget=forms.DateInput(attrs={"type": "date"}))
    start_time = forms.TimeField(label="New start time", widget=forms.TimeInput(attrs={"type": "time"}))
    teacher = forms.ModelChoiceField(queryset=LessonTeacher.objects.none())
    location = forms.ModelChoiceField(queryset=Location.objects.none())
    room = forms.ModelChoiceField(queryset=Room.objects.none(), required=False, label="Room (optional)")
    reason = forms.CharField(max_length=200)

    def __init__(self, *args, occurrence, **kwargs):
        super().__init__(*args, **kwargs)
        self.occurrence = occurrence
        profile = occurrence.series.profile
        from .terminology import label_teacher_field
        label_teacher_field(self, profile.school)
        from .school_navigation import workflow_policy
        if not workflow_policy(profile.school)["reschedule_reason_required"]:
            self.fields["reason"].required = False
            self.fields["reason"].label = "Note (optional)"
        if single_lesson_changes(profile):
            self.fields["scope"].choices = [("one", "Only this lesson")]
            self.fields["scope"].widget = forms.HiddenInput()
            self.fields["scope"].initial = "one"
        self.fields["teacher"].queryset = LessonTeacher.objects.filter(profile=profile, is_active=True)
        if profile.school.unified_program_catalog:
            from .program_catalog import teachers_for
            from .teacher_formats import eligible_teachers, series_format
            self.fields['teacher'].queryset = eligible_teachers(
                teachers_for(self.fields['teacher'].queryset, profile, occurrence.series.service), profile,
                series_format(occurrence.series), current_id=occurrence.series.teacher_id)
        self.fields["location"].queryset = Location.objects.filter(profile=profile)
        self.fields["room"].queryset = Room.objects.filter(location__profile=profile).select_related("location")
        from .room_policy import policy
        if policy(profile):
            from django.db.models import Q
            self.fields['room'].queryset = self.fields['room'].queryset.filter(is_active=True).filter(
                Q(programs=occurrence.series.service.program) | Q(programs__isnull=True)).distinct()

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data["room"] and data["room"].location_id != data["location"].pk:
            raise forms.ValidationError("Choose a room at the selected location.")
        from .program_catalog import teacher_offers
        if not teacher_offers(data["teacher"], self.occurrence.series.service):
            from .terminology import staff_message
            raise forms.ValidationError(staff_message(self.occurrence.series.profile.school, "This teacher is not assigned to the lesson service."))
        return data


class AttendanceForm(forms.Form):
    attendance = forms.ChoiceField(choices=LessonOccurrence.ATTENDANCE_CHOICES)
    reason = forms.CharField(max_length=200)
    revision = forms.CharField(widget=forms.HiddenInput)
