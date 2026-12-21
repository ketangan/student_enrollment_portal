from datetime import timedelta
from unittest.mock import Mock, patch

import pytest
from django.core.management import call_command
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from core.models import School, SchoolEmailTemplate
from scheduling import appointment_reminders as reminders, messaging, party_notifications
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation, SchedulingProfile
from scheduling.tests.test_guest_lists import booking
from scheduling.tests.test_inventory import stock
from scheduling.tests.test_staff_workshops import intake, create

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('state', ['incomplete', 'complete', 'completed_after_queue', 'prepared'])
def test_workshop_selection_prompt_is_conditional_and_refreshed_before_send(intake, state, mailoutbox):
    item = create(intake)
    intake.profile.notification_preferences.update(workshop_confirmation=False)
    intake.profile.save()
    BookingMessage.objects.all().delete()
    due = item.starts_at - timedelta(hours=24)
    Reservation.objects.filter(pk=item.pk).update(created_at=due - timedelta(days=1))
    if state == 'complete':
        item.workshop_request.participants.update(selections_deferred=False)
    if state == 'prepared':
        Reservation.objects.filter(pk=item.pk).update(prepared_at=due)
    with patch('django.utils.timezone.now', return_value=due):
        message = capture(item)
        prompt = reminders.SELECTION_PROMPT
        assert (prompt in message.email_layout['paragraphs']) is (state in {'incomplete', 'completed_after_queue'})
        if state == 'completed_after_queue':
            item.workshop_request.participants.update(selections_deferred=False)
        assert messaging.process_batch(item.profile_id) == 1
    assert (prompt in mailoutbox[0].body) is (state == 'incomplete')
    assert ('/workshop-selections/' in mailoutbox[0].body) is (state == 'incomplete')
    message.refresh_from_db()
    assert (prompt in message.email_layout['paragraphs']) is (state == 'incomplete')


@pytest.fixture(autouse=True)
def enable_reminders(stock, settings):
    stock.profile.notification_preferences.update(party_appointment_reminder=True, workshop_appointment_reminder=True)
    stock.profile.message_preview_enabled = True
    stock.profile.save()
    settings.DEBUG = True
    settings.BOOKINGS_MESSAGE_PREVIEW = True
    settings.EMAIL_BACKEND = messaging.LOCAL_BACKEND


def capture(item):
    party_notifications.capture_for_reservation(item.pk)
    return BookingMessage.objects.filter(reservation=item, notice_kind=reminders.KIND).first()


def test_inactive_reminder_uses_rendered_default(stock, booking, mailoutbox):
    from scheduling.booking_email_templates import default_template
    stock.school.use_email_branding = False
    stock.school.save(update_fields=["use_email_branding"])
    template = default_template(stock.school, "party_appointment_reminder")
    template.is_active = False
    template.body = "<p>Archived wording</p>"
    template.save()
    due = booking.starts_at - timedelta(hours=24)
    Reservation.objects.filter(pk=booking.pk).update(created_at=due - timedelta(days=1))
    with patch("django.utils.timezone.now", return_value=due):
        message = capture(booking)
        assert message.state == "queued"
        assert messaging.process_batch(stock.profile.pk) == 1
    assert "Balance due" in mailoutbox[0].body and "Archived wording" not in mailoutbox[0].body
    assert "{{" not in mailoutbox[0].subject


@pytest.mark.parametrize('kind', ['party', 'workshop'])
def test_timing_idempotence_and_actual_delivery(stock, booking, intake, kind, mailoutbox):
    if kind == 'workshop':
        booking.state = 'canceled'
        booking.save()
    item = booking if kind == 'party' else create(intake)
    stock.profile.notification_preferences.update(workshop_confirmation=False)
    stock.profile.save()
    BookingMessage.objects.all().delete()
    due = item.starts_at - timedelta(hours=24)
    Reservation.objects.filter(pk=item.pk).update(created_at=due - timedelta(days=1))
    with patch('django.utils.timezone.now', return_value=due - timedelta(seconds=1)):
        assert capture(item) is None
    with patch('django.utils.timezone.now', return_value=due):
        message = capture(item)
        assert message.state == 'queued'
        assert capture(item).pk == message.pk
        assert messaging.process_batch(stock.profile.pk) == 1
        assert 'Participants: 2' in mailoutbox[0].body
        assert 'Balance due' in mailoutbox[0].body
        assert mailoutbox[0].alternatives[0].mimetype == 'text/html'
        assert 'upcoming ' + kind in mailoutbox[0].subject
        assert capture(item).pk == message.pk
        assert messaging.process_batch(stock.profile.pk) == 0
        assert len(mailoutbox) == 1


