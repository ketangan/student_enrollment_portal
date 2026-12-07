"""Program identity shared by opt-in enrollment and scheduling workflows."""
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import SchoolProgram
from .lesson_models import LessonService


def enabled(profile):
    return profile.school.unified_program_catalog


def services(profile, *, active=True):
    qs = LessonService.objects.filter(profile=profile).select_related("program")
    if active:
        qs = qs.filter(is_active=True)
    if enabled(profile):
        qs = qs.filter(program__school=profile.school, program__is_deleted=False)
        if active:
            qs = qs.filter(program__is_active=True)
    return qs


def name(service):
    return service.program.name if service.program_id else service.name


def validate_service(profile, service):
    if enabled(profile) and not services(profile).filter(pk=service.pk).exists():
        raise ValidationError("Choose an active program available for scheduling.")


def configure_choice(field, profile):
    if enabled(profile):
        field.queryset = services(profile)
        field.label = "Program"
        field.label_from_instance = name
        field.widget.attrs["data-choice-label"] = "program"


@transaction.atomic
def adapter(profile, program):
    """Keep legacy scheduling references behind the single editable catalog."""
    from .models import SchedulingProfile
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    if program.school_id != profile.school_id or program.is_deleted or not program.is_active:
        raise ValidationError("Choose an active program in this school.")
    matches = list(LessonService.objects.filter(profile=profile, program=program)[:2])
    if len(matches) > 1:
        raise ValidationError("This program has conflicting scheduling references. Review its mapping first.")
    existing = matches[0] if matches else None
    if existing:
        return existing
    return LessonService.objects.create(profile=profile, program=program,
        name=f"program:{program.pk}", subject=program.code[:80], duration_minutes=60)


def teacher_programs(form, profile):
    if not enabled(profile):
        return
    form.fields.pop("services", None)
    form.fields["programs"] = forms.ModelMultipleChoiceField(
        queryset=SchoolProgram.objects.filter(school=profile.school, is_active=True, is_deleted=False),
        widget=forms.CheckboxSelectMultiple(), label="Programs")
    form.fields["programs"].label_from_instance = lambda program: program.name
    if form.instance.pk:
        form.initial["programs"] = list(form.instance.services.exclude(program=None).values_list("program_id", flat=True))
