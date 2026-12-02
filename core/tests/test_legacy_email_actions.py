"""Exercise the non-branded enrollment editor through its public admin routes."""
import json

import pytest
from django.urls import reverse

from core.models import AdminAuditLog, SchoolCustomToken, SchoolEmailTemplate
from core.tests.factories import SchoolFactory, SubmissionFactory
from core.tests.test_settings_edge_cases import _owner_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor():
    school = SchoolFactory(feature_flags={'enable_email_branding': False})
    client, member = _owner_client(school)
    return school, client, member


def route(school, action, pk=None):
    args = [school.slug] + ([] if pk is None else [pk])
    return reverse('school_email_template_' + action, args=args)


def test_template_lifecycle_persists_and_audits(editor):
    school, client, member = editor
    data = {'name': ' Welcome ', 'subject': ' Hi {{first_name}} ', 'body': '<p>Hello {{first_name}}</p>'}
    assert client.post(route(school, 'create'), data).status_code == 302
    template = SchoolEmailTemplate.objects.get(school=school)
    assert (template.name, template.subject, template.body, template.is_active) == (
        'Welcome', 'Hi {{first_name}}', data['body'], True)
    page = client.get(route(school, 'edit', template.pk))
    assert page.context['values']['body'] == data['body']
    changed = {'name': 'Follow up', 'subject': 'Next step', 'body': '<p>Updated</p>'}
    assert client.post(route(school, 'edit', template.pk), changed).status_code == 302
    template.refresh_from_db()
    assert (template.name, template.subject, template.body) == tuple(changed.values())
    audit = AdminAuditLog.objects.get(object_id=str(template.pk), extra__name='email_template_updated')
    assert audit.actor_id == member.user_id
    assert audit.changes['subject'] == {'old': 'Hi {{first_name}}', 'new': 'Next step'}
    for action, active in [('delete', False), ('reactivate', True)]:
        assert client.get(route(school, action, template.pk)).status_code == 405
        assert client.post(route(school, action, template.pk)).status_code == 302
        template.refresh_from_db()
        assert template.is_active is active
        assert template.body == changed['body']
        submission = SubmissionFactory(school=school)
        detail = client.get(reverse('school_submission_detail', args=[school.slug, submission.pk]))
        choices = json.loads(detail.context['email_templates_json'])
        assert (template.pk in {choice['id'] for choice in choices}) is active
    assert AdminAuditLog.objects.filter(object_id=str(template.pk), model_label='core.schoolemailtemplate').count() == 4


def test_editor_can_save_maximum_valid_lengths_without_creating_booking_template(editor):
    school, client, member = editor
    member.role = 'editor'
    member.save()
    response = client.post(route(school, 'create'), {'name': 'N' * 120, 'subject': 'S' * 255,
        'body': '<p>Valid message</p>', 'purpose': 'bookings', 'school': SchoolFactory().pk})
    assert response.status_code == 302
    template = SchoolEmailTemplate.objects.get(school=school)
    assert (len(template.name), len(template.subject), template.purpose) == (120, 255, 'enrollment')


@pytest.mark.parametrize('field,value', [('name', ''), ('name', 'x' * 121), ('subject', ''),
                                       ('subject', 'x' * 256), ('body', '<p> </p>')])
@pytest.mark.parametrize('editing', [False, True])
def test_invalid_templates_do_not_write_or_audit(editor, field, value, editing):
    school, client, _ = editor
    template = SchoolEmailTemplate.objects.create(school=school, name='Original', subject='Subject', body='Body')
    before = AdminAuditLog.objects.count()
    data = {'name': 'Changed', 'subject': 'Changed', 'body': 'Changed', field: value}
    response = client.post(route(school, 'edit', template.pk) if editing else route(school, 'create'), data)
    assert response.status_code == 200
    assert field in response.context['errors']
    template.refresh_from_db()
    assert (template.name, template.subject, template.body) == ('Original', 'Subject', 'Body')
    assert SchoolEmailTemplate.objects.filter(school=school).count() == 1
    assert AdminAuditLog.objects.count() == before


@pytest.mark.parametrize('action', ['edit', 'delete', 'reactivate'])
@pytest.mark.parametrize('foreign', [True, False])
def test_cannot_mutate_other_school_or_booking_templates(editor, action, foreign):
    school, client, _ = editor
    template = SchoolEmailTemplate.objects.create(school=SchoolFactory() if foreign else school,
        purpose='enrollment' if foreign else 'bookings', name='Private', subject='Private', body='Private')
    assert client.post(route(school, action, template.pk), {'name': 'Changed', 'subject': 'Changed', 'body': 'Changed'}).status_code == 404
    template.refresh_from_db()
    assert template.name == 'Private' and template.is_active


