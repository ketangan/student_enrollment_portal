"""Real addresses on imported bookings never imply permission to contact or charge."""
import uuid

import pytest
from django.core import signing
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string

from core.models import School
from core.payments.models import PaymentOrder
from scheduling import booking_documents, reservation_email
from scheduling.message_models import BookingMessage
from .test_imported_review_safety import protect, review_item
from .test_reservations import inventory, reserve, workshop_request
from .test_square_payments import square_account, attempt
from .test_square_terminal import terminal, item, prepare as prepare_terminal

pytestmark = pytest.mark.django_db


def test_imported_staff_send_is_rejected_before_capture(review_item, booking_member, mailoutbox):
    item = review_item
    payload = {'recipient': 'customer@example.com', 'subject': 'Do not send',
        'body': '<p>Do not send</p>', 'email_token': signing.dumps({
            'user': booking_member.user.pk, 'reservation': item.pk, 'key': str(uuid.uuid4())},
            salt=reservation_email.SALT)}
    for _ in range(2):
        form, message = reservation_email.send(booking_member.user, item.profile.school.slug,
            item.public_id, payload)
        assert message is None
        assert 'Emails are disabled for imported bookings.' in form.non_field_errors()
    assert not BookingMessage.objects.exists() and not mailoutbox


def test_import_payment_display_never_invents_paid_or_zero_balance(review_item):
    from django.core.exceptions import ValidationError
    review_item.snapshot['source_import'] = {'payment_status': 'Partly paid'}
    html = render_to_string('scheduling/reservation_detail_panel.html', {'item': review_item})
    assert 'Payment amounts unavailable' in html and 'Partly paid' in html
    assert 'Emails and payment actions are disabled' in html
    for label in ('Paid in full', 'Record payment', 'Collect on Terminal', 'Statement</a>'):
        assert label not in html
    if review_item.order.import_source:
        assert 'Imported booking awaiting reconciliation.' in html
        assert 'Imported for demo review.' not in html
    with pytest.raises(ValidationError, match='Imported'):
        booking_documents.snapshot(review_item, 'statement')


def test_import_identity_is_unique_within_school_and_environment(inventory, booking_member):
    item = reserve(booking_member, workshop_request(inventory))
    order = item.order
    PaymentOrder.objects.filter(pk=order.pk).update(import_source='wix', import_reference='stable-booking-id', review_only=True)
    values = dict(school=order.school, environment=order.environment, purpose=order.purpose,
        merchant_reference=order.merchant_reference, total_cents=0, deposit_cents=0,
        description='Imported', import_source='wix', import_reference='stable-booking-id', review_only=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentOrder.objects.create(**values, source_key='different-source-key')
    other = School.objects.create(slug='other-import-owner')
    PaymentOrder.objects.create(**{**values, 'school': other}, source_key='different-school')
    PaymentOrder.objects.create(**{**values, 'environment': 'live'}, source_key='different-environment')
    order.refresh_from_db()
    assert order.import_restricted and order.review_only
    # Keep imports safe even if application code is rolled back to the old guard.
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentOrder.objects.filter(pk=order.pk).update(review_only=False)
    order.refresh_from_db()
    assert order.import_restricted


@pytest.mark.parametrize('source,reference', [('wix', ''), ('', 'source-booking')])
def test_partial_provenance_cannot_be_persisted(inventory, booking_member, source, reference):
    order = reserve(booking_member, workshop_request(inventory)).order
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentOrder.objects.filter(pk=order.pk).update(import_source=source, import_reference=reference)
    order.refresh_from_db()
    assert not order.import_restricted


def test_square_card_submission_and_recovery_never_reach_provider(attempt, monkeypatch):
    from unittest.mock import Mock
    from django.core.exceptions import ValidationError
    from core.payments import square
    from core.payments.models import LedgerEntry
    from scheduling.square_checkout import submit, recover_square_attempt
    PaymentOrder.objects.filter(pk=attempt.order_id).update(import_source='wix', import_reference='card-import', review_only=True)
    provider = Mock(side_effect=AssertionError('No provider calls for imports'))
    monkeypatch.setattr(square, 'account_request', provider)
    for _ in range(2):
        with pytest.raises(ValidationError, match='Imported'):
            submit(attempt, 'cnon:test')
        with pytest.raises(ValidationError, match='Imported'):
            recover_square_attempt(attempt)
    provider.assert_not_called()
    attempt.refresh_from_db()
    assert attempt.submitted_at is None and not LedgerEntry.objects.exists()


def test_square_terminal_retries_and_recovery_never_reach_provider(item, terminal, booking_member, monkeypatch):
    from unittest.mock import Mock
    from django.core.exceptions import ValidationError
    from core.payments import square
    from core.payments.models import LedgerEntry, PaymentAttempt
    from scheduling import terminal_checkout
    attempt = prepare_terminal(booking_member, item, terminal)
    PaymentOrder.objects.filter(pk=item.order_id).update(import_source='wix', import_reference='terminal-import', review_only=True)
    provider = Mock(side_effect=AssertionError('No Terminal calls for imports'))
    monkeypatch.setattr(square, 'account_request', provider)
    for _ in range(2):
        with pytest.raises(ValidationError, match='Imported'):
            prepare_terminal(booking_member, item, terminal, key=attempt.public_id)
        with pytest.raises(ValidationError, match='Imported'):
            terminal_checkout.submit(attempt)
        with pytest.raises(ValidationError, match='Imported'):
            terminal_checkout.recover(attempt)
        assert not terminal_checkout.retry(attempt)
    provider.assert_not_called()
    attempt.refresh_from_db()
    assert attempt.submitted_at is None and not LedgerEntry.objects.exists()
    assert PaymentAttempt.objects.count() == 1


@pytest.mark.migration
@pytest.mark.django_db(transaction=True)
def test_schema_rollback_preserves_legacy_import_protection():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    school = School.objects.create(slug='rollback-import-safety')
    order = PaymentOrder.objects.create(school=school, environment='live', purpose='booking',
        source_key='source-booking', merchant_reference='', total_cents=0, deposit_cents=0,
        description='Imported', import_source='wix', import_reference='stable-id', review_only=True)
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([('payments', '0017_paymentorder_review_only')])
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        old_order = apps.get_model('payments', 'PaymentOrder').objects.get(pk=order.pk)
        assert old_order.review_only and old_order.environment == 'live'
        executor.migrate(latest)
        order.refresh_from_db()
        assert order.review_only and order.import_restricted
        assert not BookingMessage.objects.exists()
    finally:
        MigrationExecutor(connection).migrate(latest)
