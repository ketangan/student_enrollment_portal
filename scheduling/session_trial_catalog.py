"""Read-only checkout terms derived from Schedule, never a second editable catalog."""
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db.models import Exists, Max, OuterRef
from django.http import Http404
from django.utils import timezone

from .lesson_models import LessonOccurrence, LessonSeries
from .program_catalog import services, teacher_assignment_filter
from .session_claim_models import TrialSessionClaim


@dataclass(frozen=True)
class SessionTrial:
    series: LessonSeries
    last_day: date
    alternatives: tuple = ()

    @property
    def series_ids(self):
        return [self.series.pk, *(series.pk for series in self.alternatives)]

    @property
    def choice_key(self):
        identity = self.service.program_id if self.profile.school.unified_program_catalog else None
        return (identity or self.series.service_id, self.series.teacher_id, self.series.location_id, self.lesson_duration)

    @property
    def profile(self):
        return self.series.profile

    @property
    def profile_id(self):
        return self.series.profile_id

    @property
    def public_id(self):
        return self.series.public_id

    @property
    def service(self):
        return self.series.service

    @property
    def teacher(self):
        return self.series.teacher

    @property
    def location(self):
        return self.series.location

    @property
    def room(self):
        return self.series.room

    @property
    def lesson_duration(self):
        return self.series.snapshot['duration_minutes']

    @property
    def title(self):
        return f'{self.service.display_name} trial lesson'

    @property
    def fee_cents(self):
        return self.profile.trial_fee_cents

    @property
    def price(self):
        return Decimal(self.fee_cents) / 100

    @property
    def horizon_days(self):
        today = timezone.localdate(timezone=ZoneInfo(self.location.timezone_name))
        return max(0, (self.last_day - today).days)

    notice_hours = 0
    makeup_eligible = False

    def full_clean(self):
        from .room_policy import validate_room
        from .teacher_formats import validate_format
        if not 50 <= self.fee_cents <= 100000:
            raise ValidationError('Configure a valid trial checkout amount.')
        validate_room(self.profile, self.room, self.service)
        validate_format(self.profile, self.teacher, 'trial')


def series_queryset(profile):
    assignment = teacher_assignment_filter(profile)
    return LessonSeries.objects.filter(profile=profile, session_format='trial',
        service__in=services(profile), teacher__is_active=True, teacher__allows_trial=True,
        **assignment).select_related(
            'profile__school', 'service__program', 'teacher', 'location', 'room').distinct()


def open_occurrences(profile):
    claims = TrialSessionClaim.objects.filter(occurrence_id=OuterRef('pk'),
        state__in=TrialSessionClaim.ACTIVE_STATES)
    return LessonOccurrence.objects.filter(series__in=series_queryset(profile),
        student__isnull=True, state='scheduled', starts_at__gt=timezone.now()
    ).annotate(claimed=Exists(claims)).filter(claimed=False)


def choices(profile, *, program_id=None, subject=None, teacher=None, locations=None):
    items = open_occurrences(profile).select_related('series__profile__school',
        'series__service__program', 'series__teacher', 'series__location', 'series__room__location'
    ).order_by('starts_at', 'pk')
    if program_id is not None:
        items = items.filter(series__service__program_id=program_id)
    elif subject:
        items = items.filter(series__service__subject__iexact=subject)
    if teacher:
        items = items.filter(series__teacher=teacher)
    if locations is not None:
        items = items.filter(series__location__in=locations)
    grouped = {}
    for item in items:
        grouped.setdefault(item.series_id, []).append(item)
    result = []
    for rows in grouped.values():
        series = rows[0].series
        last = rows[-1].starts_at.astimezone(ZoneInfo(series.location.timezone_name)).date()
        choice = SessionTrial(series, last)
        try:
            choice.full_clean()
        except ValidationError:
            continue
        result.append(choice)
    return result


def get(profile, public_id):
    # Keep an already-open selection page usable when its last slot is claimed.
    series = series_queryset(profile).filter(public_id=public_id).first()
    if series is None:
        raise Http404
    last = LessonOccurrence.objects.filter(series=series).aggregate(last=Max('starts_at'))['last']
    zone = ZoneInfo(series.location.timezone_name)
    return SessionTrial(series, last.astimezone(zone).date() if last else timezone.localdate(timezone=zone))


def group_choices(items):
    """One instructor choice for matching sessions, without creating catalog records."""
    groups = {}
    for item in items:
        previous = groups.get(item.choice_key)
        groups[item.choice_key] = replace(previous,
            alternatives=(*previous.alternatives, item.series),
            last_day=max(previous.last_day, item.last_day)) if previous else item
    return list(groups.values())


def selection(choice):
    others = [item for item in choices(choice.profile, teacher=choice.teacher)
              if item.choice_key == choice.choice_key and item.series.pk != choice.series.pk]
    return group_choices([choice, *others])[0]
