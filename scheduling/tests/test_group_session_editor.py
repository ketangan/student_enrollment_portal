import json

import pytest
from django.core.exceptions import ValidationError
from django.http import QueryDict

from core.models import AdminAuditLog, Submission
from scheduling import group_session_editor as groups
from scheduling.lesson_models import LessonClosure, LessonStudent, LessonTeacher, LessonAvailability
from scheduling.models import Session, Offering, Reservation, RequestParticipant
from scheduling.session_students import assign_enrollment
from scheduling.tests.test_session_editor import editor, data
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog
from scheduling.tests.test_lessons import music

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('canceled', [False, True])
def test_past_group_uses_disabled_editor(group, canceled):
    from datetime import timedelta
    from django.utils import timezone
    s = group
    groups.save(s.user, s.slug, values(s))
    item = Session.objects.get()
    if canceled:
        item.canceled_at = timezone.now()
    else:
        item.starts_at = timezone.now() - timedelta(days=1)
        item.ends_at = item.starts_at + timedelta(minutes=30)
    item.save()
    route = url(s, 'session_editor_edit', session_format='group', pk=item.pk)
    response = s.client.get(route)
    assert response.status_code == 200 and response.context['read_only']
    assert b'data-save-session' not in response.content
    assert s.client.post(route, values(s, item)).status_code == 400


@pytest.fixture
def group(editor):
    s = editor
    s.config.raw['scheduling']['workflows']['class_setup'] = 'schedule'
    s.profile.native_reservations_enabled = True
    s.profile.save()
    s.teacher.allows_group = True
    s.teacher.save()
    return s


def values(s, session=None, **changes):
    initial = groups.initial_values(s.user, s.profile, session)
    result = data(s, **{**initial, 'name': 'Piano ensemble', 'capacity': '4', 'roster': '[]'})
    if session:
        result['first_date'] = initial['first_date'].isoformat()
        result['start_time'] = initial['start_time'].isoformat()
        result['duration_minutes'] = str(initial['duration_minutes'])
    for key, value in changes.items():
        result.setlist(key, value if isinstance(value, list) else [str(value)])
    return result


def test_new_open_group_and_scoped_modal(group, mailoutbox):
    s = group
    response = s.client.get(url(s, 'session_editor_new', session_format='group'))
    assert response.status_code == 200
    assert b'New group session' in response.content and b'data-group-roster' in response.content
    assert b'type="time"' in response.content and b'Max students' in response.content
    payload = values(s)
    assert groups.save(s.user, s.slug, payload)[0]['saved']
    session = Session.objects.get()
    assert session.display_name == 'Piano ensemble'
    assert not session.is_published and not session.offering.is_published
    assert not Reservation.objects.exists() and not mailoutbox
    groups.save(s.user, s.slug, payload)
    assert Session.objects.count() == 1
    s.config.raw['scheduling']['workflows']['session_editor'] = False
    assert s.client.get(url(s, 'session_editor_new', session_format='group')).status_code == 404


def test_recurring_roster_capacity_and_retries(group, mailoutbox):
    s = group
    payload = values(s, roster=json.dumps([f's:{s.student.pk}']), repeats='weekly', weekdays=['0'])
    groups.save(s.user, s.slug, payload)
    assert Session.objects.count() == 3 and Reservation.objects.count() == 3
    assert RequestParticipant.objects.filter(student=s.student).count() == 3
    assert all(r.quantity == 1 and r.order.total_cents == 0 for r in Reservation.objects.all())
    groups.save(s.user, s.slug, payload)
    assert Reservation.objects.count() == 3 and not mailoutbox
    assert Submission.objects.get().status == 'Enrolled'


def test_calendar_group_occupancy_follows_roster_without_publishing(group):
    from django.db.models import Value
    from scheduling.school_workspace import _agenda_page, _calendar_event
    from scheduling.lesson_models import LessonOccurrence
    s = group
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.get()
    def occupancy():
        sessions = Session.objects.filter(pk=session.pk).annotate(is_camp=Value(False))
        row = _agenda_page((LessonOccurrence.objects.none(), sessions)).object_list[0]
        return _calendar_event(row)['extendedProps']
    props = occupancy()
    assert (props['occupied'], props['capacity'], props['occupancyLabel']) == (1, 4, '1/4')
    reservation = Reservation.objects.get(session=session)
    RequestParticipant.objects.create(request=reservation.workshop_request, name='Second Student', position=2)
    assert occupancy()['sessionTooltip'].endswith('\n' + s.student.name + ', Second Student')
    assert props['openSpots'] and props['occupancyPercent'] == 25
    session.capacity = 1
    session.save(update_fields=['capacity'])
    assert occupancy()['occupancyState'] == 'full'
    assert not occupancy()['openSpots']
    reservation = Reservation.objects.get(session=session)
    reservation.state = 'review'
    reservation.save(update_fields=['state'])
    assert occupancy()['occupancyLabel'] == 'Payment review'
    assert not occupancy()['openSpots']
    reservation.state = 'canceled'
    reservation.save(update_fields=['state'])
    assert occupancy()['occupancyState'] == 'empty'
    assert occupancy()['sessionTooltip'].endswith('\nNo participants')
    session.refresh_from_db()
    assert not session.is_published