@pytest.mark.parametrize('change', ['disabled', 'profile_disabled', 'capability', 'canceled', 'past', 'short_notice'])
def test_ineligible_bookings_never_reminded(stock, booking, change):
    now = booking.starts_at - timedelta(hours=12)
    if change == 'disabled':
        stock.profile.notification_preferences.update(party_appointment_reminder=False, workshop_appointment_reminder=False)
    elif change == 'profile_disabled':
        stock.profile.enabled = False
    elif change == 'capability':
        stock.profile.capabilities = []
    elif change == 'canceled':
        booking.state = 'canceled'
        booking.save()
    elif change == 'past':
        now = booking.starts_at
    else:
        Reservation.objects.filter(pk=booking.pk).update(created_at=now)
    stock.profile.save()
    with patch('django.utils.timezone.now', return_value=now):
        assert capture(booking) is None


@pytest.mark.parametrize('change', ['canceled', 'disabled', 'start', 'email', 'balance'])
def test_queued_reminder_revalidated_before_send(stock, booking, change, mailoutbox):
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
        if change == 'canceled':
            booking.state = 'canceled'; booking.save()
        elif change == 'disabled':
            stock.profile.notification_preferences.update(party_appointment_reminder=False, workshop_appointment_reminder=False)
            stock.profile.save()
        elif change == 'start':
            booking.starts_at += timedelta(days=2)
            booking.ends_at += timedelta(days=2)
            booking.save()
        elif change == 'email':
            booking.party_request.organizer_email = 'changed@example.invalid'; booking.party_request.save()
        else:
            booking.order.total_cents += 100; booking.order.save()
        assert messaging.process_batch(stock.profile.pk) == 1
        message.refresh_from_db()
        assert message.state == 'suppressed'
        assert not mailoutbox


@pytest.mark.parametrize("before_cutover", [True, False])
def test_import_reminder_only_when_due_after_activation(stock, booking, before_cutover):
    stock.school.is_demo = False
    stock.school.save()
    due = booking.starts_at - timedelta(hours=24)
    booking.order.environment = "live"
    booking.order.review_only = True
    booking.order.import_source = "wix"
    booking.order.import_reference = "reminder"
    booking.order.import_notifications_from = due + timedelta(minutes=1 if before_cutover else -1)
    booking.order.save()
    Reservation.objects.filter(pk=booking.pk).update(created_at=due - timedelta(days=1))
    BookingMessage.objects.all().delete()
    with patch("django.utils.timezone.now", return_value=due + timedelta(minutes=2)):
        message = capture(booking)
        if before_cutover:
            assert message is None
        else:
            assert message and capture(booking).pk == message.pk
            assert "Balance due" not in message.body and "Reservation total" not in str(message.email_layout)
            assert party_notifications.deliverable(message)
            booking.order.import_notifications_from = due + timedelta(minutes=1)
            booking.order.save()
            assert not party_notifications.deliverable(message)
        assert not BookingMessage.objects.exclude(notice_kind=reminders.KIND).exists()


def test_changed_balance_replaces_pending_not_sent_reminder(stock, booking, mailoutbox):
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        old = capture(booking)
        booking.order.total_cents += 100
        booking.order.save()
        new = capture(booking)
        old.refresh_from_db()
        assert old.state == 'superseded' and new.pk != old.pk
        assert messaging.process_batch(stock.profile.pk) == 1
        assert 'USD 101.00' in mailoutbox[0].body
        booking.order.total_cents += 100; booking.order.save()
        capture(booking)
        assert BookingMessage.objects.filter(notice_kind=reminders.KIND).count() == 2
        assert messaging.process_batch(stock.profile.pk) == 0


