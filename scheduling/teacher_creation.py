"""Save the compact teacher page through existing tenant-locked writers."""
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404

from .lesson_models import LessonAvailability
from .lessons import audit, lesson_access, setup_form
from .weekday_availability import WeekdayAvailabilityForm, save_weekdays


def creation_forms(profile, data=None, pk=None, period=None):
    if not profile.school.unified_program_catalog:
        raise Http404
    teacher = setup_form(profile, 'teachers', data, pk=pk)
    for name in list(teacher.fields):
        if name not in {'name', 'email', 'programs', 'formats', 'edit_revision'}:
            teacher.fields.pop(name)
    teacher.fields['name'].label = 'Full name'
    if not pk:
        teacher.fields['formats'].initial = []
    teacher.fields['programs'].label = 'Lessons they teach'
    hours = WeekdayAvailabilityForm(data, instance=LessonAvailability(), profile=profile)
    hours.fields.pop('teacher')
    if pk:
        from .teacher_editing import prepare_hours
        prepare_hours(teacher, hours, profile, period)
    for row in hours.hour_rows:
        for edge in ('start', 'end'):
            hours.fields[f'{edge}_{row["day"]}'].widget = forms.TimeInput(
                attrs={'type': 'time', 'step': 'any', 'data-exact-time': edge,
                       'aria-label': f'{row["label"]} exact {edge}'})
    locations = list(hours.fields['location'].queryset[:2])
    if len(locations) == 1:
        hours.fields['location'].disabled = True
        hours.fields['location'].widget = forms.HiddenInput()
        hours.initial['location'] = locations[0].pk
    return teacher, hours


@transaction.atomic
def create_teacher(user, slug, data, pk=None, period=None):
    profile, _ = lesson_access(user, slug, 'setup.edit', locked=True)
    teacher, hours = creation_forms(profile, data, pk, period)
    hours_changed = not pk or hours.has_changed()
    teacher_valid = teacher.is_valid()
    hours_valid = hours.is_valid() if hours_changed else True
    if not teacher_valid or not hours_valid:
        return teacher, hours
    try:
        teacher.instance.full_clean()
    except ValidationError as exc:
        teacher.add_error(None, '; '.join(exc.messages))
        return teacher, hours
    instance = teacher.save()
    if pk:
        from .teacher_editing import save_hours
        if hours_changed:
            save_hours(user, profile, instance, hours)
        if hours.errors:
            transaction.set_rollback(True)
        else:
            audit(user, profile, instance, 'change', {'fields': sorted(teacher.changed_data),
                'weekly_hours_changed': hours_changed})
        return teacher, hours
    values = data.copy()
    values['teacher'] = instance.pk
    values['location'] = hours.cleaned_data['location'].pk
    saved_hours = save_weekdays(user, slug, values)
    if saved_hours.errors:
        hours.add_error(None, ' '.join(error for errors in saved_hours.errors.values() for error in errors))
        transaction.set_rollback(True)
    else:
        audit(user, profile, instance, 'add', {'fields': sorted(teacher.changed_data), 'initial_weekly_hours': True})
    return teacher, hours
