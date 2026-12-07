from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import School
from scheduling.calendar_presentation import calendar_labels
from scheduling.calendar_presentation import calendar_display
from scheduling.models import LessonTeacher, Location, SchedulingProfile, Session
from scheduling.tests.test_inventory import stock, url as booking_url
from scheduling.tests.test_school_calendar import calendar
from scheduling.tests.test_school_workspace import school_workspace, music, session, url


def test_default_labels_preserve_booking_vocabulary(monkeypatch):
    monkeypatch.setattr('scheduling.calendar_presentation.load_school_config', lambda slug: None)
    labels = calendar_labels(SimpleNamespace(slug='generic'))
    assert labels['offerings'] == 'Workshops'
    assert labels['party'] == 'Party'
    assert calendar_display(SimpleNamespace(slug='generic')) == {}


@pytest.mark.parametrize('display', [
    {'start_hour': 18, 'end_hour': 9, 'slot_height': 36},
    {'start_hour': 9, 'end_hour': 25, 'slot_height': 36},
    {'start_hour': True, 'end_hour': 18, 'slot_height': 36},
    {'start_hour': 9, 'end_hour': 18, 'slot_height': 0},
    {'start_hour': 9, 'end_hour': 18, 'slot_height': 36, 'scroll_outside_hours_only': 'true'},
    {'unknown': 1}, [],
])
def test_calendar_display_rejects_invalid_settings(monkeypatch, display):
    monkeypatch.setattr('scheduling.calendar_presentation.load_school_config', lambda slug:
        SimpleNamespace(raw={'scheduling': {'calendar': {'display': display}}}))
    with pytest.raises(ValidationError):
        calendar_display(SimpleNamespace(slug='generic'))


def test_calendar_display_is_scoped_configuration(monkeypatch):
    monkeypatch.setattr('scheduling.calendar_presentation.load_school_config', lambda slug:
        SimpleNamespace(raw={'scheduling': {'calendar': {'display': {
            'start_hour': 9, 'end_hour': 18, 'slot_height': 36}}}}))
    assert calendar_display(SimpleNamespace(slug='generic')) == {
        'slotMinTime': '09:00:00', 'slotMaxTime': '18:00:00', 'slotHeight': 36}


@pytest.mark.parametrize('value', [[], {'unknown': 'x'}, {'labels': []},
    {'labels': {'party': ''}}, {'labels': {'session': True}}, {'labels': {'session': 'x\ny'}},
    {'labels': {'session': 'x' * 61}}, {'labels': {'enabled': 'yes'}}])
def test_calendar_configuration_is_strict(monkeypatch, value):
    monkeypatch.setattr('scheduling.calendar_presentation.load_school_config', lambda slug:
        SimpleNamespace(raw={'scheduling': {'calendar': value}}))
    with pytest.raises(ValidationError):
        calendar_labels(SimpleNamespace(slug='generic'))


def test_calendar_configuration_rejects_invalid_parent(monkeypatch):
    monkeypatch.setattr('scheduling.calendar_presentation.load_school_config', lambda slug:
        SimpleNamespace(raw={'scheduling': None}))
    with pytest.raises(ValidationError):
        calendar_labels(SimpleNamespace(slug='generic'))


@pytest.mark.django_db
def test_plushie_surface_preserves_feature_actions_and_escapes_labels(stock, monkeypatch):
    s = stock
    s.profile.calendar_enabled = True
    s.profile.capabilities = ['workshops']
    s.profile.save(update_fields=['calendar_enabled', 'capabilities'])
    monkeypatch.setattr('scheduling.calendar_presentation.load_school_config', lambda slug:
        SimpleNamespace(raw={'scheduling': {'calendar': {'labels': {'offerings': '<b>Classes</b>', 'session': 'Class time', 'party': 'Party'}}}}))
    response = s.client.get(booking_url(s, 'workspace'), {'view': 'calendar'})
    assert response.status_code == 200
    assert 'scheduling/calendar_surface.html' in [t.name for t in response.templates]
    assert b'&lt;b&gt;Classes&lt;/b&gt;' in response.content
    assert b'>Class time</strong>' in response.content
    assert b'data-calendar-new="session"' in response.content
    assert b'data-calendar-new="reservation"' not in response.content
    assert b'class="party"' not in response.content
    assert b'class="camp"' not in response.content