@pytest.mark.parametrize('changes', [dict(capacity='0'), dict(capacity='5'), dict(roster='["s:99999"]'),
    dict(roster='["s:1","s:1"]'), dict(roster='invalid'), dict(teacher='9999')])
def test_invalid_input_is_atomic(group, changes):
    s = group
    with pytest.raises(ValidationError):
        groups.save(s.user, s.slug, values(s, **changes))
    assert not Session.objects.exists() and not Offering.objects.exists()


def test_closed_recurring_date_rolls_back_everything(group):
    s = group
    LessonClosure.objects.create(location=s.location, teacher=s.teacher, first_date='2030-01-14', last_date='2030-01-14', reason='Closed')
    with pytest.raises(ValidationError, match='Closed'):
        groups.save(s.user, s.slug, values(s, repeats='weekly', weekdays=['0'], roster=json.dumps([f's:{s.student.pk}'])))
    assert not Session.objects.exists() and not Reservation.objects.exists()


def test_teacher_change_history_single_occurrence_and_roster_removal(group):
    s = group
    groups.save(s.user, s.slug, values(s, repeats='weekly', weekdays=['0'], roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.first()
    teacher = LessonTeacher.objects.create(profile=s.profile, name='Other teacher', allows_group=True)
    teacher.services.add(s.service)
    for old in s.teacher.availability.all():
        LessonAvailability.objects.create(teacher=teacher, location=s.location, weekday=old.weekday,
            start_time=old.start_time, end_time=old.end_time)
    payload = values(s, session, teacher=str(teacher.pk), name='Occurrence title', roster='[]')
    result, _ = groups.save(s.user, s.slug, payload, session.pk)
    assert result['saved']
    session.refresh_from_db()
    assert session.teacher == teacher and session.class_name == 'Occurrence title' and session.series_id
    assert Session.objects.exclude(pk=session.pk).filter(teacher=s.teacher).count() == 2
    assert session.reservations.get().state == 'canceled'
    assert RequestParticipant.objects.filter(student=s.student).count() == 3
    assert AdminAuditLog.objects.filter(changes__before__teacher=s.teacher.pk).exists()


def test_student_conflicts_and_filtered_picker(group):
    from scheduling import session_editor
    s = group
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f's:{s.student.pk}'])))
    with pytest.raises(ValidationError, match='group|reservation|scheduled'):
        session_editor.save(s.user, s.slug, 'private', data(s, 'private', student=s.student.pk))
    endpoint = url(s, 'session_editor_new', session_format='group')
    response = s.client.get(endpoint, dict(mode='students', service=s.service.pk, roster=json.dumps([f's:{s.student.pk}'])))
    assert response.status_code == 200 and response.json()['count'] == 0


def test_stale_editor_rejects_overwrite(group):
    s = group
    groups.save(s.user, s.slug, values(s))
    session = Session.objects.get()
    stale = values(s, session)
    session.capacity = 3
    session.save()
    with pytest.raises(ValidationError, match='changed'):
        groups.save(s.user, s.slug, stale, session.pk)


