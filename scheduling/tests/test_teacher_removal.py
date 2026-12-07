from datetime import timedelta

import pytest
from django.utils import timezone

from core.models import School
from scheduling.appointment_models import LessonBooking, LessonBookingOffer
from scheduling.lesson_models import LessonOccurrence, LessonTeacher
from scheduling.models import Offering, SchedulingProfile, Session, VisitProgram, VisitSlot
from scheduling.teacher_removal import review_state, remove_teacher, removal_impact
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


def confirmation(s):
    form = review_state(s.user, s.slug, s.teacher.pk)[-1]
    return {'confirm': 'on', 'revision': form['revision'].value()}


def route(s):
    return url(s, 'teacher_delete', pk=s.teacher.pk)


def test_blocked_sessions_highlight_student_and_recheck_on_post(school_workspace, catalog):
    s = school_workspace
    data = confirmation(s)
    series = book(vars(s))
    page = s.client.get(route(s))
    assert page.status_code == 200
    assert page.context['impact']['count'] == 3
    assert s.student.name.encode() in page.content
    assert b'Review session' in page.content and b'disabled' in page.content
    response = s.client.post(route(s), data)
    assert response.status_code == 400
    assert b'Resolve the highlighted sessions' in response.content
    s.teacher.refresh_from_db()
    assert s.teacher.is_active
    series.occurrences.update(state='canceled')
    assert b'No scheduled sessions will be affected' in s.client.get(route(s)).content


def test_removal_preserves_history_and_hours_unpublishes_offers(school_workspace, catalog):
    s = school_workspace
    series = book(vars(s))
    for index, occurrence in enumerate(series.occurrences.all()):
        occurrence.starts_at = timezone.now()-timedelta(days=index+1, hours=2)
        occurrence.ends_at = occurrence.starts_at+timedelta(hours=1)
        occurrence.save()
    history = list(series.occurrences.values())
    windows = list(s.teacher.availability.values())
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, title='Trial', published=True)
    page = s.client.get(url(s, 'lesson_setup'))
    assert route(s).encode() in page.content
    response = s.client.post(route(s), confirmation(s))
    assert response.status_code == 302
    s.teacher.refresh_from_db()
    offer.refresh_from_db()
    assert not s.teacher.is_active and not offer.published
    assert list(series.occurrences.values()) == history
    assert list(s.teacher.availability.values()) == windows
    assert s.client.get(url(s, 'lesson_setup')).context['teacher_selected'] is None
    assert b'already been removed' in s.client.get(route(s)).content
    assert s.client.post(route(s), {}).status_code == 302


@pytest.mark.parametrize('state, expected', [('scheduled', 3), ('review', 3), ('canceled', 0),
    ('rescheduled', 0), ('skipped', 0), ('expired', 0)])
def test_occurrence_states(school_workspace, catalog, state, expected):
    s = school_workspace
    series = book(vars(s))
    if state == 'rescheduled':
        for item in list(series.occurrences.all()):
            replacement = LessonOccurrence.objects.create(series=series, state='canceled',
                starts_at=item.starts_at+timedelta(days=1), ends_at=item.ends_at+timedelta(days=1))
            item.state, item.replacement = state, replacement
            item.save()
    else:
        series.occurrences.update(state=state)
    assert removal_impact(s.profile, s.teacher)['count'] == expected


def test_pending_trial_hold_and_expiration(school_workspace, catalog):
    s = school_workspace
    series = book(vars(s))
    series.occurrences.update(state='held')
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, title='Trial')
    booking = LessonBooking.objects.create(offer=offer, series=series, contact_name='Parent',
        contact_email='parent@example.invalid', hold_until=timezone.now()+timedelta(minutes=15))
    impact = removal_impact(s.profile, s.teacher)
    assert impact['count'] == 3 and impact['rows'][0]['kind'] == 'Trial'
    booking.hold_until = timezone.now()-timedelta(minutes=1)
    booking.save()
    assert removal_impact(s.profile, s.teacher)['count'] == 0


