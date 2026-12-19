"""Imported review data must remain inert even when workspace delivery is enabled."""
import uuid
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.payments import checkout, refunds, service
from core.payments.models import LedgerEntry, PaymentAttempt, PaymentOrder, Refund
from scheduling import (appointment_reminders, financial_notifications, messaging,
    party_notifications, reservation_email, session_notifications, terminal_payments,
    workshop_notifications)
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation
from .test_checkout import merchant, online, prepare, session_for
from .test_reservations import inventory, party_request, reserve, workshop_request

pytestmark = pytest.mark.django_db


@pytest.fixture(params=['demo-review', 'production-import'])
def protect(request):
    def apply(item):
        values = {'review_only': True} if request.param == 'demo-review' else {
            'import_source': 'wix', 'import_reference': str(item.public_id), 'environment': 'live', 'review_only': True}
        PaymentOrder.objects.filter(pk=item.order_id).update(**values)
        if request.param == 'production-import':
            item.profile.school.is_demo = False
            item.profile.school.save(update_fields=['is_demo'])
        item.order.refresh_from_db()
        return item
    return apply


@pytest.fixture(params=['party', 'workshop'])
def review_item(inventory, booking_member, request, settings, protect):
    source = party_request(inventory) if request.param == 'party' else workshop_request(inventory)
    item = protect(reserve(booking_member, source))
    item.state = 'confirmed'
    item.starts_at = timezone.now() + timedelta(hours=23)
    item.ends_at = item.starts_at + timedelta(hours=1)
    item.created_at = timezone.now() - timedelta(days=3)
    item.save()
    profile = item.profile
    profile.notification_preferences.update(party_confirmation=True, party_reminder=True, workshop_confirmation=True)
    profile.notification_preferences.update(party_appointment_reminder=True, workshop_appointment_reminder=True)
    profile.message_preview_enabled = True
    profile.notification_preferences.update(payment_received=True, refund_completed=True)
    profile.payment_confirmations_since = profile.refund_confirmations_since = item.created_at
    profile.save()
    settings.DEBUG = True
    settings.BOOKINGS_MESSAGE_PREVIEW = True
    settings.EMAIL_BACKEND = messaging.LOCAL_BACKEND
    return item


def test_review_capture_and_staff_email_are_disabled(review_item, monkeypatch, booking_member):
    monkeypatch.setattr(reservation_email, 'demo_delivery_enabled', lambda _: True)
    assert not reservation_email.enabled(review_item)
    assert not reservation_email.external_delivery_allowed(review_item)
    assert not reservation_email.demo_confirmation_allowed(review_item)
    assert reservation_email.context_for(None, review_item) == {}
    party_notifications.capture_for_reservation(review_item.pk)
    assert appointment_reminders.capture(review_item) is None
    assert not appointment_reminders.delivery_allowed(review_item)
    financial_notifications.capture_due(review_item.profile)
    for event in financial_notifications.EVENTS:
        assert financial_notifications.capture(review_item, event, 'import-event', timezone.now(), {}, []) is None
    if review_item.workshop_request_id:
        assert workshop_notifications.capture(review_item) is None
        for kind in session_notifications.KINDS:
            assert session_notifications.capture(review_item, kind, {}, uuid.uuid4(), actor=booking_member.user) is None
    assert not BookingMessage.objects.exists()


@pytest.mark.parametrize('kind', ['confirmation', 'reminder', 'appointment', 'manual',
    'payment_request', 'payment_received', 'refund_completed', 'canceled', 'rescheduled',
    'booking_updated', 'booking_canceled'])
def test_existing_queued_messages_are_suppressed_before_transport(review_item, kind, mailoutbox, monkeypatch):
    message = messaging.capture(review_item.profile, event_key='already-queued', group_key='import',
        recipient='real-address@example.com', subject='Must not send', body='Must not send')
    message.reservation = review_item
    message.notice_kind = kind
    message.state = 'queued'
    message.save()
    transport = Mock(side_effect=AssertionError('No transport may be opened'))
    monkeypatch.setattr(party_notifications, 'get_school_email_connection', transport)
    assert not party_notifications.deliverable(message)
    assert not party_notifications.delivery_allowed(message)
    assert messaging.process_batch(review_item.profile_id) == 1
    message.refresh_from_db()
    assert message.state == 'suppressed'
    assert not mailoutbox
    transport.assert_not_called()


def test_offline_payment_and_staff_terminal_records_blocked(review_item, booking_member):
    for kind in ('payment', 'refund'):
        with pytest.raises(ValidationError, match='Imported'):
            service.record_offline(order=review_item.order, actor=booking_member.user,
                key=uuid.uuid4(), kind=kind, amount_cents=100, reference='import-payment')
    for operation in (terminal_payments.record,):
        with pytest.raises(ValidationError, match='Imported'):
            operation(booking_member.user, review_item.profile.school.slug, review_item.public_id, {})
    assert not LedgerEntry.objects.exists()
    assert not PaymentAttempt.objects.exists()


def test_checkout_reloads_stale_order_before_creating_attempt(inventory, merchant, booking_member, protect):
    item = online(booking_member, workshop_request(inventory))
    stale = PaymentOrder.objects.get(pk=item.order_id)
    protect(item)
    item.order = stale
    with pytest.raises(ValidationError, match='Imported'):
        prepare(item)
    assert not PaymentAttempt.objects.exists()