def test_draft_waits_for_delivery_activation_without_duplicate(stock, booking, settings):
    stock.profile.message_preview_enabled = False
    stock.profile.save()
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
        assert message.state == 'draft'
        assert capture(booking).state == 'draft'
        settings.DEBUG = False
        settings.BOOKINGS_PARTY_EMAIL_ENABLED = True
        booking.order.environment = 'live'
        booking.order.save()
        assert capture(booking).state == 'queued'
        assert BookingMessage.objects.filter(notice_kind=reminders.KIND).count() == 1


def test_rescheduled_appointment_gets_new_reminder_at_new_time(stock, booking, mailoutbox):
    old_start = booking.starts_at
    with patch('django.utils.timezone.now', return_value=old_start - timedelta(hours=12)):
        capture(booking)
        assert messaging.process_batch(stock.profile.pk) == 1
    booking.starts_at += timedelta(days=3)
    booking.ends_at += timedelta(days=3)
    booking.save()
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=24)):
        capture(booking)
        assert messaging.process_batch(stock.profile.pk) == 1
    assert len(mailoutbox) == 2


@pytest.mark.parametrize('outcome', ['retry', 'uncertain'])
def test_existing_outbox_retries_and_uncertainty_are_preserved(stock, booking, outcome, mailoutbox):
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
        assert messaging.process_batch(stock.profile.pk, outcome=outcome) == 1
        capture(booking)
        assert BookingMessage.objects.filter(notice_kind=reminders.KIND).count() == 1
        if outcome == 'retry':
            BookingMessage.objects.filter(pk=message.pk).update(next_attempt_at=timezone.now())
            assert messaging.process_batch(stock.profile.pk) == 1
            assert len(mailoutbox) == 1
        else:
            assert messaging.process_batch(stock.profile.pk) == 0
            assert not mailoutbox


@pytest.mark.parametrize('branded', [False, True])
def test_custom_templates_and_branding_shared_by_preview_and_send(stock, booking, branded, mailoutbox):
    stock.school.feature_flags = {'enable_email_branding': True}
    stock.school.use_email_branding = branded
    stock.school.email_brand_color = '#123456'
    stock.school.save()
    from scheduling import booking_email_templates as templates
    templates.seed_defaults(stock.profile, events=reminders.EVENTS)
    template = SchoolEmailTemplate.objects.get(school=stock.school, booking_event=reminders.EVENTS[0])
    template.body = '<p><strong>See you soon</strong>, {{customer_name}}.</p>'
    template.booking_links = ['guests']
    template.save()
    preview = templates.preview(stock.profile, template)['html']
    assert 'See you soon' in preview
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
        assert message.email_layout['branded'] is branded
        assert messaging.process_batch(stock.profile.pk) == 1
    html = mailoutbox[0].alternatives[0].content
    assert '<strong>See you soon</strong>' in html
    assert ('#123456' in html) is branded
    assert '/guests/' in html


def test_missing_preference_and_other_school_defaults(stock, booking):
    other = SchedulingProfile.objects.create(school=School.objects.create(slug='unchanged-enrollment'))
    assert not other.appointment_reminders_enabled
    from scheduling.booking_email_templates import seed_defaults
    seed_defaults(stock.profile, events=reminders.EVENTS)
    SchoolEmailTemplate.objects.filter(school=stock.school, booking_event=reminders.EVENTS[0]).update(is_active=False)
    stock.profile.notification_preferences.pop(reminders.EVENTS[0])
    stock.profile.save()
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        assert capture(booking) is None
    assert not SchoolEmailTemplate.objects.filter(school=other.school).exists()


