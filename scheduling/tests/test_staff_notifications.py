from datetime import timedelta
import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import SchoolEmailTemplate
from core.services.email_branding import presentation
from scheduling import booking_edits, messaging, reservations
from scheduling.message_models import BookingMessage
from scheduling.models import PartyRequest
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_session_changes import notifications, booked, cancel_data, edit_data, review, HEADER
from scheduling.tests.test_staff_workshops import intake, create
from scheduling.tests.test_booking_edits import edit_data as booking_data
from scheduling.tests.test_reservation_cancellation_email import data as cancellation_data
from scheduling.tests.test_recurring_session_editor import series, endpoint, values, preflight

pytestmark = pytest.mark.django_db
PREVIEW = {'HTTP_X_NOTIFICATION_PREVIEW': '1'}


def assert_read_only(queries):
    assert not [row['sql'] for row in queries if row['sql'].lstrip().split()[0].upper() in {'INSERT', 'UPDATE', 'DELETE'}]


def assert_matches(message, preview):
    assert message.subject == preview['subject']
    assert presentation(message.body, message.email_layout, preview=True)[1] == preview['html']


@pytest.mark.parametrize('action', ['edit', 'cancel'])
@pytest.mark.parametrize('mode', ['default', 'custom', 'saved'])
def test_session_modes_preview_exact_delivery_and_retry(notifications, mailoutbox, action, mode):
    s = notifications
    item = booked(s)
    s.school.feature_flags = {'enable_email_branding': True}
    s.school.use_email_branding = True
    s.school.email_brand_name = 'Shared Studio'
    s.school.email_brand_color = '#123456'
    s.school.save()
    selection = mode
    if mode == 'saved':
        template = SchoolEmailTemplate.objects.create(school=s.school, purpose='bookings', name='Staff wording',
            subject='Update for {{first_name}}', body='<p>Saved wording for {{first_name}}</p>', booking_kind='both')
        selection = str(template.pk)
    body = (cancel_data if action == 'cancel' else edit_data)(s,
        notification_template=selection, customer_message='Literal <b>message</b> {{first_name}}', reason='PRIVATE')
    path = url(s, 'session_cancel' if action == 'cancel' else 'session_edit', pk=s.session.pk)
    with CaptureQueriesContext(connection) as queries:
        response = s.client.post(path, {**body, 'preview_recipient': item.pk}, **PREVIEW)
    assert response.status_code == 200, response.content
    assert_read_only(queries)
    preview = response.json()
    assert 'PRIVATE' not in preview['html']
    if mode == 'custom':
        assert '#123456' in preview['html'] and 'Shared Studio' in preview['html']
        assert '&lt;b&gt;' in preview['html'] and '{{first_name}}' in preview['html']
        for absent in ['Previous time', 'Participants', 'Balance due', 'Hi Customer', 'Your agreed price']:
            assert absent not in preview['html']
    else:
        assert 'Literal' not in preview['html']
        assert 'Participants' in preview['html']
        if mode == 'saved':
            assert 'Saved wording for ' + item.workshop_request.purchaser_name.split()[0] in preview['html']
    if action == 'edit':
        _, body = review(s, action, body)
    assert s.client.post(path, body, **HEADER).json() == {'saved': True}
    assert s.client.post(path, body, **HEADER).json() == {'saved': True}
    message = BookingMessage.objects.get(reservation=item, notice_kind='canceled' if action == 'cancel' else 'rescheduled')
    assert_matches(message, preview)
    assert messaging.process_batch(s.profile.pk) == 1
    assert len(mailoutbox) == 1
    assert mailoutbox[0].to == [item.workshop_request.purchaser_email]


@pytest.mark.parametrize('change', ['foreign', 'wrong_event', 'wrong_kind', 'invalid', 'blank_custom'])
def test_template_scope_and_custom_message_validation_are_server_side(notifications, change):
    from core.tests.factories import SchoolFactory
    s = notifications
    item = booked(s)
    template = SchoolEmailTemplate.objects.create(school=SchoolFactory() if change == 'foreign' else s.school,
        purpose='bookings', name='Candidate', body='<p>Text</p>', subject='Subject',
        is_active=change != 'inactive', booking_kind='party' if change == 'wrong_kind' else 'workshop',
        booking_event='party_confirmation' if change == 'wrong_event' else '')
    choice = 'custom' if change == 'blank_custom' else 'nonsense' if change == 'invalid' else str(template.pk)
    body = cancel_data(s, notification_template=choice, customer_message='')
    response = s.client.post(url(s, 'session_cancel', pk=s.session.pk), body, **HEADER)
    assert response.status_code == 400
    item.refresh_from_db()
    assert item.state == 'confirmed' and not BookingMessage.objects.exists()


