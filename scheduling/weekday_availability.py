"""Multi-weekday staff editor over the existing availability records and writer."""
from django import forms
from django.db import transaction

from .editing import protect_edit
from .lesson_models import LessonAvailability
from .lessons import lesson_access
from .teacher_availability import FutureAvailabilityForm, availability_form, _save_availability_form


class BoundedAvailabilityForm(FutureAvailabilityForm):
    class Meta(FutureAvailabilityForm.Meta):
        fields = [*FutureAvailabilityForm.Meta.fields, 'effective_until']
        widgets = {**FutureAvailabilityForm.Meta.widgets,
                   'effective_until': forms.DateInput(attrs={'type': 'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['effective_until'].required = True
        self.fields['effective_until'].label = 'Ends on'
        self.fields['effective_date'].label = 'Starts on'
        self.fields.pop('retire', None)

    def clean(self):
        data = super().clean()
        if data.get('effective_date') and data.get('effective_until'):
            if data['effective_until'] < data['effective_date']:
                self.add_error('effective_until', 'End date must be on or after the start date.')
        return data


class WeekdayAvailabilityForm(BoundedAvailabilityForm):
    weekdays = forms.TypedMultipleChoiceField(label='Weekly hours', coerce=int,
        choices=LessonAvailability._meta.get_field('weekday').choices,
        widget=forms.CheckboxSelectMultiple())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key in ('weekday', 'start_time', 'end_time'):
            self.fields.pop(key)
        if self.instance.pk:
            self.initial['weekdays'] = [self.instance.weekday]
            self.fields['weekdays'].disabled = True
        self.hour_rows = []
        for day, label in self.fields['weekdays'].choices:
            for edge in ('start', 'end'):
                name = f'{edge}_{day}'
                initial = getattr(self.instance, f'{edge}_time') if self.instance.pk and self.instance.weekday == day else None
                self.fields[name] = forms.TimeField(required=False, label=f'{label} {edge}',
                    initial=initial, widget=forms.TimeInput(attrs={'type': 'time'}))
            self.hour_rows.append({'day': day, 'label': label, 'start': self[f'start_{day}'], 'end': self[f'end_{day}']})

    def clean(self):
        data = super().clean()
        for day in data.get('weekdays', []):
            start, end = data.get(f'start_{day}'), data.get(f'end_{day}')
            for edge in ('start', 'end'):
                if not data.get(f'{edge}_{day}'):
                    self.add_error(f'{edge}_{day}', 'Enter a time for this day.')
            if start and end and end <= start:
                self.add_error(f'end_{day}', 'End time must be after start time.')
        return data


def weekday_form(profile, data=None, pk=None):
    existing = availability_form(profile, pk=pk)
    form = WeekdayAvailabilityForm(data, instance=existing.instance, profile=profile)
    return protect_edit(form, profile)


@transaction.atomic
def save_weekdays(user, slug, data, pk=None):
    profile, _ = lesson_access(user, slug, 'setup.edit', locked=True)
    form = weekday_form(profile, data, pk)
    if not form.is_valid():
        return form
    clean = form.cleaned_data
    # All weekdays succeed or none do. Each window uses the existing writer,
    # including history splitting, overlap checks and protection of booked lessons.
    for day in clean['weekdays']:
        values = {'teacher': clean['teacher'].pk, 'location': clean['location'].pk,
                  'weekday': day, 'start_time': clean[f'start_{day}'], 'end_time': clean[f'end_{day}'],
                  'effective_date': clean['effective_date'], 'effective_until': clean['effective_until'],
                  'edit_revision': clean.get('edit_revision', '')}
        single = availability_form(profile, pk=pk)
        candidate = BoundedAvailabilityForm(values, instance=single.instance, profile=profile)
        protect_edit(candidate, profile)
        _save_availability_form(user, profile, candidate, pk)
        if candidate.errors:
            for errors in candidate.errors.values():
                for error in errors:
                    form.add_error(None, error)
            transaction.set_rollback(True)
            return form
    return form
