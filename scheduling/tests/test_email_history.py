from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse

from scheduling.message_models import BookingMessage
from scheduling.models import SchedulingMembership
from scheduling.tests.test_guest_lists import booking
from scheduling.tests.test_inventory import stock

pytestmark = pytest.mark.django_db


def make_messages(stock, booking, states):
    return BookingMessage.objects.bulk_create([BookingMessage(profile=stock.profile, reservation=booking,
        event_key=f'history-{index}', group_key=f'history-{index}', recipient='history@example.invalid',
        subject=f'History {index}', body='Private saved content', state=state) for index, state in enumerate(states)])


def test_cursor_loads_twenty_at_a_time_without_duplicates_when_new_emails_arrive(stock, booking):
    rows = make_messages(stock, booking, ['draft'] * 45)
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    first = stock.client.get(path)
    assert b'?history=1' in first.content
    assert b'External delivery is not active.' not in first.content
    assert [row.pk for row in first.context['recent_messages']] == [row.pk for row in rows[-20:][::-1]]
    BookingMessage.objects.create(profile=stock.profile, reservation=booking, event_key='new', group_key='new',
        recipient='new@example.invalid', subject='Arrived between requests', body='New')
    seen = [row.pk for row in first.context['recent_messages']]
    for expected_count in [20, 5]:
        url = first.context['email_more_url']
        first = stock.client.get(url + '&email_history=1')
        assert first.status_code == 200
        assert len(first.context['recent_messages']) == expected_count
        assert b'data-email-page' in first.content and b'<html' not in first.content
        assert b'Private saved content' not in first.content
        seen.extend(row.pk for row in first.context['recent_messages'])
    assert seen == [row.pk for row in reversed(rows)]
    assert first.context['email_more_url'] == ''
    assert b'Load more' not in first.content


@pytest.mark.parametrize('state', ['draft', 'queued', 'retry', 'uncertain', 'failed', 'sent'])
def test_inline_history_keeps_saved_preview_but_omits_delivery_controls(stock, booking, state):
    from scheduling.tests.test_message_views import rendered_preview
    message = make_messages(stock, booking, [state])[0]
    path = reverse('scheduling:message_detail', args=[stock.school.slug, message.public_id])
    response = stock.client.get(path, {'history':'1'})
    assert response.status_code == 200
    assert b'Delivery details' not in response.content
    assert b'Suppress message' not in response.content
    assert b'I have reviewed' not in response.content
    assert b'data-preview-fit' in response.content
    assert 'Private saved content' in rendered_preview(response)
    message.refresh_from_db()
    assert message.state == state
    assert stock.client.post(path + '?history=1', {'action':'suppress'}).status_code == 400


@pytest.mark.parametrize('selected,states', [('all', ['draft', 'queued', 'retry', 'failed', 'uncertain', 'simulated', 'sent']),
    ('sent', ['sent']), ('failed', ['failed', 'uncertain']), ('not_sent', ['draft', 'queued', 'retry', 'simulated'])])
def test_history_filters_are_server_scoped_and_apply_to_next_batch(stock, booking, selected, states):
    all_states = ['draft', 'queued', 'retry', 'failed', 'uncertain', 'simulated', 'sent']
    make_messages(stock, booking, all_states * 25)
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    response = stock.client.get(path, {'email_history': '1', 'email_status': selected})
    assert response.status_code == 200
    assert len(response.context['recent_messages']) == 20
    assert {row.state for row in response.context['recent_messages']} <= set(states)
    next_url = response.context['email_more_url']
    assert parse_qs(urlsplit(next_url).query)['email_status'] == [selected]
    second = stock.client.get(next_url + '&email_history=1')
    assert {row.state for row in second.context['recent_messages']} <= set(states)
    assert not ({row.pk for row in response.context['recent_messages']} & {row.pk for row in second.context['recent_messages']})


@pytest.mark.parametrize('params', [{'before':'-1'}, {'before':'abc'}, {'before':'9'*25}, {'email_status':'unknown'}])
def test_invalid_history_parameters_fail_closed(stock, params):
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    assert stock.client.get(path, {**params, 'email_history':'1'}).status_code == 404


def test_history_fragment_has_same_permissions_environment_and_empty_state(stock, client, settings):
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    assert client.get(path, {'email_history':'1'}).status_code == 302
    response = stock.client.get(path, {'email_history':'1'})
    assert b'No emails.' in response.content and b'Load more' not in response.content
    assert 'no-cache' in response['Cache-Control']
    settings.APP_BASE_URL = 'https://app.example.com'
    settings.DEMO_BASE_URL = 'https://demo.example.com'
    settings.ALLOWED_HOSTS = ['app.example.com', 'demo.example.com', 'testserver']
    response = stock.client.get(path, {'email_history':'1'}, HTTP_HOST='demo.example.com')
    assert response.status_code in (302, 404)
    for role in ['scheduler', 'viewer']:
        SchedulingMembership.objects.filter(user=stock.user).update(role=role)
        assert stock.client.get(path, {'email_history':'1'}).status_code == 404