def party(s):
    s.profile.party_notifications_enabled = True
    s.profile.save()
    source = PartyRequest.objects.create(offering=s.offering, organizer_name='Morgan Test', organizer_email='party@example.invalid',
        starts_at=s.session.starts_at + timedelta(days=4), ends_at=s.session.ends_at + timedelta(days=4),
        group_size=2, space='exclusive', room=s.room, proposed_total=100, proposed_deposit=50, status='reviewed',
        offering_snapshot={'workshop': s.offering.name, 'timezone': 'UTC'}, submission_key=uuid.uuid4(),
        submission_digest='party', browser_digest='party')
    item = reservations.create_reservation(s.user, s.school.slug, 'party', source.public_id)
    reservations.settle_offline(s.user, s.school.slug, item.public_id, key=uuid.uuid4(), kind='payment', amount_cents=5000, reference='Deposit')
    item.refresh_from_db()
    return item


@pytest.mark.parametrize('is_party', [False, True])
@pytest.mark.parametrize('action', ['edit', 'cancel'])
@pytest.mark.parametrize('mode', ['default', 'custom'])
def test_individual_preview_has_proposed_values_without_writes(intake, is_party, action, mode):
    s = intake
    item = party(s) if is_party else create(s)
    message_count = BookingMessage.objects.count()
    original = booking_edits.evidence(item)
    if action == 'edit':
        body = booking_data(s, item, purchaser_name='Changed Customer', notify_customer='on',
            notification_template=mode, customer_message='Only this message',
            **({'starts_at': (item.starts_at + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')} if is_party else {'price_adjustment': '-10'}))
    else:
        body = cancellation_data(s, item, notification_template=mode, customer_message='Only this message')
    path = url(s, 'staff_booking_edit' if action == 'edit' else 'reservation_cancel', public_id=item.public_id)
    with CaptureQueriesContext(connection) as queries:
        response = s.client.post(path, body, **PREVIEW)
    assert response.status_code == 200, response.content
    assert_read_only(queries)
    assert booking_edits.evidence(item) == original and BookingMessage.objects.count() == message_count
    preview = response.json()
    if mode == 'custom':
        assert 'Only this message' in preview['html']
        assert 'Balance due' not in preview['html'] and 'Participants' not in preview['html']
    else:
        assert 'Only this message' not in preview['html']
        if is_party:
            assert 'Package:' in preview['html'] and 'Workshop:' not in preview['html']
        if action == 'edit':
            assert 'Changed' in preview['html']
            if not is_party:
                assert '120.00' in preview['html']
    response = s.client.post(path, body, **HEADER)
    if response.headers.get('Content-Type', '').startswith('text/html'):
        body['review_token'] = response.context['form']['review_token'].value()
        response = s.client.post(path, body, **HEADER)
    assert response.json() == {'saved': True}
    message = BookingMessage.objects.get(reservation=item, notice_kind='booking_updated' if action == 'edit' else 'booking_canceled')
    assert_matches(message, preview)


@pytest.mark.parametrize('mode', ['default', 'custom'])
@pytest.mark.parametrize('scope', ['one', 'following'])
def test_recurring_choice_preview_matches_child_delivery(notifications, mode, scope):
    s = notifications
    series(s)
    item = booked(s)
    data = values(s, notification_template=mode, scope=scope, customer_message='Series update only', duration_minutes=75, capacity=4)
    with CaptureQueriesContext(connection) as queries:
        response = s.client.post(endpoint(s), {**data, 'preview_recipient': item.pk}, **PREVIEW)
    assert_read_only(queries)
    assert response.status_code == 200, response.content
    preview = response.json()
    result = preflight(s, data)
    assert result.status_code == 200, result.content
    data['preview_token'] = result.json()['review_token']
    assert s.client.post(endpoint(s), data, **HEADER).json() == {'saved': True}
    assert_matches(BookingMessage.objects.get(reservation=item, notice_kind='rescheduled'), preview)


def test_custom_empty_preview_allowed_but_no_notification_allows_save(notifications):
    s = notifications
    item = booked(s)
    body = cancel_data(s, notification_template='custom', customer_message='', preview_recipient=item.pk)
    path = url(s, 'session_cancel', pk=s.session.pk)
    assert s.client.post(path, body, **PREVIEW).status_code == 200
    body['email_customers'] = ''
    assert s.client.post(path, body, **HEADER).json() == {'saved': True}
    assert not BookingMessage.objects.exists()


@pytest.mark.parametrize('recurring', [False, True])
def test_edit_preview_excludes_unconfirmed_paid_booking(notifications, recurring):
    s = notifications
    if recurring:
        series(s)
    item = booked(s)
    item.state = 'held'
    item.save(update_fields=['state'])
    data = (values if recurring else edit_data)(s, notification_template='default')
    path = endpoint(s) if recurring else url(s, 'session_edit', pk=s.session.pk)
    response = s.client.post(path, {**data, 'preview_recipient': item.pk}, **PREVIEW)
    assert response.status_code == 400
    assert not BookingMessage.objects.exists()


def test_recurring_preview_recipients_follow_selected_scope(notifications):
    s = notifications
    other = series(s)
    first = booked(s)
    seed = s.session
    s.session = other
    second = booked(s)
    s.session = seed
    for scope, expected in [('following', [first.pk, second.pk]), ('one', [first.pk])]:
        response = preflight(s, values(s, scope=scope, notification_template='default'))
        assert response.status_code == 200, response.content
        assert [item['id'] for item in response.json()['notification_recipients']] == expected
