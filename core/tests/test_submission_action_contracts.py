"""Portal routes must preserve school scope and produce usable, truthful results."""
import csv
import io
import zipfile
from html.parser import HTMLParser
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, Lead, SchoolProgram, SchoolSession, SubmissionFile
from core.tests.factories import SchoolFactory, SubmissionFactory
from core.tests.test_settings_edge_cases import _owner_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def portal(monkeypatch, settings, tmp_path):
    school = SchoolFactory(default_follow_up_days=4)
    client, member = _owner_client(school)
    raw = {'admin': {'submission_statuses': ['New', 'Contacted', 'Enrolled', 'Closed']},
           'exports': {'roster': {'field_map': {'Name': {'source': 'student_first_name'},
                                              'School': {'value': 'Studio'}}}}}
    config = SimpleNamespace(raw=raw, form={}, forms={}, display_name='Studio')
    monkeypatch.setattr('core.views_school_submissions._safe_load_school_config', lambda slug: config)
    monkeypatch.setattr('core.views_school_submissions.load_school_config', lambda slug: config)
    settings.MEDIA_ROOT = tmp_path
    return school, client, member


def route(school, action, *args):
    return reverse('school_submission_' + action, args=[school.slug, *args])


def attachment(submission, name, data=b'contents'):
    return SubmissionFile.objects.create(submission=submission, field_key='proof', original_name=name,
        file=SimpleUploadedFile('upload.txt', data), size_bytes=len(data))


def test_linked_lead_action_preserves_shared_button_layout(portal):
    school, client, _ = portal
    submission = SubmissionFactory(school=school)
    lead = Lead.objects.create(school=school, name='Linked parent', converted_submission=submission)
    href = reverse('school_lead_detail', args=[school.slug, lead.pk])

    class LinkParser(HTMLParser):
        attributes = None

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == 'a' and attrs.get('href') == href:
                self.attributes = attrs

    response = client.get(route(school, 'detail', submission.pk))
    assert response.status_code == 200
    parser = LinkParser()
    parser.feed(response.content.decode())
    assert parser.attributes is not None
    assert 'dash-action-btn' in parser.attributes['class'].split()
    assert 'display:' not in parser.attributes.get('style', '').replace(' ', '')
    assert client.get(href).status_code == 200


def test_portal_profile_export_filters_and_preserves_csv_values(portal):
    school, client, _ = portal
    SubmissionFactory(school=school, status='New', data={'student_first_name': 'Alice, "A"\nSecond line'})
    SubmissionFactory(school=school, status='Closed', data={'student_first_name': 'Excluded'})
    SubmissionFactory(school=SchoolFactory(), status='New', data={'student_first_name': 'Foreign secret'})
    response = client.get(route(school, 'profile_export', 'roster'), {'status': 'New'})
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.content.decode())))
    assert rows == [['Name', 'School'], ['Alice, "A"\nSecond line', 'Studio']]
    assert 'roster' in response['Content-Disposition']
    assert client.get(route(school, 'profile_export', 'missing')).status_code == 404


def test_bulk_download_contains_only_owned_files_with_unique_names(portal):
    school, client, _ = portal
    own = SubmissionFactory(school=school)
    foreign = SubmissionFactory(school=SchoolFactory())
    attachment(own, 'proof.txt', b'first')
    attachment(own, 'proof.txt', b'second')
    attachment(foreign, 'private.txt', b'foreign secret')
    response = client.post(route(school, 'bulk_download'), {'submission_ids': [own.pk, foreign.pk, 'bad']})
    assert response.status_code == 200 and response['Content-Type'] == 'application/zip'
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist())) == 2
        assert {archive.read(name) for name in archive.namelist()} == {b'first', b'second'}
        assert all(name.startswith(f'submission-{own.school_submission_number or own.pk}/') for name in archive.namelist())


@pytest.mark.parametrize('action', ['bulk_download', 'bulk_print', 'bulk_mark_contacted'])
@pytest.mark.parametrize('selection', ['empty', 'invalid', 'foreign'])
def test_empty_invalid_or_foreign_selections_do_not_expose_or_modify_data(portal, action, selection):
    school, client, _ = portal
    foreign = SubmissionFactory(school=SchoolFactory(), status='New')
    attachment(foreign, 'secret.txt', b'private bytes')
    ids = {'empty': [], 'invalid': ['oops'], 'foreign': [foreign.pk]}[selection]
    response = client.post(route(school, action), {'submission_ids': ids, 'next': '//example.invalid'})
    assert response.status_code == 302
    assert response.url == reverse('school_submissions', args=[school.slug])
    foreign.refresh_from_db()
    assert foreign.status == 'New' and foreign.last_contacted_at is None


def test_download_skips_missing_storage_file_but_keeps_readable_files(portal):
    school, client, _ = portal
    own = SubmissionFactory(school=school)
    attachment(own, 'readable.txt', b'kept')
    missing = attachment(own, 'missing.txt', b'gone')
    missing.file.storage.delete(missing.file.name)
    response = client.post(route(school, 'bulk_download'), {'submission_ids': [own.pk]})
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert len(archive.namelist()) == 1
        assert archive.read(archive.namelist()[0]) == b'kept'