def test_move_reviews_existing_bookings_and_preserves_series(group):
    s = group
    groups.save(s.user, s.slug, values(s, repeats='weekly', weekdays=['0'], roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.first()
    original = session.starts_at
    payload = values(s, session, start_time='12:00', roster=json.dumps([f's:{s.student.pk}']))
    result, _ = groups.save(s.user, s.slug, payload, session.pk)
    assert 'review' in result
    session.refresh_from_db()
    assert session.starts_at == original
    payload.update(change_token=result['change_token'], review_token=result['review_token'])
    assert groups.save(s.user, s.slug, payload, session.pk)[0]['saved']
    session.refresh_from_db()
    assert session.starts_at != original and session.series_id
    assert session.reservations.get().starts_at == session.starts_at


def test_paid_booking_cannot_be_removed(group):
    s = group
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.get()
    booking = session.reservations.get()
    booking.order.total_cents = 3000
    booking.order.save(update_fields=['total_cents'])
    with pytest.raises(ValidationError, match='cancellation'):
        groups.save(s.user, s.slug, values(s, session, roster='[]'), session.pk)
    booking.refresh_from_db()
    assert booking.state == 'confirmed' and booking.order.total_cents == 3000


def test_unlinked_booking_keeps_capacity_and_cannot_be_guessed(group):
    s = group
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.get()
    RequestParticipant.objects.update(student=None)
    rows = groups.roster(s.profile, session)
    assert rows[0]['key'].startswith('r:') and rows[0]['protected']
    with pytest.raises(ValidationError, match='cancellation'):
        groups.save(s.user, s.slug, values(s, session, roster='[]'), session.pk)
    assert groups.save(s.user, s.slug, values(s, session, roster=json.dumps([rows[0]['key']])), session.pk)[0]['saved']


def test_missing_required_field_retains_student_selection(group):
    s = group
    endpoint = url(s, 'session_editor_new', session_format='group')
    response = s.client.post(endpoint, values(s, teacher='', roster=json.dumps([f's:{s.student.pk}'])))
    assert response.status_code == 400
    assert s.student.name.encode() in response.content
    assert not Session.objects.exists()


def test_options_use_group_teacher_and_room_capacity(group):
    s = group
    endpoint = url(s, 'session_editor_new', session_format='group')
    response = s.client.get(endpoint, {**dict(values(s).items()), 'mode':'options', 'capacity':'5'})
    assert response.status_code == 200
    room = next(row for row in response.json()['rooms'] if row['id'] == s.room.pk)
    assert room['available'] is False
    s.teacher.allows_group = False
    s.teacher.save()
    response = s.client.get(endpoint, {**dict(values(s).items()), 'mode':'options'})
    assert response.json()['teachers'] == []


def test_program_locked_and_enrollment_unchanged(group):
    s = group
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.get()
    payload = values(s, session, service='9999', roster=json.dumps([f's:{s.student.pk}']))
    assert groups.save(s.user, s.slug, payload, session.pk)[0]['saved']
    session.refresh_from_db()
    assert session.lesson_service_id == s.service.pk and Submission.objects.get().status == 'Enrolled'


@pytest.mark.django_db(transaction=True)
def test_concurrent_roster_saves_serialize_capacity(group):
    from concurrent.futures import ThreadPoolExecutor
    from django.db import close_old_connections
    from scheduling.student_enrollment_models import LessonStudentEnrollment
    s = group
    groups.save(s.user, s.slug, values(s, capacity='1'))
    session = Session.objects.get()
    second = LessonStudent.objects.create(household=s.family, name='Another student')
    submission = Submission.objects.create(school=s.profile.school, program=s.service.program, status='Enrolled')
    LessonStudentEnrollment.objects.create(student=second, submission=submission, verified_by=s.user)
    payloads = [values(s, session, capacity='1', roster=json.dumps([f's:{student.pk}'])) for student in (s.student, second)]
    def attempt(payload):
        close_old_connections()
        try:
            return groups.save(s.user, s.slug, payload, session.pk)[0].get('saved', False)
        except ValidationError:
            return False
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, payloads))
    assert outcomes.count(True) == 1
    assert session.reservations.filter(state='confirmed').count() == 1


@pytest.mark.parametrize('repeats,count', [('once', 1), ('weekly', 3), ('biweekly', 2)])
def test_browser_group_post_without_separate_interval(group, repeats, count):
    s = group
    payload = values(s, repeats=repeats, weekdays=['0'], roster=json.dumps([f's:{s.student.pk}']))
    payload.pop('interval_weeks', None)
    response = s.client.post(url(s, 'session_editor_new', session_format='group'), payload)
    assert response.status_code == 200, response.content.decode()
    assert response.json()['saved']
    assert Session.objects.count() == count
    assert Reservation.objects.count() == count
    html = s.client.get(url(s, 'session_editor_new', session_format='group')).content.decode()
    assert 'Repeat every' not in html
    assert 'Every two weeks' in html


def test_group_blur_validation_preserves_roster_and_does_not_write(group, mailoutbox):
    s = group
    payload = values(s, capacity='0', first_date='2029-12-01', roster=json.dumps([f's:{s.student.pk}']), mode='validate')
    response = s.client.get(url(s, 'session_editor_new', session_format='group'), payload)
    assert response.status_code == 200
    assert response.json()['errors']['first_date'][0]['code'] == 'past_date'
    assert 'capacity' in response.json()['errors']
    assert not Session.objects.exists() and not Reservation.objects.exists() and not mailoutbox
    payload.pop('mode')
    response = s.client.post(url(s, 'session_editor_new', session_format='group'), payload)
    assert response.status_code == 400
    assert response.context['group_roster'][0]['key'] == f's:{s.student.pk}'