def test_existing_checkout_cannot_open_or_settle_after_protection(inventory, merchant, booking_member, monkeypatch, protect):
    item = online(booking_member, workshop_request(inventory))
    attempt = prepare(item)
    protect(item)
    gateway = Mock(side_effect=AssertionError('No payment gateway call'))
    monkeypatch.setattr(checkout.gateway, 'create_order_checkout', gateway)
    with pytest.raises(ValidationError, match='Imported'):
        checkout.open_checkout(attempt)
    with pytest.raises(ValidationError, match='Imported'):
        checkout.apply_snapshot(attempt, session_for(attempt, status='complete'))
    gateway.assert_not_called()
    assert not LedgerEntry.objects.exists()
    attempt.refresh_from_db()
    assert attempt.state == 'pending'


def test_default_orders_and_normal_offline_settlement_unchanged(inventory, booking_member):
    item = reserve(booking_member, workshop_request(inventory))
    assert not item.order.review_only
    entry = service.record_offline(order=item.order, actor=booking_member.user,
        key=uuid.uuid4(), kind='payment', amount_cents=100, reference='normal-payment')
    assert entry.amount_cents == 100
    assert Reservation.objects.get(pk=item.pk).order.review_only is False


def test_aliases_are_opaque_stable_and_school_scoped():
    from scheduling.import_privacy import review_email
    first = review_email(1, ' ketan@mypontora.com ')
    assert first == review_email(1, 'KETAN@MYPONTORA.COM')
    assert first.endswith('@example.invalid')
    assert 'ketan' not in first and 'mypontora' not in first
    assert first != review_email(2, 'ketan@mypontora.com')
    assert first != review_email(1, 'someone-else@mypontora.com')
    with pytest.raises(ValidationError):
        review_email(1, 'not an email')


def test_external_worker_does_not_open_smtp_for_import(review_item, monkeypatch):
    message = messaging.capture(review_item.profile, event_key='external-queued', group_key='import',
        recipient='real-address@example.com', subject='Blocked', body='Blocked')
    message.reservation = review_item
    message.notice_kind, message.state = 'confirmation', 'queued'
    message.save()
    claimed = messaging.claim(review_item.profile_id)
    assert claimed is not None
    transport = Mock(side_effect=AssertionError('SMTP must not open'))
    monkeypatch.setattr(party_notifications, 'get_school_email_connection', transport)
    queue = iter([claimed, None])
    assert party_notifications.process_external(review_item.profile_id, 2,
        claim_message=lambda _: next(queue), eligible=party_notifications.deliverable) == 1
    transport.assert_not_called()
    message.refresh_from_db()
    assert message.state == 'suppressed'


def test_refund_creation_and_existing_refund_delivery_blocked(inventory, merchant, booking_member, monkeypatch, protect):
    item = online(booking_member, workshop_request(inventory))
    attempt = prepare(item)
    attempt = checkout.apply_snapshot(attempt, session_for(attempt, status='complete'))
    refund = refunds.approve(attempt, key=uuid.uuid4(), amount_cents=100,
        reason='Test refund', actor=booking_member.user)
    protect(item)
    with pytest.raises(ValidationError, match='Imported'):
        refunds.approve(attempt, key=uuid.uuid4(), amount_cents=100,
            reason='Blocked refund', actor=booking_member.user)
    gateway = Mock(side_effect=AssertionError('No refund gateway'))
    monkeypatch.setattr(refunds, 'gateway', gateway)
    refunds.process(refund)
    gateway.assert_not_called()
    with pytest.raises(ValidationError, match='Imported'):
        refunds.apply_snapshot(refund, {})
    refund.refresh_from_db()
    assert refund.entry_id is None and refund.submitted_at is None
    assert Refund.objects.count() == 1
    assert LedgerEntry.objects.count() == 1


def test_failed_import_email_cannot_be_manually_resent(review_item, booking_member):
    message = messaging.capture(review_item.profile, event_key='failed-import', group_key='import',
        recipient='customer@example.com', subject='Blocked', body='Blocked')
    message.reservation = review_item
    message.notice_kind, message.state = 'confirmation', 'failed'
    message.save()
    with pytest.raises(ValidationError, match='no longer eligible'):
        messaging.change_message(booking_member.user, review_item.profile.school.slug,
            message.public_id, 'resend')
    message.refresh_from_db()
    assert message.state == 'failed'


@pytest.mark.migration
@pytest.mark.django_db(transaction=True)
def test_review_flag_migration_preserves_existing_orders():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([('payments', '0016_terminal_payment_descriptions')])
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        school = apps.get_model('core', 'School').objects.create(slug='existing-school')
        order = apps.get_model('payments', 'PaymentOrder').objects.create(school=school,
            purpose='booking', source_key='existing', merchant_reference=f'offline:{school.pk}',
            total_cents=12345, deposit_cents=2345, description='Existing quote')
        MigrationExecutor(connection).migrate(latest)
        current = PaymentOrder.objects.get(pk=order.pk)
        assert not current.review_only
        assert current.import_source == current.import_reference == ''
        assert not current.import_restricted
        assert not PaymentOrder._meta.get_field('import_source').editable
        assert not PaymentOrder._meta.get_field('import_reference').editable
        assert (current.total_cents, current.deposit_cents, current.source_key) == (12345, 2345, 'existing')
        assert not PaymentOrder._meta.get_field('review_only').editable
    finally:
        MigrationExecutor(connection).migrate(latest)
