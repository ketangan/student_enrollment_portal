from datetime import date, datetime, timedelta, timezone as utc
from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from scheduling import school_workspace as workspace
from scheduling.models import Location, Session
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, session, camp, url
from testing.html import find

pytestmark = pytest.mark.django_db


@pytest.fixture
def calendar(school_workspace):
    s = school_workspace
    s.profile.calendar_enabled = True
    s.profile.save(update_fields=["calendar_enabled"])
    return s


def page(s, **query):
    return s.client.get(url(s, "school_schedule"), {"view": "calendar", **query})


def test_calendar_uses_existing_lessons_classes_and_programs(calendar):
    s = calendar
    book(vars(s))
    session(s)
    camp(s)
    response = page(s, date="2030-01-01", range="month")
    assert response.status_code == 200
    data = response.context["schedule_calendar_config"]
    assert {item["extendedProps"]["kind"] for item in data["events"]} == {"Lesson", "Class", "Program session"}
    assert len({item["id"] for item in data["events"]}) == len(data["events"])
    for item in data["events"]:
        assert s.client.get(item["extendedProps"]["url"]).status_code == 200
        assert parse_qs(urlsplit(item["extendedProps"]["url"]).query)["schedule"][0].startswith(url(s, "school_schedule"))
    assert b'vendor/event-calendar/event-calendar.min.js' in response.content
    assert "no-store" in response.headers["Cache-Control"]


def test_explicit_trials_render_per_occurrence_students_and_open_slots(calendar):
    s = calendar
    series = book(vars(s))
    series.session_format = "trial"
    series.student = None
    series.save(update_fields=["session_format", "student"])
    first = series.occurrences.first()
    first.student = s.student
    first.save(update_fields=["student"])
    response = page(s, date="2030-01-01", range="month")
    assert response.status_code == 200
    events = response.context["schedule_calendar_config"]["events"]
    assert len(events) == 3
    assert {event["extendedProps"]["kind"] for event in events} == {"Trial lesson"}
    assert [event["extendedProps"]["person"] for event in events].count("Open session") == 2
    assert any(event["extendedProps"]["person"] == s.student.name for event in events)
    assert [event['extendedProps']['occupancyState'] for event in events].count('empty') == 2
    assert [event['extendedProps']['occupancyState'] for event in events].count('full') == 1
    assert sum(event['extendedProps']['openSpots'] for event in events) == 2
    assert any(event['extendedProps']['sessionTooltip'].endswith('\n' + s.student.name) for event in events)
    assert sum(event['extendedProps']['sessionTooltip'].endswith('\nNo participants') for event in events) == 2


@pytest.mark.parametrize('kind,start_hour,start_minute,end_hour,end_minute,expected', [
    ('Piano', 15, 0, 15, 30, 'Piano \u00b7 3\u20133:30 pm'),
    ('Cello', 10, 0, 10, 30, 'Cello \u00b7 10\u201310:30 am'),
    ('Violin', 11, 30, 13, 0, 'Violin \u00b7 11:30 am\u20131 pm'),
])
def test_tooltip_uses_location_wall_times_and_all_names(kind, start_hour, start_minute, end_hour, end_minute, expected):
    from scheduling.calendar_presentation import session_tooltip
    from zoneinfo import ZoneInfo
    start = datetime(2030, 1, 1, start_hour, start_minute, tzinfo=ZoneInfo('America/Los_Angeles'))
    end = start.replace(hour=end_hour, minute=end_minute)
    names = ['Maya Chen', 'Noah Smith', '<Ivy & Chen>']
    assert session_tooltip(kind, start, end, names) == expected + '\n' + ', '.join(names)
    assert session_tooltip(kind, start, end, []) == expected + '\nNo participants'


@pytest.mark.parametrize('state,label', [('held', 'Awaiting payment'), ('review', 'Payment review')])
def test_trial_claim_without_assignment_is_never_open(calendar, state, label):
    from scheduling.session_claim_models import TrialSessionClaim
    from django.utils import timezone
    import uuid
    s = calendar
    series = book(vars(s))
    series.session_format, series.student = 'trial', None
    series.save(update_fields=['session_format', 'student'])
    first = series.occurrences.first()
    TrialSessionClaim.objects.create(occurrence=first, student=s.student, state=state,
        hold_until=timezone.now() - timedelta(minutes=1), submission_key=uuid.uuid4())
    # Even an expired held claim is reserved until the payment-aware release service releases it.
    events = page(s, date='2030-01-01', range='month').context['schedule_calendar_config']['events']
    props = next(event['extendedProps'] for event in events if event['id'] == f'lesson-{first.pk}')
    assert props['occupancyState'] == 'full'
    assert props['occupancyLabel'] == label
    assert props['openSpots'] is False


