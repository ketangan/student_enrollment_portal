from copy import deepcopy
from unittest.mock import patch

import pytest
from django.test import Client
from django.urls import reverse

from core.models import BroadcastMessage, BroadcastRecipient, SchoolAdminMembership, Submission
from core.tests.factories import SchoolFactory, UserFactory
from core.tests.test_broadcast_tags import audience, compose
from core.views_broadcast import _build_audience


def test_exclusions_and_added_contacts_match_preview_and_delivery(client, audience):
    school, monday, _, students = audience
    response = compose(client, school, [monday], extra_emails=['CAMERON@example.invalid', 'avery@example.invalid'],
                       excluded_emails=['AVERY@example.invalid'])
    assert response.status_code == 302
    preview = client.get(response.url)
    assert {r['email'].lower() for r in preview.context['recipients']} == {'blake@example.invalid', 'cameron@example.invalid'}
    restored = client.get(reverse('school_broadcast', args=[school.slug]))
    assert restored.context['form']['recipient_edits']['excluded_emails'] == ['avery@example.invalid']
    with patch('core.views_broadcast.send_admin_message', return_value=True) as send:
        client.post(response.url, {'preview_token': preview.context['preview_token']})
    assert send.call_count == 2
    assert {c.kwargs['to_email'].lower() for c in send.call_args_list} == {'blake@example.invalid', 'cameron@example.invalid'}
    assert students[0].tags.filter(pk=monday.pk).exists()


def test_manual_only_address_is_validated_deduplicated_and_protected(client, audience):
    school, *_ = audience
    # Explicitly exercise manual-only composition without a source checkbox.
    response = client.post(reverse('school_broadcast', args=[school.slug]), {
        'subject':'Notice', 'body':'Hello', 'extra_emails':['new@example.invalid', 'NEW@example.invalid']})
    assert response.status_code == 302
    draft = deepcopy(client.session['broadcast_draft'])
    preview = client.get(response.url)
    assert len(preview.context['recipients']) == 1
    assert preview.context['recipients'][0]['source'] == 'manual'
    with patch('core.views_broadcast.send_admin_message', return_value=True) as send:
        client.post(response.url, {'preview_token':preview.context['preview_token']})
        session = client.session; session['broadcast_draft'] = draft; session.save()
        client.post(response.url, {'preview_token':preview.context['preview_token']})
    assert send.call_count == 1
    assert BroadcastRecipient.objects.get().source == 'manual'


@pytest.mark.parametrize('field,value', [('extra_emails','not an email'), ('excluded_emails','bad\r\nemail')])
def test_invalid_edits_fail_closed(client, audience, field, value):
    school, monday, *_ = audience
    response = compose(client, school, [monday], **{field:[value]})
    assert response.status_code == 200 and response.context['errors']
    assert 'broadcast_draft' not in client.session


def test_excluded_address_cannot_remain_in_cc(client, audience):
    school, monday, *_ = audience
    response = compose(client, school, [monday], excluded_emails=['avery@example.invalid'], cc_email='AVERY@example.invalid')
    assert response.context['errors']


def test_shared_household_removed_once_and_suggestion_is_school_scoped(client, audience):
    school, monday, _, students = audience
    students[1].data['contact_email'] = 'AVERY@example.invalid'
    students[1].save()
    recipients, _ = _build_audience(school, False, True, {}, {'tags':[monday.pk], 'excluded_emails':['avery@example.invalid']})
    assert recipients == []
    foreign = SchoolFactory()
    Submission.objects.create(school=foreign, data={'student_name':'Avery Foreign', 'contact_email':'foreign@example.invalid'})
    response = client.get(reverse('school_broadcast_contacts', args=[school.slug]), {'q':'Avery'})
    assert response.status_code == 200
    assert [r['email'].lower() for r in response.json()['contacts']] == ['avery@example.invalid']
    assert b'foreign@example.invalid' not in response.content
    response = client.get(reverse('school_broadcast_contacts', args=[school.slug]), {'q':'a'})
    assert response.json()['contacts'] == []


def saved_message(school):
    message = BroadcastMessage.objects.create(school=school, subject='Hello {{first_name}}', body='Message for {{first_name}}', recipient_count=1, sent_count=1)
    BroadcastRecipient.objects.create(broadcast=message, email='original@example.invalid', name='Original', source='submission', merge_data={'first_name':'Original'})
    return message


def test_resend_reopens_saved_audience_without_sending_and_requires_preview(client, audience):
    school, *_ = audience
    original = saved_message(school)
    url = reverse('school_broadcast_detail', args=[school.slug, original.pk])
    detail = client.get(url)
    assert detail.status_code == 200
    assert b'Broadcast email preview' in detail.content
    assert detail.context['preview']['subject'] == 'Hello Original'
    with patch('core.views_broadcast.send_admin_message', return_value=True) as send:
        response = client.post(url, {'action':'resend'})
        assert response.status_code == 302 and send.call_count == 0
        compose_url = reverse('school_broadcast', args=[school.slug])
        response = client.post(compose_url, {'subject':'Edited {{first_name}}', 'body':'Edited body', 'resend_id':original.pk})
        preview = client.get(response.url)
        assert [r['email'] for r in preview.context['recipients']] == ['original@example.invalid']
        assert client.post(response.url).status_code == 302 and send.call_count == 0
        client.post(response.url, {'preview_token':preview.context['preview_token']})
    assert send.call_count == 1
    original.refresh_from_db()
    assert original.subject == 'Hello {{first_name}}' and original.recipients.count() == 1
    assert BroadcastMessage.objects.count() == 2


