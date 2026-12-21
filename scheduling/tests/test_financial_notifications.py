from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import uuid

import pytest
from django.core.management import call_command
from django.db import close_old_connections
from django.urls import reverse
from django.utils import timezone

from core.models import School, SchoolEmailTemplate
from core.payments import refunds
from core.payments.service import totals
from scheduling import financial_notifications as notices, messaging, party_notifications
from scheduling.checkout import approve_booking_refund
from scheduling.message_models import BookingMessage
from scheduling.models import SchedulingProfile, SchedulingMembership
from scheduling.tests.test_booking_refunds import pay, result
from scheduling.tests.test_terminal_collection import item, terminal, sandbox_terminal, square_account, inventory
from scheduling.tests.test_inventory import stock

pytestmark = pytest.mark.django_db


@pytest.fixture(params=['workshop', 'party'])
def active(item, settings, request):
    if request.param == 'party':
        from scheduling.models import PartyRequest
        source = item.workshop_request
        party = PartyRequest.objects.create(offering=source.session.offering,
            organizer_name='Party Host', organizer_email='party-host@example.invalid',
            starts_at=item.starts_at, ends_at=item.ends_at, group_size=item.quantity,
            space='exclusive', room=item.room, submission_key=uuid.uuid4(),
            submission_digest='party-receipt', browser_digest='party-receipt')
        item.party_request = party
        item.workshop_request = None
        item.session = None
        item.save(update_fields=['party_request', 'workshop_request', 'session'])
    settings.DEBUG = True
    settings.BOOKINGS_MESSAGE_PREVIEW = True
    settings.EMAIL_BACKEND = messaging.LOCAL_BACKEND
    profile = item.profile
    profile.message_preview_enabled = True
    profile.notification_preferences.update(payment_received=True, refund_completed=True)
    profile.payment_confirmations_since = profile.refund_confirmations_since = timezone.now()
    profile.save()
    return item


def messages():
    return BookingMessage.objects.filter(notice_kind__in=notices.EVENTS)


def test_school_restore_skips_historical_money_but_allows_new_receipt(active, terminal, booking_member, monkeypatch, mailoutbox):
    school = active.profile.school
    flags = school.feature_flags
    pay(active, terminal, booking_member, monkeypatch, "40")
    school.feature_flags = {**flags, "email_notifications_enabled": False}
    school.save(update_fields=["feature_flags"])
    earlier = pay(active, terminal, booking_member, monkeypatch, "20")
    notices.capture_due(active.profile)
    assert not messages().exists()
    school.feature_flags = flags
    school.save(update_fields=["feature_flags"])
    notices.capture_due(active.profile)
    assert not messages().exists()
    pay(active, terminal, booking_member, monkeypatch, "10")
    notices.capture_due(active.profile)
    assert messaging.process_batch(active.profile_id) == 1
    assert "Payment received: USD 10.00" in mailoutbox[0].body
    assert earlier.entry.amount_cents == 2000


@pytest.mark.parametrize('save_wording', [False, True])
def test_inactive_receipt_uses_rendered_default_with_evidence(active, terminal, booking_member, monkeypatch,
                                                             mailoutbox, client, save_wording):
    from scheduling.booking_email_templates import default_template
    school = active.profile.school
    school.use_email_branding = False
    school.save(update_fields=["use_email_branding"])
    template = default_template(school, "payment_received")
    template.is_active = False
    template.body = "<p>Archived wording</p>"
    template.save()
    if save_wording:
        before = (active.profile.payment_confirmations_since, active.profile.refund_confirmations_since)
        path = reverse('scheduling:email_template_edit', args=[school.slug, template.pk])
        client.force_login(booking_member.user)
        assert client.post(path, {'action': 'save', 'name': template.name,
            'subject': 'Receipt', 'body': '<p>Updated wording</p>'}).status_code == 302
        active.profile.refresh_from_db()
        assert (active.profile.payment_confirmations_since, active.profile.refund_confirmations_since) == before
    pay(active, terminal, booking_member, monkeypatch, "40")
    second = pay(active, terminal, booking_member, monkeypatch, "20")
    notices.capture_due(active.profile)
    message = messages().get()
    assert message.email_layout["financial_evidence"]["entry"] == second.entry.pk
    assert messaging.process_batch(active.profile_id) == 1
    assert "Payment received: USD 20.00" in mailoutbox[0].body
    assert "Archived wording" not in mailoutbox[0].body and "{{" not in mailoutbox[0].subject
    template.refresh_from_db()
    assert ('Updated wording' in mailoutbox[0].body) is save_wording
    assert template.is_active is save_wording
    if not save_wording:
        assert template.body == "<p>Archived wording</p>"


