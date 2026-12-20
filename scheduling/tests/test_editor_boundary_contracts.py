"""HTTP and persistence boundaries missed by the original editor happy paths."""
import json

import pytest
from django import forms
from django.core.exceptions import ValidationError
from django.http import Http404

from core.models import SchoolAdminMembership, Submission
from core.payments.models import PaymentOrder
from scheduling import group_session_editor as groups, session_editor, room_policy
from scheduling.lesson_models import LessonSeries
from scheduling.models import Room, Session
from scheduling.session_claim_models import TrialSessionClaim
from scheduling.session_editor_forms import SessionEditorForm
from scheduling.tests.test_group_session_editor import group, values
from scheduling.tests.test_session_editor import editor, data
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog
from scheduling.tests.test_lessons import music

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('activated', [False, True])
def test_calendar_links_and_instructor_screen_match_catalog_activation(group, activated):
    s = group
    item = session_editor.save(s.user, s.slug, 'private', data(s, 'private')).occurrences.get()
    s.profile.school.unified_program_catalog = activated
    s.profile.school.save(update_fields=['unified_program_catalog'])
    s.profile.calendar_enabled = True
    s.profile.save(update_fields=['calendar_enabled'])
    s.policy['compact_schedule'] = True
    page = s.client.get(url(s, 'school_schedule'), {'view': 'calendar',
        'range': 'week', 'date': item.starts_at.date().isoformat()})
    assert page.status_code == 200
    events = page.context['schedule_calendar_config']['events']
    event = next(row for row in events if row['id'] == f'lesson-{item.pk}')
    assert bool(event['extendedProps']['editorUrl']) is activated
    assert page.context['calendar_config']['slotCreation'] is activated
    actions = page.context['calendar_ui']['actions']
    assert actions
    for action in actions:
        assert ('/lessons/sessions/' in action['url']) is activated
        assert s.client.get(action['url']).status_code in (200, 302)
    endpoint = url(s, 'session_editor_edit', session_format='private', pk=item.pk)
    assert s.client.get(endpoint).status_code == (200 if activated else 404)
    instructors = s.client.get(url(s, 'lesson_setup'), {'section': 'teachers'})
    assert instructors.status_code == 200
    assert (b'teachers-layout' in instructors.content) is activated
    if activated:
        assert b'data-inline-edit' not in instructors.content
        assert s.client.get(url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk)).status_code == 200


@pytest.mark.parametrize('kind', ['trial', 'private', 'group'])
def test_student_search_rejects_malformed_input_and_unknown_program(group, kind):
    s = group
    endpoint = url(s, 'session_editor_new', session_format=kind)
    empty = s.client.get(endpoint, {'mode': 'students', 'service': 'not-a-program'})
    assert empty.json() == {'count': 0, 'students': [], 'next_page': None}
    bad = s.client.get(endpoint, {'mode': 'students', 'service': s.service.pk, 'page': 'not-a-page'})
    assert bad.status_code == 400 and 'error' in bad.json()
    if kind == 'group':
        for roster in ('{}', '[1]', '["s:1", 2]'):
            assert s.client.get(endpoint, {'mode': 'students', 'service': s.service.pk,
                                          'roster': roster}).status_code == 400


@pytest.mark.parametrize('kind', ['trial', 'private', 'group'])
def test_expired_revision_returns_form_without_losing_selected_student(group, kind):
    s = group
    payload = (values(s, roster=json.dumps([f's:{s.student.pk}'])) if kind == 'group'
               else data(s, kind, student=s.student.pk))
    payload['revision'] = 'invalid-signature'
    response = s.client.post(url(s, 'session_editor_new', session_format=kind), payload)
    assert response.status_code == 400
    assert s.student.name.encode() in response.content
    assert b'expired' in response.content
    assert not Session.objects.exists() and not LessonSeries.objects.exists()


@pytest.mark.parametrize('kind', ['trial', 'private', 'group'])
def test_enrollment_identity_survives_invalid_post_without_assignment(group, kind):
    s = group
    submission = Submission.objects.create(school=s.profile.school, program=s.service.program,
        status='Enrolled', data={'student_name': 'Pending Identity', 'email': 'identity@example.invalid'})
    payload = (values(s, teacher='', roster=json.dumps([f'e:{submission.pk}'])) if kind == 'group'
               else data(s, kind, teacher='', enrollment=submission.pk))
    response = s.client.post(url(s, 'session_editor_new', session_format=kind), payload)
    assert response.status_code == 400
    assert b'Pending Identity' in response.content
    assert not Session.objects.exists() and not LessonSeries.objects.exists()
    submission.refresh_from_db()
    assert submission.status == 'Enrolled'


def test_group_schedule_change_requires_http_review_and_retains_history(group):
    s = group
    groups.save(s.user, s.slug, values(s, roster=json.dumps([f's:{s.student.pk}'])))
    session = Session.objects.get()
    before = session.starts_at
    endpoint = url(s, 'session_editor_edit', session_format='group', pk=session.pk)
    payload = values(s, session, start_time='12:00', roster=json.dumps([f's:{s.student.pk}']))
    response = s.client.post(endpoint, payload)
    assert response.status_code == 200 and b'Review schedule change' in response.content
    session.refresh_from_db()
    assert session.starts_at == before
    payload.update(change_token=response.context['form'].data['change_token'],
                   review_token=response.context['form'].data['review_token'])
    assert s.client.post(endpoint, payload).json()['saved']
    session.refresh_from_db()
    assert session.starts_at != before
    assert session.reservations.get().starts_at == session.starts_at