@pytest.mark.parametrize('kind', ['party', 'workshop'])
@pytest.mark.parametrize('pending_state', ['queued', 'retry'])
@pytest.mark.parametrize('worker', ['local', 'live'])
def test_disabling_preference_stops_pending_reminders(stock, booking, intake, settings, mailoutbox,
        monkeypatch, kind, pending_state, worker):
    if kind == 'workshop':
        booking.state = 'canceled'
        booking.save()
    item = booking if kind == 'party' else create(intake)
    stock.profile.notification_preferences.update(workshop_confirmation=False)
    stock.profile.save()
    BookingMessage.objects.all().delete()
    due = item.starts_at - timedelta(hours=24)
    Reservation.objects.filter(pk=item.pk).update(created_at=due - timedelta(days=1))
    with patch('django.utils.timezone.now', return_value=due):
        message = capture(item)
        assert message.state == 'queued'
        if pending_state == 'retry':
            assert messaging.process_batch(stock.profile.pk, outcome='retry') == 1
            BookingMessage.objects.filter(pk=message.pk).update(next_attempt_at=due)
        event = reminders.EVENTS[0 if kind == 'party' else 1]
        stock.profile.notification_preferences[event] = False
        stock.profile.save()
        capture(item)
        assert BookingMessage.objects.filter(notice_kind=reminders.KIND).count() == 1
        connection = Mock()
        monkeypatch.setattr(party_notifications, 'get_school_email_connection', connection)
        if worker == 'live':
            settings.DEBUG = False
            settings.BOOKINGS_PARTY_EMAIL_ENABLED = True
            stock.school.is_demo = False
            stock.school.save()
            item.order.environment = 'live'
            item.order.save()
            assert party_notifications.process(stock.profile.pk) == 1
        else:
            assert messaging.process_batch(stock.profile.pk) == 1
        message.refresh_from_db()
        assert message.state == 'suppressed'
        assert message.delivery_attempts.last().outcome == 'suppressed'
        assert message.delivery_attempts.last().finished_at is not None
        assert not mailoutbox
        connection.assert_not_called()
        capture(item)
        message.refresh_from_db()
        assert message.state == 'suppressed'


def test_disabled_preference_blocks_draft_activation_and_manual_requeue(stock, booking, settings):
    stock.profile.message_preview_enabled = False
    stock.profile.save()
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
        assert message.state == 'draft'
        stock.profile.notification_preferences[reminders.EVENTS[0]] = False
        stock.profile.save()
        settings.DEBUG = False
        settings.BOOKINGS_PARTY_EMAIL_ENABLED = True
        booking.order.environment = 'live'
        booking.order.save()
        capture(booking)
        message.refresh_from_db()
        assert message.state == 'draft'
        with pytest.raises(ValidationError, match='no longer eligible'):
            messaging.change_message(stock.user, stock.school.slug, message.public_id, 'queue')
        message.refresh_from_db()
        assert message.state == 'draft'


def test_disabled_template_does_not_affect_other_event_or_school(stock, booking, mailoutbox):
    from scheduling.booking_email_templates import seed_defaults
    seed_defaults(stock.profile, events=reminders.EVENTS)
    SchoolEmailTemplate.objects.filter(school=stock.school, booking_event=reminders.EVENTS[1]).update(is_active=False)
    other = School.objects.create(slug='other-reminder-school')
    SchoolEmailTemplate.objects.create(school=other, purpose='bookings', booking_event=reminders.EVENTS[0],
        name='Other party reminder', subject='Other', body='Other', is_active=False)
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
        assert messaging.process_batch(stock.profile.pk) == 1
        message.refresh_from_db()
        assert message.state == 'simulated'
        assert len(mailoutbox) == 1