def test_unknown_delivery_and_foreign_history_cannot_be_resent(client, audience):
    school, *_ = audience
    original = saved_message(school)
    original.delivery_state = 'review'; original.save()
    url = reverse('school_broadcast_detail', args=[school.slug, original.pk])
    assert b'>Resend</button>' not in client.get(url).content
    client.post(url, {'action':'resend'})
    assert 'broadcast_draft' not in client.session
    foreign = saved_message(SchoolFactory())
    assert client.get(reverse('school_broadcast_detail', args=[school.slug, foreign.pk])).status_code == 404
    assert client.post(reverse('school_broadcast', args=[school.slug]), {'subject':'x','body':'x','resend_id':foreign.pk}).status_code == 404


def test_disabled_feature_and_unauthenticated_requests_cannot_use_new_routes(client, audience):
    school, *_ = audience
    original = saved_message(school)
    school.feature_flags = {'broadcast_enabled':True}; school.save()
    for url in [reverse('school_broadcast_contacts', args=[school.slug]), reverse('school_broadcast_detail', args=[school.slug,original.pk])]:
        assert client.get(url).status_code == 404
        assert Client().get(url).status_code == 302
    response = compose(client, school, [], extra_emails=['new@example.invalid'])
    assert response.context['errors']
    assert b'id="bc-contact-search"' not in response.content


def test_removed_search_parameter_does_not_filter_recipients(client, audience):
    school, monday, *_ = audience
    response = client.post(reverse('school_broadcast_audience', args=[school.slug]), {
        'include_submissions':'1','sub_tags':[monday.pk],'recipient_query':'Avery'})
    assert response.json()['count'] == 2
    assert len(response.json()['recipients']) == 2
    assert 'matching_count' not in response.json()
    page = client.get(reverse('school_broadcast', args=[school.slug]))
    assert b'Find included recipients' not in page.content
    assert b'Undo exclusions' not in page.content
    assert b'bc-excluded' not in page.content
    assert b'id="bc-contact-search"' in page.content


def test_suggestions_are_bounded(client, audience):
    school, *_ = audience
    Submission.objects.bulk_create([Submission(school=school, data={'student_name':f'Contact {i}', 'contact_email':f'{i}@example.invalid'}) for i in range(40)])
    response = client.get(reverse('school_broadcast_contacts', args=[school.slug]), {'q':'Contact'})
    assert len(response.json()['contacts']) == 20


def test_viewer_and_missing_csrf_cannot_reopen_history(client, audience):
    school, *_ = audience
    original = saved_message(school)
    detail_url = reverse('school_broadcast_detail', args=[school.slug, original.pk])
    editor = UserFactory()
    membership = SchoolAdminMembership.objects.create(school=school, user=editor, role='editor', is_active=True)
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(editor)
    assert csrf_client.post(detail_url, {'action':'resend'}).status_code == 403
    membership.role = 'viewer'; membership.save()
    client.force_login(editor)
    assert client.get(detail_url).status_code == 404
    assert client.post(detail_url, {'action':'resend'}).status_code == 404
    assert client.get(reverse('school_broadcast_contacts', args=[school.slug]), {'q':'Avery'}).status_code == 404


def test_changed_individual_audience_invalidates_reviewed_preview(client, audience):
    school, *_ = audience
    response = client.post(reverse('school_broadcast', args=[school.slug]), {
        'subject':'Notice', 'body':'Hello', 'extra_emails':['new@example.invalid']})
    preview = client.get(response.url)
    session = client.session
    draft = session['broadcast_draft']
    draft['submissions_filter']['extra_emails'].append('another@example.invalid')
    session['broadcast_draft'] = draft; session.save()
    with patch('core.views_broadcast.send_admin_message') as send:
        assert client.post(response.url, {'preview_token':preview.context['preview_token']}).status_code == 302
    send.assert_not_called()
    assert not BroadcastMessage.objects.exists()



@pytest.mark.django_db
def test_audience_order_and_duplicate_winner_do_not_depend_on_storage_order():
    """Submission recipients come out in creation (id) order, as the tagged path already does, so
    the previewed family, the household name used for a shared email ("first seen wins") and the
    preview fingerprint are stable. An unordered query returns rows in storage order instead; here
    the rows are stored in the reverse of their ids."""
    from datetime import timedelta
    from django.utils import timezone
    from core.models import Lead
    school = SchoolFactory()
    rows = [(9003, 'Cy Other', 'cy@example.invalid'), (9002, 'Ben Newer', 'shared@example.invalid'),
            (9001, 'Ada Older', 'shared@example.invalid')]
    for pk, name, email in rows:  # stored newest id first
        Submission.objects.create(pk=pk, school=school, form_key='enrollment', status='New',
                                  data={'parent_name': name, 'parent_email': email})
    subs, _ = _build_audience(school, False, True, {}, {})
    assert [r['email'] for r in subs] == ['shared@example.invalid', 'cy@example.invalid']
    assert subs[0]['name'] == 'Ada Older'

    # Leads keep their existing newest-first order; leads created in the same instant (an import)
    # fall back to the newest id.
    now = timezone.now()
    Lead.objects.create(pk=9101, school=school, name='Old', email='old@example.invalid')
    for pk in (9102, 9103):
        Lead.objects.create(pk=pk, school=school, name=f'Lead {pk}', email=f'l{pk}@example.invalid')
    Lead.objects.filter(pk=9101).update(created_at=now - timedelta(days=1))
    Lead.objects.filter(pk__in=[9102, 9103]).update(created_at=now)
    leads, _ = _build_audience(school, True, False, {}, {})
    assert [r['email'] for r in leads] == ['l9103@example.invalid', 'l9102@example.invalid', 'old@example.invalid']
