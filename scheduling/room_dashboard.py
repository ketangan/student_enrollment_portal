"""Room overview built from existing scheduling records and reservation claims."""
from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from core.models import SchoolProgram

from .access import require_location_access
from .lesson_models import LessonClosure
from .lessons import capacity_lessons
from .models import Session, ReservationOccurrence
from .reservations import active_claims
from .room_policy import policy
from .setup import records
from .teacher_dashboard import merged_minutes
from .school_navigation import calendar_session_link, workflow_policy


def dashboard(request, profile):
    link_to_calendar = workflow_policy(profile.school)['session_editor']
    hours = policy(profile)
    rooms = list(records(profile, 'rooms').filter(is_active=True).prefetch_related('programs'))
    anchor_zone = ZoneInfo(rooms[0].location.timezone_name) if rooms else timezone.get_current_timezone()
    try:
        day = date.fromisoformat(request.GET['week']) if request.GET.get('week') else timezone.localdate(timezone=anchor_zone)
        if not 1901 <= day.year <= 2199:
            raise ValueError
    except ValueError:
        raise Http404 from None
    monday = day - timedelta(days=day.weekday())
    days = [monday + timedelta(days=n) for n in range(7)]
    schedule = reverse('scheduling:school_schedule', args=[profile.school.slug])
    bounds = [(datetime.combine(monday, hours['opens'], ZoneInfo(room.location.timezone_name)),
               datetime.combine(days[-1], hours['closes'], ZoneInfo(room.location.timezone_name))) for room in rooms]
    events = {room.pk: [] for room in rooms}
    if bounds:
        start, end = min(a for a, _ in bounds), max(b for _, b in bounds)
        lessons = capacity_lessons().filter(series__room_id__in=events, starts_at__lt=end, ends_at__gt=start).select_related(
            'student', 'series__location', 'series__service__program', 'series__teacher', 'series__student').prefetch_related('series__self_bookings')
        for item in lessons:
            series = item.series
            events[series.room_id].append(dict(start=item.starts_at, end=item.ends_at,
                label=series.snapshot.get('service') or series.service.display_name, person=item.student_display_name,
                teacher=series.teacher.name, kind='trial' if item.is_trial_session else 'lesson',
                url=calendar_session_link(profile, f'lesson-{item.pk}', item.starts_at, series.location)
                    if link_to_calendar else reverse('scheduling:lesson_series', args=[profile.school.slug, series.public_id])))
        sessions = Session.objects.filter(room_id__in=events, starts_at__lt=end, ends_at__gt=start,
            canceled_at__isnull=True).select_related('offering__location', 'teacher')
        for item in sessions:
            events[item.room_id].append(dict(start=item.starts_at, end=item.ends_at, label=item.offering.name,
                person=f'{item.capacity} student places', teacher=item.teacher.name if item.teacher_id else '', kind='group',
                url=calendar_session_link(profile, f'session-{item.pk}', item.starts_at, item.offering.location)
                    if link_to_calendar else reverse('scheduling:workshop_detail', args=[profile.school.slug, item.offering_id]) + f'#session-{item.pk}'))
        claims = active_claims().filter(room_id__in=events, starts_at__lt=end, ends_at__gt=start, session__isnull=True)
        occurrences = ReservationOccurrence.objects.filter(room_id__in=events, starts_at__lt=end, ends_at__gt=start,
            reservation__in=active_claims())
        for item in [*claims, *occurrences]:
            events[item.room_id].append(dict(start=item.starts_at, end=item.ends_at,
                label='Reservation', person='', kind='booked', url=reverse('scheduling:school_schedule', args=[profile.school.slug])))
    closures = list(LessonClosure.objects.filter(location_id__in={room.location_id for room in rooms},
        teacher__isnull=True, first_date__lte=days[-1], last_date__gte=days[0]))
    search = request.GET.get('q', '').strip()
    program = request.GET.get('program', '')
    selected_id = request.GET.get('room', '')
    if selected_id and selected_id not in {str(room.pk) for room in rooms}:
        raise Http404
    def link(**changes):
        query = request.GET.copy()
        for key, value in changes.items():
            if value is None:
                query.pop(key, None)
            else:
                query[key] = str(value)
        return '?' + query.urlencode()
    cards = []
    catalog = {p.pk:p for p in SchoolProgram.objects.filter(school=profile.school, is_active=True, is_deleted=False)}
    for room in rooms:
        programs = list(room.programs.all())
        if search and search.casefold() not in f'{room.name} {room.equipment}'.casefold():
            continue
        zone = ZoneInfo(room.location.timezone_name)
        room_events = sorted(events[room.pk], key=lambda e: e['start'])
        for event in room_events:
            event['local_start'], event['local_end'] = event['start'].astimezone(zone), event['end'].astimezone(zone)
        cells, busy_minutes, open_minutes, next_open = [], 0, 0, None
        for day in days:
            a, b = (datetime.combine(day, hours[key], zone) for key in ('opens', 'closes'))
            closed = any(c.location_id == room.location_id and c.first_date <= day <= c.last_date for c in closures)
            intervals = [(max(e['start'], a).timestamp()/60, min(e['end'], b).timestamp()/60)
                         for e in room_events if e['start'] < b and e['end'] > a]
            if not closed:
                open_minutes += (b-a).total_seconds()/60
                busy_minutes += merged_minutes(intervals)
            blocks = []
            for event in room_events:
                if event['start'] < b and event['end'] > a:
                    left = max(event['start'], a)
                    right = min(event['end'], b)
                    blocks.append(dict(event=event, kind=event['kind'], left=(left-a).total_seconds()/(b-a).total_seconds()*100,
                        width=(right-left).total_seconds()/(b-a).total_seconds()*100))
            cursor = max(a, timezone.now().astimezone(zone)).replace(second=0, microsecond=0)
            if cursor < timezone.now().astimezone(zone):
                cursor += timedelta(minutes=1)
            for event in room_events:
                if event['end'] <= cursor or event['start'] >= b:
                    continue
                if event['start'] > cursor:
                    break
                cursor = max(cursor, event['end'].astimezone(zone))
            free = cursor if not closed and cursor < b else None
            if free and next_open is None:
                next_open = free
            cells.append(dict(day=day, closed=closed, blocks=blocks, free=free))
        cards.append(dict(room=room, programs=programs, initials=''.join(w[0] for w in room.name.split()[:2]),
            events=room_events, cells=cells, next_open=next_open, percent=round(busy_minutes/open_minutes*100) if open_minutes else 0,
            booked_hours=round(busy_minutes/60, 1), open_hours=round(open_minutes/60, 1), url=link(room=room.pk),
            schedule_url=schedule + '?' + urlencode(dict(view='calendar', room=room.pk, date=(next_open.date() if next_open else monday)))))
    filters = [dict(label='All', count=len(cards), active=not program, url=link(program=None, room=None))]
    filters += [dict(label=p.name, count=sum(not row['programs'] or p in row['programs'] for row in cards), active=str(p.pk)==program,
        url=link(program=p.pk, room=None)) for p in sorted(catalog.values(), key=lambda p:p.name)]
    if program and program not in {str(pk) for pk in catalog}:
        raise Http404
    cards = [row for row in cards if not program or not row['programs'] or any(str(p.pk)==program for p in row['programs'])]
    selected = next((row for row in cards if str(row['room'].pk)==selected_id), cards[0] if cards else None)
    return dict(room_cards=cards, selected=selected, program_filters=filters, room_search=search, room_program=program,
        week=monday, week_end=days[-1], previous=link(week=monday-timedelta(days=7)), following=link(week=monday+timedelta(days=7)),
        hours=hours, room_management=True)


@never_cache
@login_required
@require_GET
def index(request, school_slug):
    profile, role = require_location_access(request.user, school_slug)
    if not policy(profile):
        raise Http404
    from .views import _context
    context = _context(request, profile, role, 'lessons')
    context.update(dashboard(request, profile))
    return render(request, 'scheduling/school/rooms.html', context)