@pytest.mark.parametrize('occupied,capacity,state,label,open_spots', [
    (0, 1, 'empty', 'Open', True), (1, 1, 'full', 'Full', False),
    (0, 8, 'empty', 'Open', True), (6, 8, 'partial', '6/8', True),
    (8, 8, 'full', 'Full', False), (9, 8, 'full', 'Full', False),
])
def test_occupancy_display_uses_real_counts(occupied, capacity, state, label, open_spots):
    from scheduling.calendar_presentation import session_occupancy
    result = session_occupancy(occupied, capacity)
    assert result['occupancyState'] == state
    assert result['occupancyLabel'] == label
    assert result['openSpots'] is open_spots
    assert 0 <= result['occupancyPercent'] <= 100
    assert not session_occupancy(occupied, capacity, blocked='Cancelled')['openSpots']
    assert not session_occupancy(occupied, capacity, available=False)['openSpots']


def test_calendar_and_list_preserve_filters_and_show_same_week(calendar):
    s = calendar
    book(vars(s))
    session(s)
    response = page(s, date="2030-01-07", range="week", teacher=s.teacher.pk, page="9")
    events = response.context["schedule_calendar_config"]["events"]
    assert events and all(item["extendedProps"]["kind"] == "Lesson" for item in events)
    target = response.context["schedule_list_url"]
    query = parse_qs(urlsplit(target).query)
    assert query["teacher"] == [str(s.teacher.pk)] and query["date"] == ["2030-01-07"]
    assert "page" not in query
    listed = s.client.get(url(s, "school_schedule") + target)
    assert {row["id"] for row in listed.context["agenda"]} == {event["id"] for event in events}
    assert listed.context["schedule_range"] == "week"


def test_calendar_is_default_when_enabled(calendar):
    response = calendar.client.get(url(calendar, "school_schedule"))
    assert response.status_code == 200
    assert response.context["schedule_view"] == "calendar"
    assert response.context["schedule_range"] == "week"
    assert b'id="booking-calendar"' in response.content
    assert b'scheduling/calendar.js' in response.content
    assert b'scheduling/school-calendar.js' not in response.content
    assert 'scheduling/calendar_surface.html' in [template.name for template in response.templates]
    assert response.context['calendar_config']['compactSlots'] is True
    assert response.content.count(b'id="schedule-filter"') == 1
    assert b'popovertarget="calendar-filters"' in response.content
    assert 'scheduling/school/schedule_filters.html' in [t.name for t in response.templates]


def test_compact_density_is_explicit_and_shared_calendar_is_retained(calendar):
    s = calendar
    normal = page(s)
    assert normal.context['calendar_config']['compactDensity'] is False
    assert b'schedule-compact.css' not in normal.content
    s.policy['compact_schedule'] = True
    compact = page(s)
    assert compact.context['calendar_config']['compactDensity'] is True
    assert compact.context['calendar_config']['compactCalendar'] is True
    assert b'id="calendar-program"' in compact.content
    assert b'data-session-format="Trial lesson"' in compact.content
    assert b'More calendar views' not in compact.content
    assert b'aria-label="Schedule view"' in compact.content
    assert b'data-calendar-list' in compact.content
    assert b'<h1>Calendar</h1>' in compact.content
    for view in ('day', 'week', 'month'):
        assert compact.content.count(f'data-calendar-range="{view}"'.encode()) == 1
    assert b'id="calendar-unpaid"' not in compact.content
    assert b'id="calendar-hide-empty"' not in compact.content
    assert b'popovertarget="calendar-filters"' not in compact.content
    assert b'schedule-compact.css' in compact.content
    assert b'vendor/event-calendar/event-calendar.min.js' in compact.content
    s.policy['compact_schedule'] = False
    assert b'schedule-compact.css' not in page(s).content


def test_compact_density_rejects_non_boolean_configuration(calendar):
    from django.core.exceptions import ValidationError
    from scheduling.school_navigation import navigation_policy
    calendar.policy['compact_schedule'] = 'true'
    with pytest.raises(ValidationError, match='compact_schedule must be true or false'):
        navigation_policy(calendar.profile.school)


def test_group_class_opens_shared_reservation_roster(calendar):
    from scheduling.tests.test_group_classes import group
    s = calendar
    item = group(vars(s))
    item.full_clean()
    item.save()
    response = page(s, date='2030-01-07', range='day')
    assert response.context['calendar_ui']['reservation_details']
    event = response.context['calendar_config']['events'][0]['extendedProps']
    assert event['occupancy'] == '0/4 seats'
    assert '/calendar/session/' in event['detailUrl']
    assert b'id="calendar-detail"' in response.content
    assert b'scheduling/calendar-editor.js' in response.content


