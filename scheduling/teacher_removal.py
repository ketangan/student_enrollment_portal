"""Review and retire a teacher without deleting scheduling or payment history."""
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.payments.models import PaymentAttempt

from .appointment_models import LessonBookingOffer
from .editing import EditRevisionField
from .lesson_models import LessonOccurrence, LessonTeacher
from .lessons import audit, capacity_lessons, digest, lesson_access
from .models import Session, VisitSlot
from .reservations import active_claims
from .views import _context
from .school_navigation import calendar_session_link, workflow_policy


def removal_impact(profile, teacher):
    link_to_calendar = workflow_policy(profile.school)['session_editor']
    now = timezone.now()
    lessons = LessonOccurrence.objects.filter(series__profile=profile, series__teacher=teacher,
        ends_at__gt=now).filter(Q(pk__in=capacity_lessons().values('pk')) | Q(state='review') |
            Q(series__self_bookings__order__attempts__state__in=PaymentAttempt.ACTIVE)).distinct()
    # Empty/draft assigned classes also require an explicit staffing decision.
    classes = Session.objects.filter(teacher=teacher, offering__location__profile=profile,
        canceled_at__isnull=True, ends_at__gt=now)
    visits = VisitSlot.objects.filter(host_id=teacher.booking_host_id, program__offering__location__profile=profile,
        session__canceled_at__isnull=True, session__ends_at__gt=now) if teacher.booking_host_id else VisitSlot.objects.none()
    counts = dict(lessons=lessons.count(), classes=classes.count(), visits=visits.count())
    rows = []
    slug = profile.school.slug
    for item in lessons.select_related('student', 'series__student', 'series__location', 'series__service').prefetch_related(
            'series__self_bookings').order_by('starts_at', 'pk')[:100]:
        series = item.series
        rows.append(dict(kind='Trial' if item.is_trial_session else 'Lesson',
            label=series.snapshot.get('service') or series.service.display_name, person=item.student_display_name,
            when=item.starts_at.astimezone(ZoneInfo(series.location.timezone_name)), status=item.get_state_display(),
            url=calendar_session_link(profile, f'lesson-{item.pk}', item.starts_at, series.location)
                if link_to_calendar else reverse('scheduling:lesson_series', args=[slug, series.public_id]) + f'#lesson-{item.pk}'))
    class_rows = list(classes.select_related('offering__location').order_by('starts_at', 'pk')[:100])
    seats = dict(active_claims().filter(session_id__in=[item.pk for item in class_rows]).values('session_id')
                 .annotate(total=Sum('quantity')).values_list('session_id', 'total'))
    for item in class_rows:
        rows.append(dict(kind='Group class', label=item.offering.name,
            person=f'{seats.get(item.pk, 0)} occupied seats',
            when=item.starts_at.astimezone(ZoneInfo(item.offering.location.timezone_name)),
            status='Published' if item.is_published else 'Draft',
            url=calendar_session_link(profile, f'session-{item.pk}', item.starts_at, item.offering.location)
                if link_to_calendar else reverse('scheduling:school_schedule', args=[slug]) + '?' + urlencode(dict(
                teacher=teacher.pk, date=item.starts_at.astimezone(ZoneInfo(item.offering.location.timezone_name)).date(),
                view='calendar'))))
    for item in visits.select_related('session', 'program__offering__location').order_by('session__starts_at', 'pk')[:100]:
        location = item.program.offering.location
        rows.append(dict(kind='Visit', label=item.program.offering.name, person='Assigned host',
            when=item.session.starts_at.astimezone(ZoneInfo(location.timezone_name)),
            status='Published' if item.session.is_published else 'Draft',
            url=reverse('scheduling:visit_slot_edit', args=[slug, item.program_id, item.pk])))
    from .trial_sessions import enabled
    published = [] if enabled(profile) else list(LessonBookingOffer.objects.filter(profile=profile, teacher=teacher, published=True)
                     .order_by('pk').values('pk', 'title'))
    windows = list(teacher.availability.order_by('pk').values())
    return dict(rows=sorted(rows, key=lambda row: row['when']), count=sum(counts.values()), counts=counts,
        truncated=any(count > 100 for count in counts.values()), offers=published,
        window_count=len(windows), revision=digest(dict(
            teacher={field.attname: field.value_from_object(teacher) for field in teacher._meta.concrete_fields},
            offers=published, windows=windows)))


class RemovalForm(forms.Form):
    confirm = forms.BooleanField(label='Remove this teacher from the active roster and stop offering their times.')

    def __init__(self, data=None, *, profile, teacher, impact):
        super().__init__(data)
        from .terminology import staff_terms
        self.fields['confirm'].label = f"Remove this {staff_terms(profile.school)['singular_lower']} from the active roster and stop offering their times."
        self.fields['revision'] = EditRevisionField(dict(profile=profile.pk, teacher=teacher.pk,
            action='remove_teacher', state=impact['revision']))


def review_state(user, slug, pk, data=None, *, locked=False):
    profile, role = lesson_access(user, slug, 'setup.edit', locked=locked)
    if not profile.school.unified_program_catalog:
        raise Http404
    teachers = LessonTeacher.objects.filter(profile=profile)
    if locked:
        teachers = teachers.select_for_update()
    teacher = get_object_or_404(teachers, pk=pk)
    impact = removal_impact(profile, teacher)
    form = RemovalForm(data, profile=profile, teacher=teacher, impact=impact)
    return profile, role, teacher, impact, form


@transaction.atomic
def remove_teacher(user, slug, pk, data):
    state = review_state(user, slug, pk, data, locked=True)
    profile, _, teacher, impact, form = state
    if not teacher.is_active:
        return state, True
    if form.is_valid():
        if impact['count']:
            from .terminology import staff_terms
            form.add_error(None, f"Resolve the highlighted sessions before deleting this {staff_terms(profile.school)['singular_lower']}.")
        else:
            teacher.is_active = False
            teacher.save(update_fields=['is_active'])
            LessonBookingOffer.objects.filter(pk__in=[offer['pk'] for offer in impact['offers']]).update(published=False)
            audit(user, profile, teacher, 'change', dict(teacher_removed=True, retained_history=True,
                unpublished_offer_ids=[offer['pk'] for offer in impact['offers']]))
            return state, True
    return state, False


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def review(request, school_slug, pk):
    if request.method == 'POST':
        state, removed = remove_teacher(request.user, school_slug, pk, request.POST)
        if removed:
            from .terminology import staff_terms
            messages.success(request, staff_terms(state[0].school)['singular'] + ' removed from the active roster. Historical records are preserved.')
            return redirect('scheduling:lesson_setup', school_slug=school_slug)
    else:
        state = review_state(request.user, school_slug, pk)
    profile, role, teacher, impact, form = state
    context = _context(request, profile, role, 'lessons')
    context.update(removal_teacher=teacher, impact=impact, form=form)
    return render(request, 'scheduling/school/teacher_removal.html', context,
                  status=400 if request.method == 'POST' and form.errors else 200)
