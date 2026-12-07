from datetime import time

import pytest
from django.core.exceptions import ValidationError
from django.http import QueryDict

from core.models import Submission
from core.payments.models import PaymentOrder
from scheduling import session_editor
from scheduling.lesson_models import LessonClosure, LessonSeries
from scheduling.session_editor_forms import SessionEditorForm
from scheduling.student_enrollment_models import LessonStudentEnrollment
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('kind', ['trial', 'private'])
@pytest.mark.parametrize('state', ['past', 'canceled'])
def test_history_opens_same_form_read_only_and_rejects_writes(editor, kind, state):
    from datetime import timedelta
    from django.utils import timezone
    s = editor
    series = session_editor.save(s.user, s.slug, kind, data(s, kind, student=s.student.pk))
    item = series.occurrences.get()
    if state == 'past':
        item.starts_at = timezone.now() - timedelta(days=1)
        item.ends_at = item.starts_at + timedelta(minutes=30)
    else:
        item.state = 'canceled'
    item.save()
    s.teacher.is_active = False
    s.teacher.save()
    route = url(s, 'session_editor_edit', session_format=kind, pk=item.pk)
    response = s.client.get(route)
    assert response.status_code == 200
    assert response.context['read_only']
    assert response.context['selected_student'] == s.student
    assert s.teacher.name.encode() in response.content
    assert b'data-save-session' not in response.content
    assert b'Cancel session' not in response.content
    assert all(field.disabled for field in response.context['form'].fields.values())
    assert s.client.post(route, data(s, kind)).status_code == 400
    assert s.client.get(route, {'mode': 'options'}).status_code == 400
    assert LessonSeries.objects.count() == 1
    s.profile.calendar_enabled = True
    s.profile.save(update_fields=['calendar_enabled'])
    from zoneinfo import ZoneInfo
    date = item.starts_at.astimezone(ZoneInfo(s.location.timezone_name)).date().isoformat()
    response = s.client.get(url(s, 'school_schedule'), {'view': 'calendar', 'range': 'week', 'date': date})
    events = response.context['schedule_calendar_config']['events']
    event = next(row for row in events if row['id'] == f'lesson-{item.pk}')
    assert event['extendedProps']['editorUrl'] == route
    assert f'data-calendar-event-id="lesson-{item.pk}"' in event['extendedProps']['agendaHtml']


def test_review_links_focus_exact_calendar_occurrence(editor):
    from urllib.parse import parse_qs, urlsplit
    from scheduling.teacher_removal import removal_impact
    from scheduling.room_management import impact
    s = editor
    series = session_editor.save(s.user, s.slug, 'trial', data(s))
    item = series.occurrences.get()
    for result in (removal_impact(s.profile, s.teacher), impact(s.profile, s.room)):
        target = result['rows'][0]['url']
        query = parse_qs(urlsplit(target).query)
        assert query['focus'] == [f'lesson-{item.pk}']
        assert query['view'] == ['calendar']
        assert query['range'] == ['week']
    s.config.raw['scheduling']['workflows']['session_editor'] = False
    assert '/lessons/series/' in removal_impact(s.profile, s.teacher)['rows'][0]['url']


@pytest.fixture
def editor(school_workspace, catalog):
    s = school_workspace
    for key in ('optional_features', 'teacher_self_service', 'direct_enrollment', 'enrollment_linking'):
        s.policy.pop(key, None)
    s.config.raw['scheduling']['workflows'] = {'session_editor': True, 'optional_features': ['recurring_lessons'], 'lesson_changes': 'single'}
    s.teacher.allows_trial = True
    s.teacher.save()
    submission = Submission.objects.create(school=s.profile.school, program=catalog, status='Enrolled')
    LessonStudentEnrollment.objects.create(student=s.student, submission=submission, verified_by=s.user)
    return s