def test_empty_group_classes_keep_teacher_filter_and_canceled_classes_disappear(calendar):
    from scheduling.tests.test_group_classes import group
    s = calendar
    item = group(vars(s)); item.full_clean(); item.save()
    filtered = page(s, date='2030-01-07', range='day', teacher=s.teacher.pk)
    assert filtered.context['calendar_ui']['filters_label'] == s.teacher.name
    assert len(filtered.context['calendar_config']['events']) == 1
    assert filtered.context['calendar_config']['events'][0]['extendedProps']['occupancy'] == '0/4 seats'
    item.canceled_at = item.starts_at - timedelta(days=1); item.save()
    assert not page(s, date='2030-01-07', range='day').context['calendar_config']['events']


def test_list_toggle_does_not_change_upcoming_scope(calendar):
    target = url(calendar, "school_schedule")
    response = calendar.client.get(target, {"view": "list"})
    assert response.context["schedule_view"] == "list"
    assert response.context["schedule_list_url"] == target + "?view=list"
    assert response.context["schedule_range"] == ""


@pytest.mark.parametrize("range_name", ["day", "week", "month"])
def test_bounded_list_reuses_shared_calendar_and_retains_server_fallback(calendar, range_name):
    s = calendar
    book(vars(s))
    response = page(s, view="list", date="2030-01-07", range=range_name)
    assert response.status_code == 200
    assert response.context["calendar_config"]["listView"] is True
    assert response.content.count(b'id="booking-calendar"') == 1
    assert response.content.count(b'id="schedule-filter"') == 1
    assert b'class="dash-table school-agenda-table"' in response.content
    assert b'id="calendar-agenda-rows"' in response.content
    assert response.context['calendar_config']['listPageSize'] == workspace.AGENDA_PAGE_SIZE
    assert b'data-calendar-view="list" data-calendar-list aria-current="page"' in response.content
    fallback = response.context["calendar_ui"]["fallback_url"]
    static = s.client.get(fallback if fallback.startswith('/') else url(s, "school_schedule") + fallback)
    assert static.status_code == 200
    assert b'id="booking-calendar"' not in static.content
    assert b'school-agenda-table' in static.content
    assert "static" not in parse_qs(urlsplit(static.context["schedule_calendar_url"]).query)


def test_calendar_agenda_rows_reuse_escaped_original_table_template(calendar):
    from django.template.loader import render_to_string
    s = calendar
    s.student.name = '<img src=x onerror=alert(1)>'
    s.student.save(update_fields=['name'])
    book(vars(s))
    response = page(s, view='list', date='2030-01-07', range='week')
    events = response.context['calendar_config']['events']
    rows = response.context['agenda']
    assert events
    for event, row in zip(events, rows):
        html = event['extendedProps']['agendaHtml']
        assert html == render_to_string('scheduling/school/agenda_row.html', {
            'event': row, 'show_location_filter': response.context['show_location_filter']})
        assert find(html, "span", classes=("status",))
        assert '>Details</a>' in html
        assert '<img src=x' not in html
        assert '&lt;img' in html


def test_reset_filters_preserves_calendar_view(calendar):
    response = page(calendar, teacher=calendar.teacher.pk)
    target = url(calendar, "school_schedule") + '?location=&amp;view=calendar'
    assert f'href="{target}" aria-label="Reset filters"'.encode() in response.content


def test_reset_filters_preserves_explicit_list_view(calendar):
    response = page(calendar, view="list", teacher=calendar.teacher.pk)
    target = url(calendar, "school_schedule") + '?location=&amp;view=list'
    assert f'href="{target}" aria-label="Reset filters"'.encode() in response.content


@pytest.mark.parametrize("range_name", ["day", "week", "month"])
def test_calendar_navigation_stays_in_supported_bounds(calendar, range_name):
    s = calendar
    response = page(s, date="2030-01-01", range=range_name)
    for target in ("schedule_previous", "schedule_next", "schedule_today"):
        assert s.client.get(url(s, "school_schedule") + response.context[target]).status_code == 200
    for day in ("1901-01-01", "2199-12-31"):
        response = page(s, date=day, range=range_name)
        assert response.status_code == 200
    assert response.context["schedule_next"] is None


@pytest.mark.parametrize("query", [{"date": "invalid"}, {"date": "9999-12-31"},
    {"date": "1900-01-01"}, {"range": "year"}, {"teacher": "999999"}, {"location": "999999"}])
def test_invalid_calendar_filters_do_not_leak_events(calendar, query):
    session(calendar, name="Private class")
    response = page(calendar, **query)
    assert response.status_code == 400
    assert "schedule_calendar_config" not in response.context
    assert b'Private class' not in response.content