@pytest.mark.django_db
def test_lesson_calendar_actions_obey_permissions_and_features(calendar):
    s = calendar
    s.policy['features'] = ['lessons']
    s.policy['optional_features'] = ['recurring_lessons']
    response = s.client.get(url(s, 'school_schedule'))
    assert response.status_code == 200
    assert 'scheduling/calendar_surface.html' in [t.name for t in response.templates]
    assert b'calendar-hide-empty' not in response.content
    assert b'calendar-unpaid' not in response.content
    assert b'class="party"' not in response.content
    assert b'data-calendar-new="reservation"' not in response.content
    assert url(s, 'lesson_series_new').encode() in response.content
    assert url(s, 'staff_lesson_trials').encode() in response.content
    assert {item['style'] for item in response.context['calendar_ui']['legend']} == {'partial', 'trial'}
    assert b'<input type="hidden" name="date"' in response.content
    assert b'>Date</label>' not in response.content
    listed = s.client.get(url(s, 'school_schedule'), {'view': 'list'})
    assert b'>Date</label>' in listed.content
    s.member.role = 'viewer'
    s.member.save(update_fields=['role'])
    response = s.client.get(url(s, 'school_schedule'))
    assert b'id="calendar-add-session"' not in response.content


@pytest.mark.django_db
def test_shared_calendar_event_endpoint_is_scoped_and_read_only(calendar):
    s = calendar
    item = session(s)
    query = {'start': item.starts_at.date().isoformat(), 'end': item.ends_at.date().isoformat()}
    query['end'] = (item.ends_at.date() + timedelta(days=1)).isoformat()
    endpoint = url(s, 'school_calendar_events')
    response = s.client.get(endpoint, query)
    assert response.status_code == 200
    assert response.json()['events'][0]['id'] == f'session-{item.pk}'
    assert 'no-store' in response.headers['Cache-Control']
    assert s.client.post(endpoint, query).status_code == 405
    assert s.client.get(endpoint, {**query, 'teacher': '999999'}).status_code == 400
    assert s.client.get(endpoint, {**query, 'location': '999999'}).status_code == 400
    assert s.client.get(endpoint, {**query, 'end': '2201-01-01'}).status_code == 400
    other = reverse('scheduling:school_calendar_events', kwargs={'school_slug': 'other'})
    assert s.client.get(other, query).status_code == 404
    s.profile.calendar_enabled = False
    s.profile.save(update_fields=['calendar_enabled'])
    assert s.client.get(endpoint, query).status_code == 404


@pytest.mark.django_db
def test_event_refresh_preserves_location_tenant_and_membership_scope(calendar):
    s = calendar
    visible = session(s)
    other_location = Location.objects.create(profile=s.profile, name='Restricted')
    session(s, location=other_location, start=visible.starts_at)
    foreign_profile = SchedulingProfile.objects.create(school=School.objects.create(slug='foreign'))
    foreign_teacher = LessonTeacher.objects.create(profile=foreign_profile, name='Private teacher')
    endpoint = url(s, 'school_calendar_events')
    query = {'start': visible.starts_at.date().isoformat(),
             'end': (visible.ends_at.date() + timedelta(days=1)).isoformat()}
    assert s.client.get(endpoint, {**query, 'teacher': foreign_teacher.pk}).status_code == 400
    s.member.all_locations = False
    s.member.save(update_fields=['all_locations'])
    s.member.locations.set([s.location])
    response = s.client.get(endpoint, query)
    assert response.status_code == 200
    assert [row['id'] for row in response.json()['events']] == [f'session-{visible.pk}']
    assert s.client.get(endpoint, {**query, 'location': other_location.pk}).status_code == 400
    assert s.client.get(endpoint, {**query, 'teacher': s.teacher.pk}).status_code == 400
    s.member.locations.clear()
    assert s.client.get(endpoint, query).json()['events'] == []
    s.member.is_active = False
    s.member.save(update_fields=['is_active'])
    assert s.client.get(endpoint, query).status_code == 404
    s.client.logout()
    assert s.client.get(endpoint, query).status_code == 302


@pytest.mark.django_db
def test_event_refresh_queries_do_not_scale_per_event(calendar):
    s = calendar
    item = session(s)
    query = {'start': item.starts_at.date().isoformat(),
             'end': (item.ends_at.date() + timedelta(days=2)).isoformat()}
    endpoint = url(s, 'school_calendar_events')
    with CaptureQueriesContext(connection) as queries:
        assert s.client.get(endpoint, query).status_code == 200
    first = len(queries)
    Session.objects.bulk_create([Session(offering=item.offering, starts_at=item.starts_at + timedelta(minutes=i),
        ends_at=item.ends_at + timedelta(minutes=i), capacity=10) for i in range(10)])
    with CaptureQueriesContext(connection) as queries:
        response = s.client.get(endpoint, query)
    assert len(response.json()['events']) == 11
    assert len(queries) <= first + 1