@pytest.mark.parametrize('event', reminders.EVENTS)
@pytest.mark.parametrize('branded', [False, True])
def test_reminder_editor_changes_wording_without_changing_delivery_preferences(stock, event, branded):
    from scheduling.booking_email_templates import seed_defaults
    stock.school.feature_flags = {'enable_email_branding': branded}
    stock.school.use_email_branding = branded
    stock.school.save()
    seed_defaults(stock.profile, events=reminders.EVENTS)
    template = SchoolEmailTemplate.objects.get(school=stock.school, booking_event=event)
    path = reverse('scheduling:email_template_edit', args=[stock.school.slug, template.pk])
    response = stock.client.get(path)
    assert 'is_active' not in response.context['template_form'].fields
    values = {'name': template.name, 'subject': template.subject, 'body': '<p>My reminder</p>'}
    assert stock.client.post(path, values).status_code == 302
    template.refresh_from_db()
    assert template.is_active
    assert stock.client.post(path, {**values, 'action': 'preview', 'is_active': 'on'}).status_code == 200
    seed_defaults(stock.profile, events=reminders.EVENTS)
    template.refresh_from_db()
    assert template.is_active and template.body == '<p>My reminder</p>'
    assert stock.client.post(path, {**values, 'is_active': 'on'}).status_code == 302
    template.refresh_from_db()
    assert template.is_active


def test_reminder_review_link_opens_scoped_template_without_creating_defaults_on_get(stock):
    from scheduling.booking_email_templates import seed_defaults
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    email_path = reverse('scheduling:email_settings', args=[stock.school.slug])
    other = School.objects.create(slug='other-review-school')
    SchoolEmailTemplate.objects.create(school=other, purpose='bookings', booking_event=reminders.EVENTS[0],
        name='Another reminder', subject='Other', body='Other')
    response = stock.client.get(path)
    new_path = reverse('scheduling:email_template_new', args=[stock.school.slug]) + '?event=' + reminders.EVENTS[0]
    assert f'href="{new_path}"' in response.content.decode()
    assert stock.client.get(new_path).status_code == 200
    assert not SchoolEmailTemplate.objects.filter(school=stock.school).exists()
    seed_defaults(stock.profile, events=reminders.EVENTS)
    template = SchoolEmailTemplate.objects.get(school=stock.school, booking_event=reminders.EVENTS[0])
    template.is_active = False
    template.save()
    response = stock.client.get(path)
    edit_path = reverse('scheduling:email_template_edit', args=[stock.school.slug, template.pk])
    assert f'href="{edit_path}"' in response.content.decode()
    editor = stock.client.get(email_path, {'tab': 'templates', 'template': template.pk})
    assert editor.status_code == 200 and editor.context['selected_template'].pk == template.pk
    assert set(editor.context['email_templates'].values_list('booking_event', flat=True)) == set(reminders.EVENTS)


@pytest.mark.parametrize('demo,environment,old,expected', [
    (False, 'live', False, 1), (False, 'test', False, 0),
    (True, 'test', False, 1), (True, 'test', True, 0), (True, 'live', False, 0)])
def test_scheduled_worker_respects_environment_and_demo_cutoff(stock, booking, settings, monkeypatch,
        demo, environment, old, expected):
    from scheduling import reservation_email
    from scheduling.management.commands import process_party_notifications as command
    settings.DEBUG = False
    settings.BOOKINGS_PARTY_EMAIL_ENABLED = True
    settings.BOOKING_HOSTED_DEMO_SLUGS = [stock.school.slug]
    settings.BOOKING_HOSTED_DEMO_HOSTS = ['demo.example.com']
    stock.school.is_demo = demo; stock.school.save()
    stock.profile.demo_notifications_since = booking.created_at + timedelta(seconds=1) if old else booking.created_at - timedelta(seconds=1)
    stock.profile.save()
    booking.order.environment = environment; booking.order.save()
    monkeypatch.setattr(reservation_email, 'demo_delivery_enabled', lambda profile: True)
    monkeypatch.setattr(command, 'demo_delivery_enabled', lambda profile: True)
    sent = []
    class Transport:
        def send_messages(self, messages):
            sent.extend(messages)
            return 1
    monkeypatch.setattr(party_notifications, 'get_school_email_connection', lambda *args: Transport())
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        call_command('process_party_notifications', all_schools=True)
        call_command('process_party_notifications', all_schools=True)
    assert len(sent) == expected