@pytest.mark.parametrize("event", notices.EVENTS)
def test_legacy_receipt_without_evidence_is_never_replayed(active, terminal, booking_member, monkeypatch,
                                                          mailoutbox, event):
    school = active.profile.school
    school.use_email_branding = False
    school.save(update_fields=["use_email_branding"])
    template = notices.templates.default_template(school, event)
    template.is_active = False
    template.save()
    pay(active, terminal, booking_member, monkeypatch, "40")
    if event == "refund_completed":
        part, = approve_booking_refund(booking_member.user, school.slug, active.public_id,
            key=uuid.uuid4(), amount_cents=1000, expected_total=10000, expected_net=4000, expected_state=active.state)
        refunds.apply_snapshot(part, result(part))
    else:
        pay(active, terminal, booking_member, monkeypatch, "20")
    notices.capture_due(active.profile)
    message = messages().get()
    assert message.notice_kind == event
    assert messaging.recipient_allowed(message)
    # Reproduce the earlier plain-text capture without modifying the underlying payment.
    messages().filter(pk=message.pk).update(email_layout={})
    assert messaging.process_batch(active.profile_id) == 1
    notices.capture_due(active.profile)
    assert messaging.process_batch(active.profile_id) == 0
    assert messages().get().state == "suppressed"
    assert not mailoutbox


def test_initial_payment_excluded_additional_payment_once(active, terminal, booking_member, monkeypatch, mailoutbox):
    pay(active, terminal, booking_member, monkeypatch, "40")
    notices.capture_due(active.profile)
    assert not messages().exists()
    second = pay(active, terminal, booking_member, monkeypatch, "20")
    notices.capture_due(active.profile)
    message = messages().get()
    assert message.notice_kind == 'payment_received'
    assert message.email_layout['details'] == [['Payment received', 'USD 20.00'], ['Balance due', 'USD 40.00']]
    snapshot = message.payload_digest
    notices.capture_due(active.profile)
    assert messages().count() == 1
    assert messaging.process_batch(active.profile_id) == 1
    assert 'Payment received: USD 20.00' in mailoutbox[0].body
    assert mailoutbox[0].to == [notices.recipient(active)]
    assert mailoutbox[0].alternatives[0].mimetype == 'text/html'
    notices.capture_due(active.profile)
    assert messaging.process_batch(active.profile_id) == 0
    message.refresh_from_db()
    assert message.payload_digest == snapshot
    assert second.entry.amount_cents == 2000


@pytest.mark.parametrize('change', ['missing', 'preference', 'recipient', 'profile', 'capability', 'reactivated'])
def test_queued_receipts_recheck_eligibility(active, terminal, booking_member, monkeypatch, mailoutbox, change):
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '20')
    notices.capture_due(active.profile)
    if change == 'missing':
        active.profile.notification_preferences.pop('payment_received')
    elif change == 'preference':
        active.profile.notification_preferences = {'payment_received': False}
    elif change == 'recipient':
        if active.party_request_id:
            active.party_request.organizer_email = 'other@example.invalid'
            active.party_request.save()
        else:
            active.workshop_request.purchaser_email = 'other@example.invalid'
            active.workshop_request.save()
    elif change == 'profile':
        active.profile.enabled = False
    elif change == 'capability':
        active.profile.capabilities = []
    else:
        active.profile.payment_confirmations_since = timezone.now()
    active.profile.save()
    if change == 'profile':
        assert messaging.process_batch(active.profile_id) == 0
    else:
        assert messaging.process_batch(active.profile_id) == 1
        assert messages().get().state == 'suppressed'
    assert not mailoutbox


@pytest.mark.parametrize('outcome', ['retry', 'uncertain'])
def test_receipt_retries_keep_frozen_money_snapshot(active, terminal, booking_member, monkeypatch, mailoutbox, outcome):
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '20')
    notices.capture_due(active.profile)
    original = messages().get().email_layout
    assert messaging.process_batch(active.profile_id, outcome=outcome) == 1
    pay(active, terminal, booking_member, monkeypatch, '10')
    notices.capture_due(active.profile)
    first = messages().order_by('pk').first()
    assert first.email_layout == original
    BookingMessage.objects.filter(pk=first.pk).update(next_attempt_at=timezone.now())
    assert messaging.process_batch(active.profile_id) == (2 if outcome == 'retry' else 1)
    assert len(mailoutbox) == (2 if outcome == 'retry' else 1)


