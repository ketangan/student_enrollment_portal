"""Presentation adapter for the existing staffing grid, agenda and trial planner."""
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import time_format

from .appointments import day_slots, offers, self_booking_enabled, slot_data
from .lessons import SlotCalendar
from .school_workspace import _agenda_page, _agenda_sources, _features
from .school_navigation import navigation_policy
from .teacher_overview import weekly_overview


def merged_minutes(intervals):
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start, end])
    return sum(end - start for start, end in merged)


def clock_minutes(value):
    return value.hour * 60 + value.minute


def next_trial(profile, teacher, locations):
    if not teacher.is_active or not self_booking_enabled(profile.school):
        return None
    result = None
    from .trial_sessions import enabled
    from .session_trial_catalog import choices
    candidates = choices(profile, teacher=teacher, locations=locations) if enabled(profile) else offers(profile).filter(teacher=teacher, location__in=locations)
    for offer in candidates:
        try:
            offer.full_clean()
        except ValidationError:
            continue
        zone = ZoneInfo(offer.location.timezone_name)
        today = timezone.localdate(timezone=zone)
        start = datetime.combine(today, time.min, tzinfo=zone)
        # One conflict snapshot per offer, not one query set per candidate/day.
        calendar = SlotCalendar(slot_data(offer), start, start + timedelta(days=7))
        for offset in range(min(7, offer.horizon_days + 1)):
            slots = day_slots(offer, today + timedelta(days=offset), calendar=calendar)
            if slots:
                candidate = dict(slots[0], offer=offer,
                    local_start=slots[0]['starts_at'].astimezone(zone))
                if result is None or candidate['starts_at'] < result['starts_at']:
                    result = candidate
                break
    return result


