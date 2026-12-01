import pytest
from core.models import SchoolEmailTemplate
from core.services.email_branding import presentation
from scheduling import session_notifications
from scheduling.message_models import BookingMessage
from scheduling.tests.test_session_changes import notifications, stock, booked, cancel_data, review, HEADER
from scheduling.tests.test_inventory import url

pytestmark = pytest.mark.django_db


def test_replacement_preview_matches_delivery_without_mutation(notifications):
    s = notifications
    first, second = booked(s, 2), booked(s)
    for item, name in ((first, 'Alex Test'), (second, 'Morgan Test')):
        source = item.workshop_request
        source.purchaser_name = name
        source.save(update_fields=['purchaser_name'])
    template = SchoolEmailTemplate.objects.create(school=s.school, purpose='bookings',
        booking_event='canceled', subject='Cancel {{first_name}}', heading='Canceled',
        body='<p>Original custom wording</p>', booking_kind='workshop')
    data = cancel_data(s, customer_message='New message <script>alert(1)</script> {{first_name}}', reason='PRIVATE')
    path = url(s, 'session_cancel', pk=s.session.pk)
    initial = s.client.get(path)
    assert b'data-notification-preview hidden' in initial.content
    assert b'Show bookings' not in initial.content
    assert b'staff only, not emailed' not in initial.content
    assert b'data-preview-fit' not in initial.content
    before_count = BookingMessage.objects.count()
    response = s.client.post(path, {**data, 'preview_recipient': first.pk}, HTTP_X_CANCELLATION_PREVIEW='1')
    assert response.status_code == 200
    preview = response.json()
    assert 'Hi Alex,' in preview['html']
    other = s.client.post(path, {**data, 'preview_recipient': second.pk}, HTTP_X_CANCELLATION_PREVIEW='1').json()
    assert 'Hi Morgan,' in other['html'] and 'Hi Alex,' not in other['html']
    assert 'Original custom wording' not in preview['html']
    assert 'PRIVATE' not in preview['html']
    assert '<script>' not in preview['html']
    assert '{{first_name}}' in preview['html']
    assert 'Participants' in preview['html']
    assert BookingMessage.objects.count() == before_count
    first.refresh_from_db()
    assert first.state == 'confirmed'
    path, accepted = review(s, 'cancel', data)
    assert s.client.post(path, accepted, **HEADER).status_code == 200
    message = BookingMessage.objects.get(reservation=first, notice_kind='canceled')
    assert message.subject == preview['subject']
    assert presentation(message.body, message.email_layout, preview=True)[1] == preview['html']
    assert BookingMessage.objects.filter(notice_kind='canceled').count() == 2
    template.refresh_from_db()
    assert template.body == '<p>Original custom wording</p>'


def test_preview_rejects_foreign_or_invalid_recipient(notifications):
    s = notifications
    booked(s)
    path = url(s, 'session_cancel', pk=s.session.pk)
    data = cancel_data(s, preview_recipient='999999')
    assert s.client.post(path, data, HTTP_X_CANCELLATION_PREVIEW='1').status_code == 400
    data['customer_message'] = 'x' * 2001
    assert s.client.post(path, data, HTTP_X_CANCELLATION_PREVIEW='1').status_code == 400


def test_blank_message_keeps_template_and_rescheduling_still_appends(notifications):
    s = notifications
    item = booked(s)
    for event in ('canceled', 'rescheduled'):
        SchoolEmailTemplate.objects.create(school=s.school, purpose='bookings', booking_event=event,
            subject='Subject', body='<p>Keep this text</p>', booking_kind='workshop')
        data = session_notifications.content(item, event, {'start': item.starts_at.isoformat()},
            customer_message='Extra note' if event == 'rescheduled' else '')
        assert 'Keep this text' in data['body']
        if event == 'rescheduled':
            assert 'Extra note' in data['email_layout']['paragraphs']


@pytest.mark.parametrize('notify', [True, False])
def test_single_click_confirmation_and_retry(notifications, notify):
    s = notifications
    item = booked(s)
    data = cancel_data(s, email_customers='on' if notify else '')
    assert not data['review_token']
    path = url(s, 'session_cancel', pk=s.session.pk)
    page = s.client.get(path)
    assert b'Review cancellation' not in page.content
    assert b'>Cancel session</button>' in page.content
    assert b'and email' not in page.content
    assert b'data-cancel-with-email' not in page.content
    assert b'Payment received:' in page.content
    assert s.client.post(path, data, **HEADER).json() == {'saved': True}
    assert s.client.post(path, data, **HEADER).json() == {'saved': True}
    item.refresh_from_db()
    assert item.state == 'canceled'
    assert BookingMessage.objects.filter(notice_kind='canceled').count() == int(notify)


@pytest.mark.parametrize('change', ['booking', 'payment', 'capacity'])
def test_single_click_rejects_stale_review(notifications, change):
    s = notifications
    item = booked(s)
    data = cancel_data(s)
    if change == 'booking':
        booked(s)
    elif change == 'capacity':
        s.session.capacity += 1
        s.session.save(update_fields=['capacity'])
    else:
        # A changed payment amount invalidates the signed snapshot.
        item.order.entries.filter(kind='payment').update(amount_cents=200)
    response = s.client.post(url(s, 'session_cancel', pk=s.session.pk), data, **HEADER)
    assert response.status_code == 400
    assert b'Reopen it to review' in response.content
    item.refresh_from_db()
    assert item.state == 'confirmed'
    assert not BookingMessage.objects.filter(notice_kind='canceled').exists()