def test_bulk_print_school_scope_escaping_and_limit(portal):
    school, client, _ = portal
    own = SubmissionFactory(school=school, data={'contact_email': '<script>bad</script>@example.com'})
    foreign = SubmissionFactory(school=SchoolFactory(), data={'contact_email': 'private@example.invalid'})
    response = client.post(route(school, 'bulk_print'), {'submission_ids': [own.pk, foreign.pk, 'invalid']})
    assert response.status_code == 200
    assert [row['submission'].pk for row in response.context['rows']] == [own.pk]
    assert b'<script>bad</script>' not in response.content
    assert b'private@example.invalid' not in response.content
    assert client.post(route(school, 'bulk_print'), {'submission_ids': list(range(1, 22))}).status_code == 302


def test_bulk_print_accepts_exactly_twenty_owned_submissions(portal):
    school, client, _ = portal
    items = SubmissionFactory.create_batch(20, school=school)
    response = client.post(route(school, 'bulk_print'), {'submission_ids': [item.pk for item in items]})
    assert response.status_code == 200
    assert {row['submission'].pk for row in response.context['rows']} == {item.pk for item in items}


def test_bulk_contacted_persists_dates_preserves_terminal_status_and_audits(portal):
    school, client, member = portal
    new = SubmissionFactory(school=school, status='New')
    terminal = SubmissionFactory(school=school, status='Enrolled')
    foreign = SubmissionFactory(school=SchoolFactory(), status='New')
    before = timezone.now()
    response = client.post(route(school, 'bulk_mark_contacted'), {'submission_ids': [new.pk, new.pk, terminal.pk, foreign.pk]})
    assert response.status_code == 302
    for item in (new, terminal, foreign):
        item.refresh_from_db()
    assert new.status == 'Contacted' and terminal.status == 'Enrolled'
    assert before <= new.last_contacted_at <= timezone.now()
    assert new.next_follow_up_at == new.last_contacted_at + timedelta(days=4)
    assert foreign.last_contacted_at is None and foreign.status == 'New'
    audits = AdminAuditLog.objects.filter(extra__name='bulk_mark_contacted')
    assert set(audits.values_list('object_id', flat=True)) == {str(new.pk), str(terminal.pk)}
    assert set(audits.values_list('actor_id', flat=True)) == {member.user_id}


def test_inline_status_validation_noop_and_audit(portal):
    school, client, _ = portal
    item = SubmissionFactory(school=school, status='New')
    url = route(school, 'inline_status', item.pk)
    for status in ['unknown', 'New']:
        assert client.post(url, {'new_status': status}).status_code == 302
        item.refresh_from_db()
        assert item.status == 'New'
    assert not AdminAuditLog.objects.filter(extra__name='inline_status_update').exists()
    assert client.post(url, {'new_status': 'Contacted', 'next': '//example.invalid'}).url == reverse('school_submissions', args=[school.slug])
    item.refresh_from_db()
    assert item.status == 'Contacted'
    audit = AdminAuditLog.objects.get(extra__name='inline_status_update', object_id=str(item.pk))
    assert audit.changes['status'] == {'from': 'New', 'to': 'Contacted'}
    foreign = SubmissionFactory(school=SchoolFactory(), status='New')
    assert client.post(route(school, 'inline_status', foreign.pk), {'new_status': 'Contacted'}).status_code == 404


@pytest.mark.parametrize('linked', [False, True])
def test_inline_manual_enrollment_records_override_and_keeps_program_assignment(portal, linked):
    school, client, _ = portal
    program = SchoolProgram.objects.create(school=school, name='Music', code='music') if linked else None
    session = SchoolSession.objects.create(program=program, name='Fall', code='fall') if linked else None
    item = SubmissionFactory(school=school, status='New', program=program, session=session)
    url = route(school, 'inline_status', item.pk)
    for status in ['Enrolled', 'Contacted']:
        assert client.post(url, {'new_status': status}).status_code == 302
        item.refresh_from_db()
        assert item.status == status
        assert (item.program_id, item.session_id) == (program.pk if linked else None, session.pk if linked else None)
        audit = AdminAuditLog.objects.filter(extra__name='inline_status_update', object_id=str(item.pk)).latest('pk')
        assert audit.extra['manual_enrollment_override'] is True
        if linked:
            assert audit.extra['program_code'] == 'music'
            assert audit.extra['session_code'] == str(session.pk)


@pytest.mark.parametrize('action', ['inline_status', 'bulk_mark_contacted'])
def test_status_changes_roll_back_if_audit_fails(portal, monkeypatch, action):
    school, client, _ = portal
    items = [SubmissionFactory(school=school, status='New') for _ in range(2)]
    def fail(**kwargs):
        raise RuntimeError('Audit unavailable')
    monkeypatch.setattr('core.views_school_submissions.log_admin_audit', fail)
    url = route(school, action, items[0].pk) if action == 'inline_status' else route(school, action)
    with pytest.raises(RuntimeError, match='Audit unavailable'):
        client.post(url, {'new_status': 'Contacted', 'submission_ids': [i.pk for i in items]})
    for item in items:
        item.refresh_from_db()
        assert item.status == 'New' and item.last_contacted_at is None


@pytest.mark.parametrize('action', ['profile_export', 'bulk_download', 'bulk_print', 'inline_status', 'bulk_mark_contacted'])
def test_viewer_is_denied_submission_actions(portal, action):
    school, client, member = portal
    member.role = 'viewer'
    member.save()
    item = SubmissionFactory(school=school, status='New')
    args = ['roster'] if action == 'profile_export' else [item.pk] if action == 'inline_status' else []
    url = route(school, action, *args)
    response = client.get(url) if action == 'profile_export' else client.post(url, {'submission_ids': [item.pk], 'new_status': 'Contacted'})
    assert response.status_code == 404
    item.refresh_from_db()
    assert item.status == 'New' and item.last_contacted_at is None
