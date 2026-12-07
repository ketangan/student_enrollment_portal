"""Program identity shared by opt-in enrollment and scheduling workflows."""
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Min, Q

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
        field.queryset = choices(profile)
        field.label = "Program"
        field.label_from_instance = name
        field.widget.attrs["data-choice-label"] = "program"


def choices(profile, current=None):
    """One UI choice per program; retain an edited record's compatibility reference."""
    qs = services(profile)
    if not enabled(profile):
        return qs
    ids = qs.order_by().values('program_id').annotate(pk=Min('pk')).values('pk')
    result = qs.filter(pk__in=ids)
    if current and current.profile_id == profile.pk:
        result = services(profile, active=False).filter(
            Q(pk__in=result.exclude(program_id=current.program_id).values('pk')) | Q(pk=current.pk))
    return result


def teacher_services(profile, service):
    """Compatibility IDs share eligibility only in the activated program catalog."""
    qs = LessonService.objects.filter(profile=profile)
    if enabled(profile) and service.program_id:
        return qs.filter(program_id=service.program_id)
    return qs.filter(pk=service.pk)


def teachers_for(queryset, profile, service):
    return queryset.filter(profile=profile, services__in=teacher_services(profile, service)).distinct()


def teacher_offers(teacher, service):
    if teacher.profile_id != service.profile_id:
        return False
    return teacher.services.filter(pk__in=teacher_services(teacher.profile, service)).exists()


def teacher_assignment_filter(profile):
    if enabled(profile):
        return {'teacher__services__program_id': F('service__program_id')}
    return {'teacher__services': F('service_id')}


def configure_teacher_choices(form, profile):
    if enabled(profile) and 'teacher' in form.fields:
        # QuerySets cache iteration: fetch once when rendered, never for an unused
        # widget during availability validation, and leave the shared JS intact.
        form.fields['teacher'].widget.program_services = services(profile, active=False).values_list('pk', 'program_id')


@transaction.atomic
def adapter(profile, program):
    """Keep legacy scheduling references behind the single editable catalog."""
    from .models import SchedulingProfile
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    if program.school_id != profile.school_id or program.is_deleted or not program.is_active:
        raise ValidationError("Choose an active program in this school.")
    # The oldest mapped reference is only an internal ID; format/duration live on
    # the session. Other references remain intact for existing history and offers.
    # Prefer an active reference, but never recreate or reactivate retired ones
    # merely because an instructor's program assignments are being saved.
    existing = LessonService.objects.filter(profile=profile, program=program).order_by('-is_active', 'pk').first()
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
        form.initial["programs"] = sorted(set(form.instance.services.exclude(program=None).values_list("program_id", flat=True)))