def test_settings_save_validation_permissions_and_template_preservation(stock, client):
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    assert client.get(path).status_code == 302
    client.force_login(stock.user)
    values = {'action': 'notifications', 'notification_preferences_version': '1',
              'party_appointment_reminder': 'on', 'workshop_appointment_reminder': 'on'}
    assert client.post(path, values).status_code == 302
    stock.profile.refresh_from_db()
    assert stock.profile.appointment_reminders_enabled
    template = SchoolEmailTemplate.objects.get(school=stock.school, booking_event=reminders.EVENTS[0])
    template.body = '<p>Keep my wording</p>'; template.save()
    assert client.post(path, values).status_code == 302
    template.refresh_from_db()
    assert template.body == '<p>Keep my wording</p>'
    assert client.post(path, {'action': 'notifications', 'notification_preferences_version': '1'}).status_code == 302
    stock.profile.refresh_from_db()
    assert not stock.profile.appointment_reminders_enabled


@pytest.mark.django_db(transaction=True)
def test_concurrent_workers_create_only_one_reminder(stock, booking):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections
    barrier = Barrier(2)
    def run():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            party_notifications.capture_for_reservation(booking.pk)
        finally:
            close_old_connections()
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            for future in futures:
                future.result(timeout=15)
    assert BookingMessage.objects.filter(notice_kind=reminders.KIND).count() == 1


def test_payment_balance_is_net_of_received_and_refunded_money(stock, booking, mailoutbox):
    from uuid import uuid4
    from core.payments.models import LedgerEntry
    for kind, amount in [('payment', 3000), ('refund', 1000)]:
        LedgerEntry.objects.create(order=booking.order, school=stock.school,
            environment=booking.order.environment, channel='square', kind=kind,
            amount_cents=amount, reference='reminder-' + kind, key=uuid4())
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        capture(booking)
        messaging.process_batch(stock.profile.pk)
    assert 'USD 80.00' in mailoutbox[0].body
    assert 'USD 100.00' in mailoutbox[0].body


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_reminder_migration_keeps_existing_school_off():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [('scheduling', '0063_shared_email_branding')]
    try:
        executor.migrate(old)
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        school = apps.get_model('core', 'School').objects.create(slug='reminder-migration')
        profile = apps.get_model('scheduling', 'SchedulingProfile').objects.create(school=school,
            enabled=True, workshop_notifications_enabled=True)
        MigrationExecutor(connection).migrate(latest)
        updated = SchedulingProfile.objects.get(pk=profile.pk)
        assert not updated.appointment_reminders_enabled
        assert not hasattr(updated, 'appointment_reminder_hours')
        assert updated.workshop_notifications_enabled
        assert not SchoolEmailTemplate.objects.filter(school_id=school.pk).exists()
    finally:
        MigrationExecutor(connection).migrate(latest)


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_fixed_reminder_migration_preserves_opt_in_and_other_settings():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [('scheduling', '0064_schedulingprofile_appointment_reminder_hours_and_more')]
    try:
        executor.migrate(old)
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        school = apps.get_model('core', 'School').objects.create(slug='fixed-reminder-migration')
        profile = apps.get_model('scheduling', 'SchedulingProfile').objects.create(school=school,
            appointment_reminders_enabled=True, appointment_reminder_hours=36, party_notifications_enabled=True)
        MigrationExecutor(connection).migrate(latest)
        updated = SchedulingProfile.objects.get(pk=profile.pk)
        assert updated.appointment_reminders_enabled and updated.party_notifications_enabled
        assert not hasattr(updated, 'appointment_reminder_hours')
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_previously_queued_early_reminder_is_not_sent_before_fixed_window(stock, booking, mailoutbox):
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=12)):
        message = capture(booking)
    with patch('django.utils.timezone.now', return_value=booking.starts_at - timedelta(hours=30)):
        assert messaging.process_batch(stock.profile.pk) == 1
        message.refresh_from_db()
        assert message.state == 'suppressed'
        assert not mailoutbox