@pytest.mark.parametrize('last_state', ['COMPLETED', 'FAILED', 'PENDING'])
def test_split_refund_waits_and_reports_only_returned_amount(active, terminal, booking_member, monkeypatch, mailoutbox, last_state):
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '60')
    active.profile.notification_preferences.update(payment_received=False)
    active.profile.save()
    parts = approve_booking_refund(booking_member.user, active.profile.school.slug, active.public_id,
        key=uuid.uuid4(), amount_cents=7500, expected_total=10000, expected_net=10000, expected_state=active.state)
    assert len(parts) == 2
    refunds.apply_snapshot(parts[0], result(parts[0]))
    notices.capture_due(active.profile)
    assert not messages().exists()
    refunds.apply_snapshot(parts[1], result(parts[1], last_state))
    active.state = 'canceled'
    active.save()
    notices.capture_due(active.profile)
    if last_state == 'PENDING':
        assert not messages().exists()
        return
    message = messages().get()
    assert message.notice_kind == 'refund_completed'
    assert message.email_layout['financial_evidence']['amount_cents'] == (7500 if last_state == 'COMPLETED' else 6000)
    notices.capture_due(active.profile)
    assert messages().count() == 1
    assert messaging.process_batch(active.profile_id) == 1
    assert ('could not be completed' in mailoutbox[0].body) is (last_state == 'FAILED')
    assert ('USD 15.00' in mailoutbox[0].body) is (last_state == 'FAILED')
    assert totals(active.order)['refunded_cents'] == (7500 if last_state == 'COMPLETED' else 6000)


def test_activation_does_not_backfill_payments_or_refunds(active, terminal, booking_member, monkeypatch):
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '60')
    parts = approve_booking_refund(booking_member.user, active.profile.school.slug, active.public_id,
        key=uuid.uuid4(), amount_cents=1000, expected_total=10000, expected_net=10000, expected_state=active.state)
    active.profile.payment_confirmations_since = active.profile.refund_confirmations_since = timezone.now()
    active.profile.save()
    refunds.apply_snapshot(parts[0], result(parts[0]))
    notices.capture_due(active.profile)
    assert not messages().exists()


@pytest.mark.parametrize('demo,environment,expected', [(False, 'live', 1), (False, 'test', 0), (True, 'test', 1), (True, 'live', 0)])
def test_scheduled_worker_reuses_external_delivery_and_environment_gates(active, terminal, booking_member,
        monkeypatch, settings, demo, environment, expected):
    from core.payments.models import LedgerEntry
    from scheduling import reservation_email
    from scheduling.management.commands import process_party_notifications as command
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '20')
    settings.DEBUG = False
    settings.BOOKINGS_PARTY_EMAIL_ENABLED = True
    settings.BOOKING_HOSTED_DEMO_SLUGS = [active.profile.school.slug]
    settings.BOOKING_HOSTED_DEMO_HOSTS = ['demo.example.invalid']
    active.profile.school.is_demo = demo
    active.profile.school.save()
    active.profile.demo_notifications_since = active.created_at - timedelta(seconds=1)
    active.profile.save()
    active.order.environment = environment
    active.order.save()
    LedgerEntry.objects.filter(order=active.order).update(environment=environment)
    monkeypatch.setattr(reservation_email, 'demo_delivery_enabled', lambda profile: True)
    monkeypatch.setattr(command, 'demo_delivery_enabled', lambda profile: True)
    sent = []
    class Transport:
        def send_messages(self, emails):
            sent.extend(emails)
            return 1
    monkeypatch.setattr(party_notifications, 'get_school_email_connection', lambda school: Transport())
    call_command('process_party_notifications', all_schools=True)
    call_command('process_party_notifications', all_schools=True)
    assert len(sent) == expected
    if expected:
        assert messages().get().state == 'sent'
        assert 'Payment received: USD 20.00' in sent[0].body


def test_draft_activation_does_not_rebuild_snapshot(active, terminal, booking_member, monkeypatch, settings):
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '20')
    active.profile.message_preview_enabled = False
    active.profile.school.is_demo = True
    active.profile.school.save()
    active.profile.demo_notifications_since = active.created_at - timedelta(seconds=1)
    active.profile.save()
    notices.capture_due(active.profile)
    message = messages().get()
    assert message.state == 'draft'
    original = message.payload_digest
    monkeypatch.setattr('scheduling.reservation_email.demo_delivery_enabled', lambda profile: True)
    notices.capture_due(active.profile)
    message.refresh_from_db()
    assert message.state == 'queued' and message.payload_digest == original


