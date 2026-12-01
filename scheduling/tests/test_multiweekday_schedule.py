from datetime import date, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from django.core.exceptions import ValidationError

from scheduling import workshop_schedule
from scheduling.models import Session
from scheduling.setup import save_setup
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_session_changes import notifications, HEADER
from scheduling.tests.test_workshop_schedule import daytime, data_for
from scheduling.tests.test_workshop_initial_schedule import workshop_data

pytestmark = pytest.mark.django_db


def values_for(s):
    values = data_for(s, 'create')
    # A full fortnight exercises both days independent of the runner's weekday.
    values.update(mode='repeat', visibility='published',
        last_date=values['first_date'] + timedelta(days=13),
        weekdays=[values['weekday'], (values['weekday'] + 2) % 7],
        creation_token=workshop_schedule.creation_token(s.user, s.offering))
    return values


def test_multiweekday_creation_shared_series_and_retry(notifications):
    s = notifications
    values = values_for(s)
    endpoint = url(s, 'session_new', offering_pk=s.offering.pk)
    for _ in range(2):
        response = s.client.post(endpoint, values, **HEADER)
        assert response.status_code == 200, response.content.decode()
        assert response.json()['saved']
    sessions = list(s.offering.sessions.exclude(pk=s.session.pk))
    assert len(sessions) == 4
    assert len({item.series_id for item in sessions}) == 1
    assert sessions[0].series_id
    assert {timezone.localtime(item.starts_at, ZoneInfo(s.location.timezone_name)).weekday()
        for item in sessions} == set(values['weekdays'])
    assert all(item.capacity == values['capacity'] for item in sessions)


def test_each_weekday_uses_its_own_time(notifications):
    s = notifications
    values = values_for(s)
    times = {day: time(9 + index * 5) for index, day in enumerate(values['weekdays'])}
    values.update({f'weekday_time_{day}': value for day, value in times.items()})
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert form.is_valid(), form.errors
    for item in workshop_schedule.creation_plan(s.offering, form.cleaned_data):
        local = timezone.localtime(item.starts_at, ZoneInfo(s.location.timezone_name))
        assert local.time() == times[local.weekday()]


def test_selected_weekday_requires_time(notifications):
    s = notifications
    values = values_for(s)
    name = f"weekday_time_{values['weekdays'][0]}"
    values[name] = ''
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert not form.is_valid()
    assert name in form.errors


def test_shared_time_applies_to_every_selected_day(notifications):
    s = notifications
    values = values_for(s)
    values['repeat_date'] = values.pop('first_date')
    values['starts_at'] = ''
    values['shared_start_time'] = '15:00'
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert form.is_valid(), form.errors
    assert {value.strftime('%H:%M') for value in form.cleaned_data['weekday_times'].values()} == {'15:00'}
    values['shared_start_time'] = ''
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert not form.is_valid()
    assert 'shared_start_time' in form.errors
    assert workshop_schedule.NewSessionForm(offering=s.offering, action='create').initial['capacity'] == 1


def test_date_only_repeat_form_creates_all_weekday_times(notifications):
    s = notifications
    values = values_for(s)
    values['repeat_date'] = values.pop('first_date')
    values.pop('start_time')
    values['starts_at'] = ''
    values.update({f'weekday_time_{day}': '15:00' for day in values['weekdays']})
    response = s.client.post(url(s, 'session_new', offering_pk=s.offering.pk), values, **HEADER)
    assert response.status_code == 200, response.content.decode()
    assert response.json()['saved']
    assert s.offering.sessions.count() == 5


def test_date_only_repeat_requires_each_selected_time(notifications):
    s = notifications
    values = values_for(s)
    values['repeat_date'] = values.pop('first_date')
    values['starts_at'] = ''
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert not form.is_valid()
    assert all(f'weekday_time_{day}' in form.errors for day in values['weekdays'])


