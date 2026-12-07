"""Room editing and impact review using the existing tenant-locked setup writer."""
from zoneinfo import ZoneInfo

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import SchoolProgram
from core.payments.models import PaymentAttempt
from .access import require_location_access
from .appointment_models import LessonBookingOffer
from .editing import EditRevisionField
from .forms import RoomForm
from .lesson_models import LessonOccurrence
from .lessons import capacity_lessons, digest
from .models import SchedulingProfile, Session
from .reservations import active_claims
from .room_policy import policy
from .setup import records, _audit, setup_snapshot
from .school_navigation import calendar_session_link, workflow_policy


def impact(profile, room):
    link_to_calendar = workflow_policy(profile.school)['session_editor']
    now = timezone.now()
    lessons = LessonOccurrence.objects.filter(series__profile=profile, series__room=room,
        ends_at__gt=now).filter(Q(pk__in=capacity_lessons().values('pk')) | Q(state='review') |
            Q(series__self_bookings__order__attempts__state__in=PaymentAttempt.ACTIVE)).distinct()
    sessions = Session.objects.filter(room=room, canceled_at__isnull=True, ends_at__gt=now)
    claims = active_claims().filter(room=room, ends_at__gt=now, session__isnull=True)
    from .trial_sessions import enabled
    offers = LessonBookingOffer.objects.none() if enabled(profile) else LessonBookingOffer.objects.filter(
        profile=profile, room=room, published=True)
    # A room may also be committed by a party request or recurring reservation.
    parties = room.party_requests.filter(status__in=['pending', 'reviewed'])
    from .models import ReservationOccurrence
    occurrences = ReservationOccurrence.objects.filter(room=room, ends_at__gt=now,
        reservation__in=active_claims())
    rows = []
    schedule = reverse('scheduling:school_schedule', args=[profile.school.slug])
    for item in lessons.select_related('student', 'series__student', 'series__service', 'series__location').order_by('starts_at', 'pk')[:100]:
        rows.append(dict(label=item.series.snapshot.get('service') or item.series.service.display_name,
            person=item.student_display_name, when=item.starts_at,
            url=calendar_session_link(profile, f'lesson-{item.pk}', item.starts_at, item.series.location)
                if link_to_calendar else reverse('scheduling:lesson_series', args=[profile.school.slug, item.series.public_id])))
    for item in sessions.select_related('offering').order_by('starts_at', 'pk')[:100]:
        rows.append(dict(label=item.offering.name, person=f'{item.capacity} student places', when=item.starts_at,
            url=calendar_session_link(profile, f'session-{item.pk}', item.starts_at, room.location)
                if link_to_calendar else schedule + f'?view=calendar&room={room.pk}&date={timezone.localdate(item.starts_at, ZoneInfo(room.location.timezone_name))}'))
    for offer in offers.select_related('service')[:100]:
        rows.append(dict(label=offer.title, person='Published booking configuration', url=schedule))
    counts = [lessons.count(), sessions.count(), claims.count(), offers.count(), parties.count(), occurrences.count()]
    return dict(count=sum(counts), rows=rows, truncated=any(n > 100 for n in counts),
        other_count=counts[2] + counts[4] + counts[5], lessons=lessons, sessions=sessions, offers=offers)


class ManagedRoomForm(RoomForm):
    class Meta(RoomForm.Meta):
        fields = ['name', 'location', 'capacity', 'programs', 'equipment']
        labels = {'name': 'Room name', 'capacity': 'Max students', 'programs': 'Set up for', 'equipment': 'Equipment'}
        widgets = {'programs': forms.CheckboxSelectMultiple()}

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, profile=profile, **kwargs)
        self.profile = profile
        self.fields['programs'].queryset = SchoolProgram.objects.filter(school=profile.school, is_deleted=False).filter(
            Q(is_active=True) | Q(scheduling_rooms=self.instance) if self.instance.pk else Q(is_active=True)).distinct()
        self.fields['programs'].label_from_instance = lambda p: p.name
        self.fields['programs'].required = not self.instance.pk or self.instance.programs.exists()
        locations = list(self.fields['location'].queryset[:2])
        if len(locations) == 1:
            self.initial['location'] = locations[0].pk
            self.fields['location'].disabled = True
            self.fields['location'].widget = forms.HiddenInput()
        if not self.instance.pk:
            self.initial.setdefault('capacity', 2)

    def clean(self):
        data = super().clean()
        if not self.instance.pk or self.errors:
            return data
        if not self.instance.is_active:
            raise forms.ValidationError('This room has been removed. Reload the room list.')
        programs = {p.pk for p in data['programs']}
        current = set(self.instance.programs.values_list('pk', flat=True))
        if programs != current:
            usage = impact(self.profile, self.instance)
            incompatible = usage['lessons'].exclude(series__service__program_id__in=programs).exists()
            incompatible |= usage['sessions'].exclude(lesson_service__program_id__in=programs).exists()
            incompatible |= usage['offers'].exclude(service__program_id__in=programs).exists()
            if incompatible:
                raise forms.ValidationError('Upcoming sessions or published trials use another program. Reassign them before changing this room. Review the room schedule for details.')
        return data


class RemovalForm(forms.Form):
    confirm = forms.BooleanField(label='Remove this room from new scheduling. Keep its history.')


def review_state(user, slug, pk, data=None, *, lock=False):
    profile, role = require_location_access(user, slug, 'setup.edit')
    if not policy(profile):
        raise Http404
    if lock:
        SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
        profile, role = require_location_access(user, slug, 'setup.edit')
    room = get_object_or_404(records(profile, 'rooms'), pk=pk, is_active=True)
    usage = impact(profile, room)
    form = RemovalForm(data)
    form.fields['revision'] = EditRevisionField(dict(profile=profile.pk, room=room.pk,
        state=digest(dict(name=room.name, capacity=room.capacity, equipment=room.equipment,
            programs=list(room.programs.order_by('pk').values_list('pk', flat=True))))))
    return profile, role, room, usage, form


@transaction.atomic
def remove(user, slug, pk, data):
    state = review_state(user, slug, pk, data, lock=True)
    profile, _, room, usage, form = state
    if form.is_valid():
        if usage['count']:
            form.add_error(None, 'Resolve all schedule impacts before removing this room.')
        else:
            before = setup_snapshot(room)
            room.is_active = False
            room.save(update_fields=['is_active'])
            _audit(user, profile, room, before, 'change')
            return state, True
    return state, False


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def delete(request, school_slug, pk):
    if request.method == 'POST':
        state, removed = remove(request.user, school_slug, pk, request.POST)
        if removed:
            messages.success(request, 'Room removed. Historical records are preserved.')
            return redirect('scheduling:school_rooms', school_slug=school_slug)
    else:
        state = review_state(request.user, school_slug, pk)
    profile, role, room, usage, form = state
    from .views import _context
    context = _context(request, profile, role, 'lessons')
    context.update(room=room, impact=usage, form=form, room_management=True)
    return render(request, 'scheduling/school/room_removal.html', context,
        status=400 if request.method == 'POST' and form.errors else 200)
