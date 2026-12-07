"""Opt-in teacher eligibility; existing schedules are not rewritten."""
from django.core.exceptions import ValidationError
from django.db.models import Q

CHOICES = [('private', 'Private'), ('trial', 'Trial'), ('group', 'Group')]


def eligible_teachers(queryset, profile, kind, *, current_id=None):
    if profile.school.unified_program_catalog:
        predicate = Q(**{f'allows_{kind}': True})
        if current_id:
            predicate |= Q(pk=current_id)
        return queryset.filter(predicate)
    return queryset


def validate_format(profile, teacher, kind):
    if profile.school.unified_program_catalog and not getattr(teacher, f'allows_{kind}'):
        from .terminology import staff_message
        raise ValidationError(staff_message(profile.school, f'Choose a teacher who offers the {dict(CHOICES)[kind].lower()} format.'))


def series_format(series):
    if series.session_format:
        return series.session_format
    from .appointments import source_booking
    return 'trial' if source_booking(series) else 'private'