@pytest.mark.parametrize('roster', ['{}', '[1]', '["bad"]'])
def test_group_rejects_invalid_roster_shapes(group, roster):
    s = group
    with pytest.raises(ValidationError):
        groups.save(s.user, s.slug, values(s, roster=roster))
    assert not Session.objects.exists()


def test_group_rejects_capacity_below_selected_roster_and_reused_payload(group):
    s = group
    payload = values(s, roster=json.dumps([f's:{s.student.pk}']))
    groups.save(s.user, s.slug, payload)
    payload['name'] = 'Changed replay'
    with pytest.raises(ValidationError, match='different details'):
        groups.save(s.user, s.slug, payload)
    # A linked enrollment and student may not represent two seats for one child.
    submission = Submission.objects.get()
    with pytest.raises(ValidationError, match='same student'):
        groups.save(s.user, s.slug, values(s, start_time='12:00',
            roster=json.dumps([f's:{s.student.pk}', f'e:{submission.pk}'])))
    form = groups.GroupSessionForm(values(s, capacity='1',
        roster=json.dumps([f's:{s.student.pk}', f'e:{submission.pk}'])), profile=s.profile, directory=False)
    assert not form.is_valid() and 'capacity' in form.errors


def test_group_requires_school_permission_and_enabled_workflow(group):
    s = group
    s.profile.native_reservations_enabled = False
    s.profile.save()
    with pytest.raises(Http404):
        groups.access(s.user, s.slug)
    s.profile.native_reservations_enabled = True
    s.profile.save()
    SchoolAdminMembership.objects.filter(school=s.profile.school).delete()
    with pytest.raises(Http404):
        groups.access(s.user, s.slug)


def test_session_formats_cannot_be_changed_through_edit_url(editor):
    s = editor
    series = session_editor.save(s.user, s.slug, 'private', data(s, 'private'))
    item = series.occurrences.get()
    assert s.client.get(url(s, 'session_editor_new', session_format='unsupported')).status_code == 404
    assert s.client.get(url(s, 'session_editor_edit', session_format='trial', pk=item.pk)).status_code == 404
    with pytest.raises(ValidationError, match='existing format'):
        session_editor.save(s.user, s.slug, 'trial', data(s), item.pk)


def test_room_selector_metadata_uses_shared_program_catalog(editor):
    s = editor
    s.config.raw['scheduling']['rooms'] = {'enabled': True, 'opens': '08:00', 'closes': '22:00'}
    s.room.programs.add(s.service.program)
    form = forms.Form()
    form.fields['room'] = forms.ModelChoiceField(queryset=Room.objects.filter(location__profile=s.profile))
    form.fields['service'] = forms.ModelChoiceField(queryset=type(s.service).objects.filter(profile=s.profile))
    room_policy.configure_rooms(form, s.profile)
    assert f'data-programs="{s.service.program_id}"' in str(form['room'])
    assert 'data-capacity="4"' in str(form['room'])
    assert f'data-program="{s.service.program_id}"' in str(form['service'])
    del form.fields['service']
    room_policy.configure_rooms(form, s.profile)
    assert s.room.name in str(form['room'])
    s.profile.school.unified_program_catalog = False
    assert room_policy.policy(s.profile) is None


def test_trial_claim_validates_payment_and_student_school(editor):
    s = editor
    TrialSessionClaim().clean()
    item = session_editor.save(s.user, s.slug, 'trial', data(s)).occurrences.get()
    claim = TrialSessionClaim(occurrence=item, student=s.student)
    claim.clean()
    # Unsaved payment evidence is sufficient to exercise model validation;
    # clean must reject its purpose before any persistence is attempted.
    claim.order = PaymentOrder(pk=9876, school=s.profile.school, purpose='reservation')
    with pytest.raises(ValidationError, match='lesson payment order'):
        claim.clean()


@pytest.mark.parametrize('count', [0, 182])
def test_session_planner_rejects_empty_or_excessive_date_sets(editor, monkeypatch, count):
    s = editor
    form = SessionEditorForm(data(s), profile=s.profile, session_format='trial')
    assert form.is_valid(), form.errors
    dates = form.dates()
    monkeypatch.setattr(form, 'dates', lambda: dates * count)
    with pytest.raises(ValidationError, match='one and 181'):
        session_editor.plan(form)


def test_session_signed_scope_and_server_form_validation(editor):
    s = editor
    with pytest.raises(ValidationError, match='expired'):
        session_editor.save(s.user, s.slug, 'trial', data(s, 'private'))
    with pytest.raises(ValidationError):
        session_editor.save(s.user, s.slug, 'trial', data(s, first_date='invalid'))
    assert not LessonSeries.objects.exists()


def test_scheduling_permission_alone_cannot_assign_enrollment_identity(editor):
    s = editor
    submission = Submission.objects.get()
    SchoolAdminMembership.objects.filter(school=s.profile.school).delete()
    with pytest.raises(Http404):
        session_editor.save(s.user, s.slug, 'private', data(s, 'private', enrollment=submission.pk))
    assert not LessonSeries.objects.exists()