@pytest.mark.parametrize('published', [True, False])
def test_empty_assigned_group_class_blocks_until_canceled(school_workspace, catalog, published):
    s = school_workspace
    item = Session.objects.create(offering=Offering.objects.create(location=s.location, name='Group'),
        teacher=s.teacher, lesson_service=s.service, starts_at=timezone.now()-timedelta(minutes=10),
        ends_at=timezone.now()+timedelta(minutes=50), capacity=4, is_published=published)
    impact = removal_impact(s.profile, s.teacher)
    assert impact['count'] == 1 and impact['rows'][0]['person'] == '0 occupied seats'
    assert not remove_teacher(s.user, s.slug, s.teacher.pk, confirmation(s))[1]
    item.canceled_at = timezone.now()
    item.save()
    assert removal_impact(s.profile, s.teacher)['count'] == 0


def test_stale_review_and_missing_confirmation_rejected(school_workspace, catalog):
    s = school_workspace
    data = confirmation(s)
    s.teacher.name = 'Updated teacher'
    s.teacher.save()
    assert s.client.post(route(s), data).status_code == 400
    data = confirmation(s)
    data.pop('confirm')
    assert s.client.post(route(s), data).status_code == 400
    assert s.client.post(route(s), {'confirm': 'on'}).status_code == 400
    s.teacher.refresh_from_db()
    assert s.teacher.is_active


def test_authorization_school_isolation_and_flag(school_workspace, catalog):
    s = school_workspace
    other = LessonTeacher.objects.create(name='Other', profile=SchedulingProfile.objects.create(
        school=School.objects.create(slug='other-removal')))
    assert s.client.post(url(s, 'teacher_delete', pk=other.pk), confirmation(s)).status_code == 404
    s.member.role = 'viewer'
    s.member.save()
    assert s.client.get(route(s)).status_code == 404
    assert s.client.post(route(s), {}).status_code == 404
    s.member.role = 'owner'
    s.member.save()
    s.profile.school.unified_program_catalog = False
    s.profile.school.save()
    assert s.client.get(route(s)).status_code == 404


def test_audit_failure_rolls_back_removal(school_workspace, catalog, monkeypatch):
    s = school_workspace
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, title='Trial', published=True)
    def fail(*args, **kwargs):
        raise RuntimeError('audit failed')
    monkeypatch.setattr('scheduling.teacher_removal.audit', fail)
    with pytest.raises(RuntimeError, match='audit failed'):
        remove_teacher(s.user, s.slug, s.teacher.pk, confirmation(s))
    s.teacher.refresh_from_db()
    offer.refresh_from_db()
    assert s.teacher.is_active and offer.published


def test_assigned_visit_requires_resolution(school_workspace, catalog):
    s = school_workspace
    s.teacher.booking_host = s.member
    s.teacher.save()
    offering = Offering.objects.create(location=s.location, name='Studio visit')
    program = VisitProgram.objects.create(offering=offering)
    session = Session.objects.create(offering=offering, starts_at=timezone.now()+timedelta(days=2),
        ends_at=timezone.now()+timedelta(days=2, hours=1), capacity=4)
    slot = VisitSlot.objects.create(program=program, session=session, host=s.member)
    impact = removal_impact(s.profile, s.teacher)
    assert impact['count'] == 1
    assert impact['rows'][0]['url'] == url(s, 'visit_slot_edit', program_pk=program.pk, pk=slot.pk)


def test_unknown_payment_blocks_even_after_hold_expired(school_workspace, catalog):
    from core.payments.models import PaymentAccount, PaymentAttempt, PaymentOrder
    s = school_workspace
    series = book(vars(s))
    series.occurrences.update(state='expired')
    account = PaymentAccount.objects.create(school=s.profile.school, scope='platform_demo')
    order = PaymentOrder.objects.create(school=s.profile.school, purpose='lesson', source_key='removal-test',
        total_cents=3000, deposit_cents=3000, description='Trial')
    offer = LessonBookingOffer.objects.create(profile=s.profile, service=s.service, teacher=s.teacher,
        location=s.location, title='Trial')
    LessonBooking.objects.create(offer=offer, series=series, contact_name='Parent',
        contact_email='parent@example.invalid', order=order, hold_until=timezone.now()-timedelta(minutes=1))
    attempt = PaymentAttempt.objects.create(order=order, account=account, amount_cents=3000,
        state='unknown', expires_at=timezone.now()+timedelta(minutes=30))
    assert removal_impact(s.profile, s.teacher)['count'] == 3
    assert not remove_teacher(s.user, s.slug, s.teacher.pk, confirmation(s))[1]
    attempt.refresh_from_db()
    assert attempt.state == 'unknown'