def data(s, kind='trial', **changes):
    values = {**s.data, 'student': '', 'repeats': 'once', 'duration_minutes': '30',
        'revision': session_editor.revision_token(s.user, s.profile, kind)}
    values.update(changes)
    result = QueryDict('', mutable=True)
    for key, value in values.items():
        result.setlist(key, value if isinstance(value, list) else [str(value)])
    return result


@pytest.mark.parametrize('kind', ['trial', 'private'])
def test_calendar_slot_prefills_without_saving(editor, kind):
    s = editor
    from django.urls import reverse
    response = s.client.get(reverse('scheduling:session_editor_new', args=[s.slug, kind]),
        {'start': '2030-01-07T12:30'})
    assert response.status_code == 200
    assert str(response.context['form']['first_date'].value()) == '2030-01-07'
    assert response.context['form']['start_time'].value() == time(12, 30)
    assert not LessonSeries.objects.exists()


def test_open_trial_atomic_recurrence_and_retry(editor, mailoutbox):
    s = editor
    values = data(s, repeats='weekly', weekdays=['0', '2'])
    series = session_editor.save(s.user, s.slug, 'trial', values)
    assert series.occurrences.count() == 5
    assert series.student is None and not series.occurrences.exclude(student=None).exists()
    assert session_editor.save(s.user, s.slug, 'trial', values).pk == series.pk
    assert not PaymentOrder.objects.exists() and not mailoutbox
    values['duration_minutes'] = '60'
    with pytest.raises(ValidationError, match='already saved'):
        session_editor.save(s.user, s.slug, 'trial', values)


def test_trial_student_per_occurrence_and_private_series(editor):
    s = editor
    trial = session_editor.save(s.user, s.slug, 'trial', data(s, student=s.student.pk))
    assert trial.student_id is None and trial.occurrences.get().student_id == s.student.pk
    values = data(s, repeats='weekly', weekdays=['0'], student=s.student.pk)
    form = SessionEditorForm(values, profile=s.profile, session_format='trial')
    assert not form.is_valid() and 'student' in form.errors
    private = session_editor.save(s.user, s.slug, 'private', data(s, 'private', start_time='12:00',
        repeats='weekly', weekdays=['0'], student=s.student.pk))
    assert private.student_id == s.student.pk and private.occurrences.count() == 3


def test_closed_date_rejects_entire_series(editor):
    s = editor
    LessonClosure.objects.create(location=s.location, teacher=s.teacher, first_date='2030-01-14', last_date='2030-01-14', reason='Closed')
    with pytest.raises(ValidationError, match='Closed'):
        session_editor.save(s.user, s.slug, 'private', data(s, 'private', repeats='weekly', weekdays=['0']))
    assert not LessonSeries.objects.exists()


def test_shared_modal_and_enrolled_picker(editor):
    s = editor
    route = url(s, 'session_editor_new', session_format='trial')
    response = s.client.get(route)
    assert response.status_code == 200
    assert b'data-lesson-session-editor' in response.content
    assert b'New trial session' in response.content and b'data-repeat-only' in response.content
    assert b'type="radio"' in response.content and b'Piano Lessons' in response.content
    response = s.client.get(route, {'mode': 'students', 'service': s.service.pk})
    assert response.status_code == 200
    assert response.json()['students'] == [{'id': s.student.pk, 'name': s.student.name, 'email': s.family.email}]
    response = s.client.post(route, dict(data(s).lists()))
    assert response.status_code == 200 and response.json()['saved']


def test_edit_replaces_single_occurrence_preserves_history(editor):
    s = editor
    series = session_editor.save(s.user, s.slug, 'private', data(s, 'private', repeats='weekly', weekdays=['0']))
    item = series.occurrences.first()
    page = s.client.get(url(s, 'session_editor_edit', session_format='private', pk=item.pk))
    assert page.status_code == 200
    assert f'value="{s.room.pk}" selected' in str(page.context['form']['room'])
    values = data(s, 'private', start_time='12:00', revision=session_editor.revision_token(s.user, s.profile, 'private', item))
    replacement = session_editor.save(s.user, s.slug, 'private', values, item.pk)
    item.refresh_from_db()
    assert item.state == 'rescheduled' and item.replacement_id == replacement.occurrences.get().pk
    assert series.occurrences.filter(state='scheduled').count() == 2
    assert replacement.start_time == time(12)


