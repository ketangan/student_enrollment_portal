"""Adapt the compact teacher page to the existing history-preserving hours writer."""
import hashlib
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

from django import forms
from django.core.serializers.json import DjangoJSONEncoder
from django.http import Http404
from django.utils import timezone

from .editing import EditRevisionField, protect_edit
from .lesson_models import LessonAvailability
from .teacher_availability import FutureAvailabilityForm, _save_availability_form


class EditedAvailabilityForm(FutureAvailabilityForm):
    class Meta(FutureAvailabilityForm.Meta):
        fields = [*FutureAvailabilityForm.Meta.fields, 'effective_until']


def prepare_hours(teacher, hours, profile, period):
    windows = list(teacher.instance.availability.filter(
        location__in=hours.fields['location'].queryset).select_related('location').order_by(
            'location_id', 'effective_from', 'effective_until', 'weekday', 'start_time', 'pk'))
    groups = []
    for window in windows:
        tomorrow = timezone.localdate(timezone=ZoneInfo(window.location.timezone_name)) + timedelta(days=1)
        if window.effective_until and window.effective_until < tomorrow:
            continue
        key = (window.location_id, window.effective_from, window.effective_until)
        # Separate periods and split shifts must never be flattened into one row.
        group = next((g for g in groups if g['key'] == key and
                      window.weekday not in {w.weekday for w in g['windows']}), None)
        if group is None:
            group = {'id': str(window.pk), 'key': key, 'windows': [],
                     'label': f'{window.location.name} · {window.effective_from or "Current"} - {window.effective_until or "No end date"}'}
            groups.append(group)
        group['windows'].append(window)
    for group in groups:
        if sum(other['key'] == group['key'] for other in groups) > 1:
            first = group['windows'][0]
            group['label'] += f' · {first.get_weekday_display()} {first.start_time:%H:%M}-{first.end_time:%H:%M}'
    selected = next((g for g in groups if g['id'] == str(period)), None) if period else next(iter(groups), None)
    if period and selected is None:
        raise Http404
    hours.periods = groups
    hours.period = selected['id'] if selected else ''
    hours.windows = selected['windows'] if selected else []
    state = [{field.attname: field.value_from_object(w) for field in w._meta.concrete_fields} for w in windows]
    digest = hashlib.sha256(json.dumps(state, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()
    teacher.fields['availability_revision'] = EditRevisionField({
        'teacher': teacher.instance.pk, 'profile': profile.pk, 'period': hours.period, 'state': digest})
    hours.fields['weekdays'].required = False
    hours.fields['effective_until'].required = False
    hours.fields['effective_until'].label = 'Ends on (optional)'
    hours.fields['effective_date'].label = 'Changes apply from'
    if selected:
        first = hours.windows[0]
        tomorrow = timezone.localdate(timezone=ZoneInfo(first.location.timezone_name)) + timedelta(days=1)
        hours.initial.update(location=first.location_id, weekdays=[w.weekday for w in hours.windows],
            effective_date=max(tomorrow, first.effective_from or tomorrow), effective_until=first.effective_until)
        hours.fields['location'].disabled = True
        hours.fields['location'].widget = forms.HiddenInput()
        for window in hours.windows:
            hours.initial[f'start_{window.weekday}'] = window.start_time
            hours.initial[f'end_{window.weekday}'] = window.end_time


def save_hours(user, profile, teacher, hours):
    clean = hours.cleaned_data
    originals = {window.weekday: window for window in hours.windows}
    chosen = set(clean['weekdays'])
    for day in sorted(chosen | originals.keys()):
        original = originals.get(day)
        retire = day not in chosen
        if original and not retire and (original.start_time, original.end_time, original.effective_until) == (
                clean[f'start_{day}'], clean[f'end_{day}'], clean['effective_until']):
            continue
        values = {'teacher': teacher.pk, 'location': clean['location'].pk, 'weekday': day,
                  'start_time': original.start_time if retire else clean[f'start_{day}'],
                  'end_time': original.end_time if retire else clean[f'end_{day}'],
                  'effective_date': clean['effective_date'], 'effective_until': clean['effective_until'],
                  'retire': retire}
        instance = original or LessonAvailability(teacher=teacher, location=clean['location'])
        candidate = EditedAvailabilityForm(values, instance=instance, profile=profile, teacher=teacher)
        protect_edit(candidate, profile)
        if original:
            values['edit_revision'] = candidate.fields['edit_revision'].initial
        _save_availability_form(user, profile, candidate, original.pk if original else None)
        if candidate.errors:
            for errors in candidate.errors.values():
                for error in errors:
                    hours.add_error(None, error)
            return