@pytest.mark.parametrize('action', ['create', 'edit', 'delete', 'reactivate'])
def test_viewer_cannot_change_templates(editor, action):
    school, client, member = editor
    member.role = 'viewer'
    member.save()
    template = SchoolEmailTemplate.objects.create(school=school, name='Original', subject='S', body='B')
    assert client.post(route(school, action, None if action == 'create' else template.pk),
                       {'name': 'Changed', 'subject': 'S', 'body': 'B'}).status_code == 404
    template.refresh_from_db()
    assert template.name == 'Original' and template.is_active


@pytest.mark.parametrize('key,label', [('', 'Label'), ('1bad', 'Label'), ('bad-key', 'Label'),
                                      ('x' * 51, 'Label'), ('teacher', '')])
def test_custom_token_validation(editor, key, label):
    school, client, _ = editor
    response = client.post(reverse('school_custom_token_create', args=[school.slug]), {'key': key, 'label': label})
    assert response.status_code == 302
    assert not SchoolCustomToken.objects.filter(school=school).exists()


@pytest.mark.parametrize('next_url', ['https://example.invalid', '//example.invalid', '/schools/return/'])
def test_token_create_duplicates_and_safe_redirect(editor, next_url):
    school, client, _ = editor
    url = reverse('school_custom_token_create', args=[school.slug])
    data = {'key': ' Teacher ', 'label': 'Teacher', 'next': next_url}
    result = client.post(url, data)
    assert result.url == (next_url if next_url == '/schools/return/' else reverse('school_settings', args=[school.slug]))
    assert client.post(url, {**data, 'label': 'Duplicate'}).status_code == 302
    token = SchoolCustomToken.objects.get(school=school)
    assert (token.key, token.label) == ('teacher', 'Teacher')
    assert AdminAuditLog.objects.filter(extra__name='custom_token_created', object_id=str(school.pk)).count() == 1


def test_token_delete_requires_confirmation_for_active_and_inactive_templates(editor):
    school, client, _ = editor
    token = SchoolCustomToken.objects.create(school=school, key='teacher', label='Teacher')
    active = SchoolEmailTemplate.objects.create(school=school, name='Active', subject='{{teacher}}', body='Hello')
    inactive = SchoolEmailTemplate.objects.create(school=school, name='Inactive', subject='S', body='{{teacher}}', is_active=False)
    SchoolEmailTemplate.objects.create(school=SchoolFactory(), name='Foreign', subject='{{teacher}}', body='Private')
    url = reverse('school_custom_token_delete', args=[school.slug, token.pk])
    response = client.post(url)
    assert response.status_code == 200
    assert {t.pk for t in response.context['affected_templates']} == {active.pk, inactive.pk}
    assert SchoolCustomToken.objects.filter(pk=token.pk).exists()
    assert client.post(url, {'confirm': '1'}).status_code == 302
    assert not SchoolCustomToken.objects.filter(pk=token.pk).exists()
    active.refresh_from_db()
    assert active.subject == '{{teacher}}'
    audit = AdminAuditLog.objects.get(extra__name='custom_token_deleted', object_id=str(school.pk))
    assert audit.extra['deleted_despite_usage'] is True
    assert set(audit.extra['affected_templates']) == {'Active', 'Inactive'}


def test_unused_token_deletion_and_school_scope(editor):
    school, client, member = editor
    foreign = SchoolCustomToken.objects.create(school=SchoolFactory(), key='other', label='Other')
    assert client.post(reverse('school_custom_token_delete', args=[school.slug, foreign.pk]), {'confirm': '1'}).status_code == 404
    token = SchoolCustomToken.objects.create(school=school, key='unused', label='Unused')
    url = reverse('school_custom_token_delete', args=[school.slug, token.pk])
    member.role = 'viewer'
    member.save()
    assert client.post(url).status_code == 404
    member.role = 'editor'
    member.save()
    assert client.post(url).status_code == 302
    assert not SchoolCustomToken.objects.filter(pk=token.pk).exists()
    assert SchoolCustomToken.objects.filter(pk=foreign.pk).exists()