def test_disabled_school_and_unavailable_teacher(editor):
    s = editor
    route = url(s, 'session_editor_new', session_format='private')
    s.teacher.availability.all().delete()
    response = s.client.get(route, {**dict(data(s, 'private').items()), 'mode': 'options'})
    assert response.json()['teachers'][0]['available'] is False
    s.config.raw['scheduling']['workflows']['session_editor'] = False
    assert s.client.get(route).status_code == 404


def test_invalid_student_and_foreign_teacher_rejected(editor):
    s = editor
    route = url(s, 'session_editor_new', session_format='private')
    assert s.client.post(route, dict(data(s, 'private', student='not-an-id').lists())).status_code == 400
    assert s.client.post(route, dict(data(s, 'private', teacher='999999').lists())).status_code == 400
    assert not LessonSeries.objects.exists()


def test_changed_edit_revision_rejected(editor):
    s = editor
    series = session_editor.save(s.user, s.slug, 'private', data(s, 'private'))
    item = series.occurrences.get()
    values = data(s, 'private', revision=session_editor.revision_token(s.user, s.profile, 'private', item))
    item.version += 1
    item.save(update_fields=['version'])
    with pytest.raises(ValidationError, match='changed'):
        session_editor.save(s.user, s.slug, 'private', values, item.pk)


def test_calendar_actions_and_occurrence_use_modal(editor):
    s = editor
    s.profile.calendar_enabled = True
    s.profile.save(update_fields=['calendar_enabled'])
    session_editor.save(s.user, s.slug, 'private', data(s, 'private'))
    response = s.client.get(url(s, 'school_schedule'), {'view': 'calendar', 'date': '2030-01-07'})
    assert response.status_code == 200
    actions = response.context['calendar_ui']['actions']
    assert next(a for a in actions if '/sessions/private/new/' in a['url'])['editor']
    assert response.context['schedule_calendar_config']['events'][0]['extendedProps']['editorUrl']
    response = s.client.get(url(s, 'school_calendar_events'), {'start': '2030-01-07', 'end': '2030-01-14'})
    assert response.status_code == 200


def test_enrollment_permission_required_for_student_search(editor):
    from core.models import SchoolAdminMembership
    s = editor
    SchoolAdminMembership.objects.filter(school=s.profile.school, user=s.user).delete()
    response = s.client.get(url(s, 'session_editor_new', session_format='private'), {'mode': 'students', 'service': s.service.pk})
    assert response.status_code in (403, 404, 302)


def test_open_session_cancellation_uses_existing_review(editor):
    s = editor
    series = session_editor.save(s.user, s.slug, 'trial', data(s))
    item = series.occurrences.get()
    route = url(s, 'lesson_cancel', pk=item.pk)
    values = {'scope': 'one', 'origin': 'studio', 'reason': 'No longer needed', 'action': 'preview'}
    response = s.client.post(route, values, HTTP_X_CALENDAR_EDITOR='1')
    assert response.status_code == 200 and response.context['token']
    values.update(action='confirm', preview_token=response.context['token'])
    response = s.client.post(route, values, HTTP_X_CALENDAR_EDITOR='1')
    assert response.status_code == 200 and response.json()['saved']
    item.refresh_from_db()
    assert item.state == 'canceled'


def test_recurrence_query_count_does_not_grow_per_occurrence(editor):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    s = editor
    counts = []
    for end in ('2030-01-14', '2030-05-27'):
        form = SessionEditorForm(data(s, repeats='weekly', weekdays=['0'], last_date=end),
            profile=s.profile, session_format='trial')
        assert form.is_valid()
        with CaptureQueriesContext(connection) as queries:
            session_editor.plan(form)
        counts.append(len(queries))
    assert counts[0] == counts[1]