def teacher_dashboard(request, profile, context):
    query = request.GET.copy()
    # The sidebar is filtered independently from the existing weekly grid.
    query.pop('staff', None)
    query.pop('service', None)
    grid = weekly_overview(SimpleNamespace(GET=query), profile, context)
    if grid['overview_filter'].errors or not context['location_filter'].is_valid():
        return dict(teacher_cards=[], program_filters=[], teacher_dashboard_errors=
                    grid['overview_filter'].errors or context['location_filter'].errors)
    all_rows = grid['overview_rows']
    catalog = {}
    for row in all_rows:
        teacher = row['teacher']
        programs = {service.program_id: service.program for service in teacher.services.all() if service.program_id}
        row.update(programs=list(programs.values()), initials=''.join(word[0] for word in teacher.name.split()[:2]))
        intervals = []
        summaries = []
        for cell in row['cells']:
            for block in cell['blocks']:
                if block['kind'] != 'hours':
                    continue
                zone = ZoneInfo(block['location'].timezone_name)
                intervals.append(tuple(datetime.combine(cell['day'], block[key], tzinfo=zone).timestamp() / 60
                                       for key in ('start', 'end')))
                summaries.append(f"{cell['day']:%a} {time_format(block['start'], 'g:i A')}-{time_format(block['end'], 'g:i A')}")
        row['hours_summary'] = ' · '.join(summaries)
        row['working_hours'] = round(merged_minutes(intervals) / 60, 1)
        for pk, program in programs.items():
            catalog.setdefault(pk, dict(program=program, count=0))['count'] += 1
    chosen_program = request.GET.get('program', '')
    if chosen_program and (not chosen_program.isdigit() or int(chosen_program) not in catalog):
        raise Http404
    search = request.GET.get('q', '').strip()
    search_rows = [row for row in all_rows if not search or search.casefold() in
        f"{row['teacher'].name} {row['teacher'].email}".casefold()]
    for pk, value in catalog.items():
        value['count'] = sum(any(p.pk == pk for p in row['programs']) for row in search_rows)
    rows = [row for row in search_rows if not chosen_program or
        any(str(p.pk) == chosen_program for p in row['programs'])]
    teacher_id = request.GET.get('teacher', '')
    if teacher_id and not any(str(row['teacher'].pk) == teacher_id for row in all_rows):
        raise Http404
    selected = next((row for row in rows if str(row['teacher'].pk) == teacher_id), rows[0] if rows else None)

    def link(**changes):
        data = request.GET.copy()
        data.pop('view', None)
        for key, value in changes.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = str(value)
        return '?' + data.urlencode()

    for row in rows:
        row['url'] = link(teacher=row['teacher'].pk)
    filters = [dict(label='All', count=len(search_rows), active=not chosen_program, url=link(program=None, teacher=None))]
    filters += [dict(label=value['program'].name, count=value['count'], active=str(pk) == chosen_program,
        url=link(program=pk, teacher=None)) for pk, value in sorted(catalog.items(), key=lambda item: item[1]['program'].name)]
    days = grid['overview_days']
    result = dict(teacher_cards=rows, program_filters=filters, teacher_search=search, teacher_program=chosen_program,
        teacher_selected=selected, teacher_week_start=days[0], teacher_week_end=days[-1],
        teacher_previous=link(week=days[0] - timedelta(days=7)), teacher_next=link(week=days[0] + timedelta(days=7)))
    if selected is None:
        return result
    teacher = selected['teacher']
    locations = list(context['location_filter'].filter(profile.locations.all(), 'pk'))
    selected['formats'] = [name for field, name in [('allows_private', 'Private'), ('allows_trial', 'Trial'),
        ('allows_group', 'Group')] if getattr(teacher, field)]
    source = _agenda_sources(profile, _features(profile, navigation_policy(profile.school)), context['location_filter'],
        teacher=teacher, window=(days[0], days[-1] + timedelta(days=1)))
    agenda = _agenda_page(source, per_page=500)
    events = list(agenda)
    scheduled_intervals = []
    from .school_navigation import calendar_session_link, workflow_policy
    link_to_calendar = workflow_policy(profile.school)['session_editor']
    for event in events:
        if link_to_calendar:
            event['url'] = calendar_session_link(profile, event['id'], event['starts_at'], event['location'])
        zone = ZoneInfo(event['location'].timezone_name)
        event['local_start'] = event['starts_at'].astimezone(zone)
        event['local_end'] = event['ends_at'].astimezone(zone)
        event['style'] = 'trial' if event['kind'] == 'Trial lesson' else 'lesson' if event['kind'] == 'Lesson' else 'group'
        scheduled_intervals.append((max(event['starts_at'].timestamp(),
            datetime.combine(days[0], time.min, tzinfo=zone).timestamp()) / 60,
            min(event['ends_at'].timestamp(), datetime.combine(days[-1] + timedelta(days=1),
                time.min, tzinfo=zone).timestamp()) / 60))
    minimum, maximum = 480, 1320
    for cell in selected['cells']:
        cell['blocks'] = [b for b in cell['blocks'] if b['kind'] != 'booked' or b['label'] == 'Visit']
        for event in events:
            if event['local_start'].date() <= cell['day'] <= event['local_end'].date():
                start = clock_minutes(event['local_start']) if event['local_start'].date() == cell['day'] else 0
                end = clock_minutes(event['local_end']) if event['local_end'].date() == cell['day'] else 1440
                if end > start:
                    cell['blocks'].append(dict(kind=event['style'], label=event['title'], minutes=(start, end),
                        url=event['url'], event=event))
        for block in cell['blocks']:
            if 'minutes' not in block:
                block['minutes'] = (clock_minutes(block['start']), clock_minutes(block['end'])) if block.get('start') is not None else (480, 1320)
            minimum = min(minimum, block['minutes'][0])
            maximum = max(maximum, block['minutes'][1])
    for cell in selected['cells']:
        for block in cell['blocks']:
            a, b = block['minutes']
            block.update(left=round((a - minimum) / (maximum - minimum) * 100, 3),
                width=round((b - a) / (maximum - minimum) * 100, 3))
    selected['closures'] = context['closures'].filter(location__in=locations,
        last_date__gte=days[0]).filter(Q(teacher=teacher) | Q(teacher=None)).order_by('first_date', 'pk')[:20]
    upcoming = next_trial(profile, teacher, locations)
    schedule = reverse('scheduling:school_schedule', args=[profile.school.slug])
    result.update(teacher_events=events, teacher_events_truncated=agenda.has_next(), next_trial=upcoming,
        teacher_scheduled_hours=round(merged_minutes(scheduled_intervals) / 60, 1),
        teacher_schedule_url=schedule + '?' + urlencode(dict(teacher=teacher.pk, view='calendar',
            date=(upcoming['local_start'].date() if upcoming else days[0]).isoformat())),
        teacher_scale=[time(minute // 60 % 24, minute % 60) for minute in (minimum, (minimum + maximum) // 2, maximum)],
        teacher_zones=', '.join(sorted({location.timezone_name for location in locations})))
    return result