def test_calendar_is_opt_in_and_feature_scoped(calendar):
    s = calendar
    s.profile.calendar_enabled = False
    s.profile.save(update_fields=["calendar_enabled"])
    assert page(s).context["schedule_view"] == "list"
    assert s.client.get(url(s, "school_schedule")).context["schedule_view"] == "list"
    s.profile.calendar_enabled = True
    s.profile.save(update_fields=["calendar_enabled"])
    s.policy["features"] = []
    assert not page(s).context["calendar_available"]
    s.policy["features"] = ["lessons"]
    book(vars(s))
    session(s)
    response = page(s, date="2030-01-07")
    assert {item["extendedProps"]["kind"] for item in response.context["schedule_calendar_config"]["events"]} == {"Lesson"}


def test_calendar_includes_past_and_overnight_events_in_location_time(calendar):
    s = calendar
    s.location.timezone_name = "America/Los_Angeles"
    s.location.save(update_fields=["timezone_name"])
    item = session(s, start=datetime(2029, 11, 4, 6, 30, tzinfo=utc.utc))
    Session.objects.filter(pk=item.pk).update(ends_at=item.starts_at + timedelta(hours=5))
    response = page(s, date="2029-11-04", range="day")
    events = response.context["schedule_calendar_config"]["events"]
    assert len(events) == 1
    assert events[0]["start"] == "2029-11-03T23:30:00"
    assert events[0]["end"] == "2029-11-04T03:30:00"
    assert s.client.get(url(s, "school_schedule"), {"date": "2029-11-03", "view": "list"}).context["agenda"]


def test_calendar_rejects_overlarge_result_instead_of_silent_truncation(calendar, monkeypatch):
    session(calendar)
    session(calendar)
    monkeypatch.setattr(workspace, "MAX_EVENTS", 1)
    response = page(calendar)
    assert response.status_code == 400
    assert b'Too many events' in response.content
    assert "schedule_calendar_config" not in response.context


def test_calendar_queries_do_not_scale_with_rows(calendar):
    s = calendar
    item = session(s)
    with CaptureQueriesContext(connection) as queries:
        assert page(s).status_code == 200
    first = len(queries)
    Session.objects.bulk_create([Session(offering=item.offering, starts_at=item.starts_at + timedelta(minutes=i),
        ends_at=item.ends_at + timedelta(minutes=i), capacity=10) for i in range(10)])
    with CaptureQueriesContext(connection) as queries:
        response = page(s)
    assert len(response.context["schedule_calendar_config"]["events"]) == 11
    assert len(queries) <= first + 1


def test_calendar_location_scope_and_disabled_school(calendar):
    s = calendar
    visible = session(s)
    other = Location.objects.create(profile=s.profile, name="Restricted")
    session(s, name="Hidden", location=other)
    s.member.all_locations = False
    s.member.save(update_fields=["all_locations"])
    s.member.locations.add(s.location)
    response = page(s)
    assert [item["id"] for item in response.context["schedule_calendar_config"]["events"]] == [f"session-{visible.pk}"]
    assert page(s, location=other.pk).status_code == 400
    s.policy["simplified"] = False
    assert page(s).status_code == 404


def test_month_window_covers_all_six_calendar_rows():
    assert workspace._schedule_window(date(2030, 9, 1), "month") == (date(2030, 8, 26), date(2030, 10, 7))


@pytest.mark.parametrize("enabled", [True, False])
def test_school_calendar_settings_support_lesson_only_schools(calendar, enabled):
    from scheduling.calendar_settings import CalendarSettingsForm
    s = calendar
    s.policy["features"] = ["lessons"]
    s.profile.capabilities = ["lessons"]
    s.profile.lessons_enabled = enabled
    form = CalendarSettingsForm({"calendar_enabled": "on"}, instance=s.profile)
    assert "default_dashboard_view" not in form.fields
    assert form.is_valid() is enabled


@pytest.mark.parametrize("target", ["https://evil.example/bookings/music/school/schedule/", "//evil.example/",
    "/bookings/another-school/school/schedule/", "http://[invalid", "x" * 2049])
def test_schedule_back_link_rejects_external_or_other_school(calendar, target):
    item = session(calendar)
    response = calendar.client.get(url(calendar, "workshop_detail", pk=item.offering_id), {"schedule": target})
    assert response.status_code == 200
    assert not response.context["school_schedule_return"]


def test_back_link_returns_to_same_calendar_and_filters(calendar):
    s = calendar
    item = session(s)
    target = url(s, "school_schedule") + "?view=calendar&range=month&date=2030-01-01"
    response = s.client.get(url(s, "workshop_detail", pk=item.offering_id), {"schedule": target})
    assert response.context["school_schedule_return"] == target
    assert target.replace("&", "&amp;").encode() in response.content