@pytest.mark.parametrize('kind', ['trial', 'private'])
def test_new_form_defaults_and_optional_student_end_date(editor, kind):
    s = editor
    route = url(s, 'session_editor_new', session_format=kind)
    response = s.client.get(route)
    form = response.context['form']
    assert form['service'].value() == form.fields['service'].queryset.first().pk
    assert b'>End date</label>' in response.content
    assert b'Repeat through' not in response.content and b'On a date' not in response.content
    values = data(s, kind, last_date='', interval_weeks='', student='')
    assert s.client.post(route, dict(values.lists())).json()['saved']


@pytest.mark.parametrize('kind', ['trial', 'private'])
def test_enrolled_application_without_scheduling_link_can_be_selected(editor, kind):
    s = editor
    submission = Submission.objects.create(school=s.profile.school, program=s.service.program,
        status='Enrolled', data={'student_name': 'New Enrolled Student', 'parent_email': 'parent@example.invalid'})
    route = url(s, 'session_editor_new', session_format=kind)
    result = s.client.get(route, {'mode':'students', 'service':s.service.pk}).json()
    assert result['count'] == 2
    assert {'id':'', 'enrollment':submission.pk, 'name':'New Enrolled Student',
        'email':'parent@example.invalid'} in result['students']
    values = data(s, kind, enrollment=submission.pk)
    response = s.client.post(route, dict(values.lists()))
    assert response.status_code == 200 and response.json()['saved']
    link = LessonStudentEnrollment.objects.get(submission=submission)
    item = LessonSeries.objects.get().occurrences.get()
    assert item.assigned_student_id == link.student_id
    assert link.student.household.email == 'parent@example.invalid'
    assert s.client.post(route, dict(values.lists())).json()['saved']
    assert LessonStudentEnrollment.objects.filter(submission=submission).count() == 1


def test_enrollment_conflicts_roll_back_identity_and_reject_changed_program(editor):
    s = editor
    submission = Submission.objects.create(school=s.profile.school, program=s.service.program,
        status='Enrolled', data={'student_name':'New Student'})
    values = data(s, enrollment=submission.pk, repeats='weekly', weekdays=['0'])
    form = SessionEditorForm(values, profile=s.profile, session_format='trial')
    assert not form.is_valid() and 'student' in form.errors
    LessonClosure.objects.create(location=s.location, teacher=s.teacher,
        first_date='2030-01-07', last_date='2030-01-07', reason='Closed')
    with pytest.raises(ValidationError, match='Closed'):
        session_editor.save(s.user, s.slug, 'private', data(s, 'private', enrollment=submission.pk))
    assert not LessonStudentEnrollment.objects.filter(submission=submission).exists()
    submission.status = 'Waitlisted'
    submission.save()
    form = SessionEditorForm(data(s, enrollment=submission.pk), profile=s.profile, session_format='trial')
    assert not form.is_valid() and 'enrollment' in form.errors


@pytest.mark.parametrize('kind,default', [('trial', 30), ('private', 60)])
def test_standard_time_duration_controls_create_and_edit(editor, kind, default):
    s = editor
    response = s.client.get(url(s, 'session_editor_new', session_format=kind))
    form = response.context['form']
    assert form.fields['start_time'].widget.input_type == 'time'
    assert form.fields['duration_minutes'].widget.input_type == 'number'
    assert form['duration_minutes'].value() == default
    assert 'min="10"' in str(form['duration_minutes']) and 'max="180"' in str(form['duration_minutes'])
    values = data(s, kind, start_time='10:17:25', duration_minutes='47')
    series = session_editor.save(s.user, s.slug, kind, values)
    item = series.occurrences.get()
    page = s.client.get(url(s, 'session_editor_edit', session_format=kind, pk=item.pk))
    assert 'value="10:17:25"' in str(page.context['form']['start_time'])
    assert page.context['form']['duration_minutes'].value() == 47
    assert page.context['form'].fields['start_time'].widget.input_type == 'time'
    assert page.context['form'].fields['duration_minutes'].widget.input_type == 'number'
    changed = data(s, kind, start_time='12:23', duration_minutes='38',
        revision=session_editor.revision_token(s.user, s.profile, kind, item))
    replacement = session_editor.save(s.user, s.slug, kind, changed, item.pk)
    assert replacement.start_time == time(12, 23)
    assert replacement.snapshot['duration_minutes'] == 38