@pytest.mark.parametrize('event', notices.EVENTS)
def test_shared_preview_and_test_email_include_financial_fields(stock, settings, mailoutbox, event):
    from django.core.cache import cache
    from scheduling import booking_email_templates as templates
    settings.EMAIL_BACKEND = messaging.LOCAL_BACKEND
    flag = notices.PREFIX[event]
    stock.profile.notification_preferences[event] = True
    setattr(stock.profile, flag + '_confirmations_since', timezone.now())
    stock.profile.save()
    templates.seed_defaults(stock.profile)
    template = SchoolEmailTemplate.objects.get(school=stock.school, booking_event=event)
    path = reverse('scheduling:email_template_edit', args=[stock.school.slug, template.pk])
    preview = stock.client.get(path)
    assert preview.status_code == 200
    expected = 'Payment received' if event == 'payment_received' else 'Amount refunded'
    assert expected in preview.context['template_preview']['html']
    cache.clear()
    response = stock.client.post(path, {'action': 'send_test', 'name': template.name,
        'subject': template.subject, 'body': template.body, 'is_active': 'on',
        'test_recipient': 'preview@example.invalid'})
    assert response.status_code == 200, response.content
    assert expected in mailoutbox[0].alternatives[0].content
    stock.school.feature_flags = {'enable_email_branding': True}
    stock.school.save()
    editor = stock.client.get(path)
    assert 'is_active' not in editor.context['template_form'].fields
    assert stock.client.post(path, {'name': template.name, 'subject': template.subject,
        'body': template.body}).status_code == 302
    template.refresh_from_db()
    assert template.is_active


def test_receipt_reuses_template_wording_branding_and_selected_links(active, terminal, booking_member, monkeypatch, mailoutbox):
    from scheduling import booking_email_templates as templates
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '20')
    school = active.profile.school
    school.feature_flags = {**school.feature_flags, 'enable_email_branding': True}
    school.use_email_branding = True
    school.email_brand_color = '#123456'
    school.save()
    templates.seed_defaults(active.profile)
    template = SchoolEmailTemplate.objects.get(school=school, booking_event='payment_received')
    template.body = '<p>Thank you, {{first_name}}. Your receipt follows.</p>'
    template.booking_links = ['payment']
    template.save()
    notices.capture_due(active.profile)
    assert messaging.process_batch(active.profile_id) == 1
    assert 'Your receipt follows' in mailoutbox[0].body
    assert 'Make payment' in mailoutbox[0].body
    assert '#123456' in mailoutbox[0].alternatives[0].content


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_financial_settings_migration_leaves_existing_schools_disabled():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([('scheduling', '0065_remove_appointment_reminder_hours')])
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        school = apps.get_model('core', 'School').objects.create(slug='financial-migration')
        profile = apps.get_model('scheduling', 'SchedulingProfile').objects.create(school=school,
            enabled=True, party_notifications_enabled=True)
        MigrationExecutor(connection).migrate(latest)
        updated = SchedulingProfile.objects.get(pk=profile.pk)
        assert updated.party_notifications_enabled
        assert not updated.payment_confirmations_enabled and not updated.refund_confirmations_enabled
        assert updated.payment_confirmations_since is None and updated.refund_confirmations_since is None
        assert not SchoolEmailTemplate.objects.filter(school_id=school.pk).exists()
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_settings_activation_and_shared_templates_preserve_other_schools(stock):
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    other = SchedulingProfile.objects.create(school=School.objects.create(slug='sbmc-isolated'))
    assert not other.payment_confirmations_enabled and not other.refund_confirmations_enabled
    assert stock.client.get(path).status_code == 200
    assert not SchoolEmailTemplate.objects.exists()
    values = {'action': 'notifications', 'notification_preferences_version': '1',
              'payment_received': 'on', 'refund_completed': 'on'}
    assert stock.client.post(path, values).status_code == 302
    stock.profile.refresh_from_db()
    since = stock.profile.payment_confirmations_since
    assert since and stock.profile.refund_confirmations_since
    assert set(SchoolEmailTemplate.objects.values_list('booking_event', flat=True)) == set(notices.EVENTS)
    assert stock.client.post(path, values).status_code == 302
    stock.profile.refresh_from_db()
    assert since == stock.profile.payment_confirmations_since
    assert stock.client.post(path, {'action': 'notifications', 'notification_preferences_version': '1'}).status_code == 302
    assert stock.client.post(path, values).status_code == 302
    stock.profile.refresh_from_db()
    assert stock.profile.payment_confirmations_since > since
    other.refresh_from_db()
    assert not other.payment_confirmations_enabled and other.payment_confirmations_since is None
    assert not SchoolEmailTemplate.objects.filter(school=other.school).exists()
    SchedulingMembership.objects.filter(user=stock.user).update(role='viewer')
    assert stock.client.post(path, values).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_concurrent_sweeps_capture_one_receipt(active, terminal, booking_member, monkeypatch):
    pay(active, terminal, booking_member, monkeypatch, '40')
    pay(active, terminal, booking_member, monkeypatch, '20')
    def run():
        close_old_connections()
        try:
            notices.capture_due(active.profile)
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: run(), range(2)))
    assert messages().count() == 1