def test_mixed_time_series_edit_and_single_detachment(notifications):
    s = notifications
    values = values_for(s)
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert form.is_valid(), form.errors
    sessions = workshop_schedule.creation_plan(s.offering, form.cleaned_data)
    for item in sessions:
        item.save()
    seed = sessions[0]
    times = {day: time(8 + index * 5) for index, day in enumerate(values['weekdays'])}
    data = {'scope': 'following', 'start_time': '10:00', 'duration_minutes': 30,
        'capacity': 10, 'notify_customers': '0',
        **{f'weekday_time_{day}': value for day, value in times.items()}}
    form, rows, saved = workshop_schedule.save(s.user, s.school.slug, s.offering.pk, 'edit', data, seed=seed)
    assert form.is_valid(), form.errors
    assert not saved and len(rows) == 4
    assert not any(row.get('conflicts') for row in rows)
    data['preview_token'] = form['preview_token'].value()
    _, _, saved = workshop_schedule.save(s.user, s.school.slug, s.offering.pk, 'edit', data, seed=seed)
    assert saved
    for item in sessions:
        item.refresh_from_db()
        local = timezone.localtime(item.starts_at, ZoneInfo(s.location.timezone_name))
        assert local.time() == times[local.weekday()]
    data.update(scope='one', start_time='16:00', preview_token='')
    form, rows, _ = workshop_schedule.save(s.user, s.school.slug, s.offering.pk, 'edit', data, seed=seed)
    assert len(rows) == 1
    data['preview_token'] = form['preview_token'].value()
    _, _, saved = workshop_schedule.save(s.user, s.school.slug, s.offering.pk, 'edit', data, seed=seed)
    assert saved
    seed.refresh_from_db()
    assert seed.series_id is None


@pytest.mark.parametrize('days', [[], [7], ['bad']])
def test_invalid_days_do_not_create_sessions(notifications, days):
    s = notifications
    response = s.client.post(url(s, 'session_new', offering_pk=s.offering.pk),
        {**values_for(s), 'weekdays': days}, **HEADER)
    assert response.status_code == 400
    assert 'weekdays' in response.context['form'].errors
    assert s.offering.sessions.count() == 1


def test_multiweekday_conflict_is_atomic(notifications):
    s = notifications
    values = values_for(s)
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert form.is_valid(), form.errors
    plan = workshop_schedule.creation_plan(s.offering, form.cleaned_data)
    plan[-1].save()
    response = s.client.post(url(s, 'session_new', offering_pk=s.offering.pk), values, **HEADER)
    assert response.status_code == 400
    assert s.offering.sessions.count() == 2


def test_initial_workshop_uses_same_multiweekday_plan(notifications):
    s = notifications
    values = workshop_data(s)
    source = values_for(s)
    values.update({'schedule-weekdays': source['weekdays'], 'schedule-last_date': source['last_date']})
    form = save_setup(s.user, s.school.slug, 'workshops', values)
    assert form.is_valid(), (form.errors, form.schedule_form.errors)
    assert form.instance.sessions.count() == 4


def test_every_other_week_respects_calendar_week_and_bounds(notifications):
    s = notifications
    values = values_for(s)
    start = values['first_date']
    values.update(interval=2, weekdays=list(range(7)), last_date=start+timedelta(days=20))
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert form.is_valid(), form.errors
    plan = workshop_schedule.creation_plan(s.offering, form.cleaned_data)
    dates = [timezone.localtime(item.starts_at, ZoneInfo(s.location.timezone_name)).date() for item in plan]
    anchor = start - timedelta(days=start.weekday())
    expected = [start+timedelta(days=i) for i in range(21)
        if ((start+timedelta(days=i)-anchor).days // 7) % 2 == 0]
    assert dates == expected


def test_single_session_ignores_repeat_days(notifications):
    s = notifications
    values = {**values_for(s), 'mode': 'once'}
    form = workshop_schedule.NewSessionForm(values, offering=s.offering, action='create')
    assert form.is_valid(), form.errors
    plan = workshop_schedule.creation_plan(s.offering, form.cleaned_data)
    assert len(plan) == 1 and plan[0].series_id is None


def test_editor_renders_days_in_calendar_and_setup(notifications):
    s = notifications
    endpoint = url(s, 'session_new', offering_pk=s.offering.pk)
    for headers in ({}, HEADER):
        response = s.client.get(endpoint, **headers)
        assert response.status_code == 200
        assert response.content.count(b'name="weekdays"') == 7
        assert b'session-weekdays' in response.content


def test_adjacent_days_cannot_overlap_across_daylight_saving(notifications):
    s = notifications
    s.location.timezone_name = 'America/Los_Angeles'
    s.location.save()
    s.offering.refresh_from_db()
    values = {**values_for(s), 'first_date': date(2027, 3, 13),
        'last_date': date(2027, 3, 14), 'weekdays': [5, 6], 'start_time': time(10),
        'duration_minutes': 1440, 'room': s.room}
    with pytest.raises(ValidationError, match='overlaps the previous session'):
        workshop_schedule.creation_plan(s.offering, values)