@pytest.mark.parametrize('kind', ['trial', 'private'])
@pytest.mark.parametrize('changes,field', [({'duration_minutes':'9'}, 'duration_minutes'),
    ({'duration_minutes':'181'}, 'duration_minutes'), ({'duration_minutes':'30.5'}, 'duration_minutes'),
    ({'start_time':'25:00'}, 'start_time'), ({'start_time':''}, 'start_time')])
def test_time_duration_validation_unchanged(editor, kind, changes, field):
    form = SessionEditorForm(data(editor, kind, **changes), profile=editor.profile, session_format=kind)
    assert not form.is_valid() and field in form.errors


@pytest.mark.parametrize('kind', ['trial', 'private', 'group'])
@pytest.mark.parametrize('case,field,message', [
    ('past', 'first_date', "Can't start in the past"),
    ('reversed', 'last_date', 'on or after the start date'),
    ('distant', 'last_date', '180 days from today')])
def test_session_date_errors_identify_the_field(editor, kind, case, field, message):
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from django.utils import timezone
    s = editor
    s.teacher.allows_group = True
    s.teacher.save()
    today = timezone.localdate(timezone=ZoneInfo(s.location.timezone_name))
    first, last = today + timedelta(days=1), today + timedelta(days=10)
    if case == 'past':
        first = today - timedelta(days=30)
    elif case == 'reversed':
        last = today
    else:
        last = today + timedelta(days=181)
    form = SessionEditorForm(data(s, first_date=first, last_date=last, repeats='weekly', weekdays=['0']),
        profile=s.profile, session_format=kind)
    assert not form.is_valid()
    assert message in ' '.join(form.errors[field])


@pytest.mark.parametrize('kind', ['trial', 'private'])
def test_blur_validation_is_read_only_and_works_with_missing_teacher(editor, kind, mailoutbox):
    s = editor
    values = data(s, kind, first_date='2029-12-01', teacher='', mode='validate')
    response = s.client.get(url(s, 'session_editor_new', session_format=kind), values)
    assert response.status_code == 200
    result = response.json()
    assert result['errors']['first_date'][0]['code'] == 'past_date'
    assert 'teacher' in result['errors']
    assert result['date_limits']['today'] == '2030-01-01'
    assert not LessonSeries.objects.exists() and not mailoutbox


@pytest.mark.parametrize('zone,today', [('America/Los_Angeles','2029-12-31'), ('Asia/Tokyo','2030-01-01')])
def test_picker_limits_follow_location_not_utc(editor, monkeypatch, zone, today):
    from datetime import datetime, timezone as dt_timezone
    from django.utils import timezone
    s = editor
    monkeypatch.setattr(timezone, 'now', lambda: datetime(2030,1,1,1,tzinfo=dt_timezone.utc))
    s.location.timezone_name = zone
    s.location.save()
    form = SessionEditorForm(data(s, teacher=''), profile=s.profile, session_format='trial')
    assert form.date_limits['today'] == today
    assert form.fields['first_date'].widget.attrs['min'] == today
    assert form.fields['last_date'].widget.attrs['min'] == '2030-01-07'


def test_today_past_time_validated_without_other_required_fields(editor):
    s = editor
    form = SessionEditorForm(data(s, first_date='2030-01-01', start_time='00:01', teacher=''),
        profile=s.profile, session_format='trial')
    assert not form.is_valid()
    assert form.errors.as_data()['start_time'][0].code == 'past_time'
