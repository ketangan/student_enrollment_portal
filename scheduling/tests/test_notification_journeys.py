"""Joined customer/worker contracts: real forms and ledger evidence, no provider traffic."""
from datetime import timedelta
from unittest.mock import patch
import uuid

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.payments.models import LedgerEntry
from core.payments import refunds
from core.payments.service import totals
from scheduling import appointment_reminders, messaging, party_notifications, workshop_followup
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation
from scheduling.tests.test_inventory import stock, request as workshop_request, confirm
from scheduling.tests.test_financial_notifications import active, item, terminal, sandbox_terminal, square_account, inventory
from scheduling.tests.test_booking_refunds import pay, result
from scheduling.tests.test_checkout import online
from scheduling.tests.test_reservations import party_request
from scheduling.checkout import approve_booking_refund
from scheduling.tests.test_workshop_followup import data
from scheduling import reservations, financial_notifications

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('completed', [0, 1, 2])
def test_customer_form_completion_changes_queued_reminder(stock, settings, mailoutbox, completed):
    settings.DEBUG = True
    settings.BOOKINGS_MESSAGE_PREVIEW = True
    settings.EMAIL_BACKEND = messaging.LOCAL_BACKEND
    stock.profile.notification_preferences.update(party_appointment_reminder=True, workshop_appointment_reminder=True)
    stock.profile.message_preview_enabled = True
    stock.profile.save()
    source = workshop_request(stock, 2)
    source.participants.update(selections=[], selections_deferred=True)
    booking = reservations.create_reservation(stock.user, stock.school.slug, 'workshop', source.public_id,
        total_cents=10000, deposit_cents=0)
    confirm(stock, booking)
    due = booking.starts_at - timedelta(hours=24)
    Reservation.objects.filter(pk=booking.pk).update(created_at=due - timedelta(days=1))
    with patch('django.utils.timezone.now', return_value=due):
        party_notifications.capture_for_reservation(booking.pk)
        message = BookingMessage.objects.get(reservation=booking, notice_kind=appointment_reminders.KIND)
        assert appointment_reminders.SELECTION_PROMPT in message.email_layout['paragraphs']
        path = reverse('scheduling:workshop_selections', args=[stock.school.slug, workshop_followup.token_for(booking)])
        parent = Client(enforce_csrf_checks=True)
        assert parent.get(path).status_code == 200
        for person in list(source.participants.order_by('position'))[:completed]:
            response = parent.post(path, {'participant': person.pk, **data(stock),
                'csrfmiddlewaretoken': parent.cookies['csrftoken'].value}, HTTP_ORIGIN='http://testserver')
            assert response.status_code == 302
        assert source.participants.filter(selections_deferred=True).count() == 2 - completed
        assert messaging.process_batch(stock.profile.pk) == 1
        assert messaging.process_batch(stock.profile.pk) == 0
    assert len(mailoutbox) == 1
    assert ('/workshop-selections/' in mailoutbox[0].body) is (completed < 2)
    assert (appointment_reminders.SELECTION_PROMPT in mailoutbox[0].body) is (completed < 2)
    booking.order.refresh_from_db()
    assert booking.order.total_cents == 10000


def test_receipt_backlog_crosses_batch_boundary_without_duplicates(active, terminal, booking_member, monkeypatch):
    pay(active, terminal, booking_member, monkeypatch, '40')
    LedgerEntry.objects.bulk_create([LedgerEntry(order=active.order, school=active.profile.school,
        environment=active.order.environment, kind='payment', amount_cents=1, reference=f'backlog-{i}',
        key=uuid.uuid4(), actor=booking_member.user)
        for i in range(205)])
    financial_notifications.capture_due(active.profile)
    receipts = BookingMessage.objects.filter(profile=active.profile, notice_kind='payment_received')
    assert receipts.count() == 200
    financial_notifications.capture_due(active.profile)
    assert receipts.count() == 205
    financial_notifications.capture_due(active.profile)
    assert receipts.count() == 205
    assert len(set(receipts.values_list('event_key', flat=True))) == 205
    assert set(receipts.values_list('recipient', flat=True)) == {financial_notifications.recipient(active)}


@pytest.mark.parametrize('when', ['before_capture', 'after_capture'])
def test_reversed_payment_cannot_generate_or_deliver_receipt(active, terminal, booking_member, monkeypatch, mailoutbox, when):
    pay(active, terminal, booking_member, monkeypatch, '40')
    entry = LedgerEntry.objects.create(order=active.order, school=active.profile.school,
        environment=active.order.environment, kind='payment', amount_cents=2000,
        channel='cash', key=uuid.uuid4(), reference='cash-receipt', actor=booking_member.user,
        paid_on=timezone.localdate())
    if when == 'after_capture':
        financial_notifications.capture_due(active.profile)
    LedgerEntry.objects.create(order=active.order, school=active.profile.school, environment=active.order.environment,
        kind='void', channel='cash', reference='reversed-receipt', key=uuid.uuid4(),
        actor=booking_member.user, paid_on=timezone.localdate(), amount_cents=entry.amount_cents, reverses=entry)
    financial_notifications.capture_due(active.profile)
    messaging.process_batch(active.profile_id)
    assert not mailoutbox
    assert not BookingMessage.objects.filter(notice_kind='payment_received', state='sent').exists()


def test_pending_refund_does_not_block_another_customers_completed_refund(active, inventory,
        terminal, booking_member, monkeypatch, mailoutbox):
    other = online(booking_member, party_request(inventory))
    other.state = 'confirmed'
    other.save(update_fields=['state'])
    active.profile.notification_preferences.update(payment_received=False)
    active.profile.save()
    requests = []
    for booking in [active, other]:
        pay(booking, terminal, booking_member, monkeypatch, '100')
        booking.refresh_from_db()
        amounts = totals(booking.order)
        assert amounts['net_cents'] == 10000
        requests.append(approve_booking_refund(booking_member.user, booking.profile.school.slug,
            booking.public_id, key=uuid.uuid4(), amount_cents=1000, expected_total=amounts['total_cents'],
            expected_net=10000, expected_state=booking.state)[0])
    refunds.apply_snapshot(requests[1], result(requests[1]))
    financial_notifications.capture_due(active.profile)
    notices = BookingMessage.objects.filter(notice_kind='refund_completed')
    assert list(notices.values_list('reservation_id', flat=True)) == [other.pk]
    assert messaging.process_batch(active.profile_id) == 1
    assert mailoutbox[0].to == [financial_notifications.recipient(other)]
    refunds.apply_snapshot(requests[0], result(requests[0]))
    financial_notifications.capture_due(active.profile)
    assert set(notices.values_list('reservation_id', flat=True)) == {active.pk, other.pk}
    assert messaging.process_batch(active.profile_id) == 1
    financial_notifications.capture_due(active.profile)
    assert messaging.process_batch(active.profile_id) == 0
    assert len(mailoutbox) == 2
    assert mailoutbox[1].to == [financial_notifications.recipient(active)]
    assert all('USD 10.00' in email.body for email in mailoutbox)
