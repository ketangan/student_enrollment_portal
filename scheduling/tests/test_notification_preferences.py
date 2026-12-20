from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.utils import timezone

from core.models import SchoolEmailTemplate
from scheduling import messaging, notification_preferences as preferences, party_notifications, workshop_notifications
from scheduling.message_models import BookingMessage
from scheduling.models import SchedulingMembership, SchedulingProfile
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_guest_lists import booking
from scheduling.tests.test_session_changes import notifications, booked, cancel_data, HEADER

pytestmark = pytest.mark.django_db


def save(s, **values):
    response = s.client.post(url(s, 'guest_communication'), {'action': 'notifications',
        'notification_preferences_version': '1', **{key: 'on' for key, value in values.items() if value}})
    if response.status_code == 302:
        assert response.url == url(s, 'guest_communication')
    return response


def template(s, **values):
    return SchoolEmailTemplate.objects.create(school=s.school, purpose='bookings', name='Saved wording',
        subject='Saved subject', body='<p>Saved body</p>', **values)


def test_preferences_do_not_activate_on_get_or_template_edit(stock):
    s = stock
    before = dict(s.profile.notification_preferences)
    page = s.client.get(url(s, 'guest_communication'))
    assert page.status_code == 200
    assert len(page.context['notification_rows']) == 12
    assert not SchoolEmailTemplate.objects.filter(school=s.school).exists()
    assert b'name="payment_request"' not in page.content
    for row in page.context['notification_rows']:
        response = s.client.get(row['url'])
        assert response.status_code == 200
        assert 'is_active' not in response.context['template_form'].fields
        assert b'data-template-delete-open' not in response.content
    assert not SchoolEmailTemplate.objects.filter(school=s.school).exists()
    s.profile.refresh_from_db()
    assert s.profile.notification_preferences == before == {}


def test_saved_inactive_message_visible_editable_selectable_and_deletable(stock):
    from scheduling import staff_notifications
    s = stock
    record = template(s, is_active=False)
    listing = s.client.get(url(s, 'guest_communication') + '?notification_tab=saved')
    assert record in listing.context['saved_templates']
    assert record in staff_notifications.templates(s.profile, 'canceled', 'workshop')
    path = url(s, 'email_template_edit', pk=record.pk)
    editor = s.client.get(path)
    assert 'is_active' not in editor.context['template_form'].fields
    assert b'data-template-delete-open' in editor.content
    assert s.client.post(path, {'name': record.name, 'subject': record.subject, 'body': '<p>Changed</p>',
        'booking_kind': 'both'}).status_code == 302
    record.refresh_from_db()
    assert record.body == '<p>Changed</p>'
    assert s.client.post(path, {'action': 'delete'}).status_code == 400
    message = messaging.capture(s.profile, event_key='saved-snapshot', group_key='snapshot', recipient='guest@example.invalid',
        subject=record.subject, body=record.body)
    assert s.client.post(path, {'action': 'delete', 'confirm_delete': 'yes'}).status_code == 302
    assert not SchoolEmailTemplate.objects.filter(pk=record.pk).exists()
    message.refresh_from_db()
    assert message.subject == record.subject and message.body == '<p>Changed</p>'
    assert s.client.get(path).status_code == 404


def test_system_template_delete_is_rejected_and_new_event_save_is_scoped(stock):
    path = url(stock, 'email_template_new') + '?event=party_confirmation'
    response = stock.client.get(path)
    form = response.context['template_form']
    assert stock.client.post(path, {'name': form.instance.name, 'subject': form.instance.subject,
        'body': '<p>Our welcome</p>'}).status_code == 302
    record = SchoolEmailTemplate.objects.get(school=stock.school, booking_event='party_confirmation')
    assert stock.client.post(url(stock, 'email_template_edit', pk=record.pk),
        {'action': 'delete', 'confirm_delete': 'yes'}).status_code == 400
    assert stock.client.get(url(stock, 'email_template_new') + '?event=unsupported').status_code == 404


@pytest.mark.parametrize('role,all_locations,active', [('scheduler', True, True), ('viewer', True, True),
    ('owner', False, True), ('owner', True, False)])
def test_preferences_and_delete_require_schoolwide_owner(stock, role, all_locations, active):
    record = template(stock)
    SchedulingMembership.objects.filter(user=stock.user).update(role=role, all_locations=all_locations, is_active=active)
    assert save(stock, party_confirmation=True).status_code == 404
    assert stock.client.post(url(stock, 'email_template_edit', pk=record.pk),
        {'action': 'delete', 'confirm_delete': 'yes'}).status_code == 404
    assert SchoolEmailTemplate.objects.filter(pk=record.pk).exists()
    stock.profile.refresh_from_db()
    assert stock.profile.notification_preferences == {}


def test_foreign_and_enrollment_templates_cannot_be_deleted(stock):
    from core.tests.factories import SchoolFactory
    records = [SchoolEmailTemplate.objects.create(school=SchoolFactory(), purpose='bookings', name='Foreign'),
        SchoolEmailTemplate.objects.create(school=stock.school, purpose='enrollment', name='Enrollment')]
    for record in records:
        assert stock.client.post(url(stock, 'email_template_edit', pk=record.pk),
            {'action': 'delete', 'confirm_delete': 'yes'}).status_code == 404
        assert SchoolEmailTemplate.objects.filter(pk=record.pk).exists()


def test_independent_preferences_and_legacy_template_state(stock):
    record = template(stock, booking_event='party_appointment_reminder', is_active=False)
    assert save(stock, party_reminder=True, party_appointment_reminder=True).status_code == 302
    stock.profile.refresh_from_db()
    for event in (*preferences.AUTOMATIC, *preferences.STAFF):
        assert preferences.enabled(stock.profile, event) is (event in {'party_reminder', 'party_appointment_reminder'})
    assert stock.profile.party_notifications_enabled and stock.profile.appointment_reminders_enabled
    assert not stock.profile.workshop_notifications_enabled
    record.refresh_from_db()
    assert not record.is_active and record.body == '<p>Saved body</p>'


@pytest.mark.parametrize("invalid", [
    {"notification_preferences_version": "2", "workshop_confirmation": "on"},
    {"notification_preferences_version": "1", "workshop_notifications_enabled": "on"},
    {"party_confirmation": "on"},
])
def test_mismatched_preference_form_preserves_event_choices(stock, invalid):
    assert save(stock, workshop_confirmation=True, party_reminder=True).status_code == 302
    stock.profile.refresh_from_db()
    before = stock.profile.notification_preferences.copy()
    response = stock.client.post(url(stock, "guest_communication"), {"action": "notifications", **invalid})
    assert response.status_code == 400
    stock.profile.refresh_from_db()
    assert stock.profile.notification_preferences == before


def test_financial_activation_only_changes_on_reenable(stock):
    assert save(stock, payment_received=True).status_code == 302
    stock.profile.refresh_from_db()
    first = stock.profile.payment_confirmations_since
    assert first is not None and stock.profile.refund_confirmations_since is None
    assert save(stock, payment_received=True).status_code == 302
    stock.profile.refresh_from_db()
    assert stock.profile.payment_confirmations_since == first
    assert save(stock).status_code == 302
    assert save(stock, payment_received=True).status_code == 302
    stock.profile.refresh_from_db()
    assert stock.profile.payment_confirmations_since > first


@pytest.mark.parametrize('value', [[], None, {'alien': True}, {'canceled': 'yes'}, {'canceled': 1}])
def test_invalid_preference_values_rejected(value):
    with pytest.raises(ValidationError):
        preferences.validate_preferences(value)


@pytest.mark.parametrize("pending", ["uncaptured", "queued", "retry"])
def test_workshop_restore_skips_earlier_confirmation_but_allows_new_booking(notifications, mailoutbox, pending):
    s = notifications
    prior = booked(s)
    if pending != "uncaptured":
        workshop_notifications.capture(prior)
    if pending == "retry":
        assert messaging.process_batch(s.profile.pk, outcome="retry") == 1
        BookingMessage.objects.filter(reservation=prior).update(next_attempt_at=timezone.now())
    assert save(s).status_code == 302
    paused = booked(s)
    assert save(s, workshop_confirmation=True).status_code == 302
    fresh = booked(s)
    for item in (prior, paused, fresh):
        party_notifications.capture_for_reservation(item.pk)
    messaging.process_batch(s.profile.pk)
    assert list(BookingMessage.objects.filter(state="simulated").values_list("reservation_id", flat=True)) == [fresh.pk]
    assert len(mailoutbox) == 1
    if pending != "uncaptured":
        assert BookingMessage.objects.get(reservation=prior).state == "suppressed"


def test_reminder_restore_uses_due_time_not_worker_or_booking_time(notifications, booking, monkeypatch):
    from scheduling import guest_lists
    from scheduling.models import Reservation

    s = notifications
    Reservation.objects.filter(pk=booking.pk).update(created_at=timezone.now() - timedelta(days=2))
    assert save(s, party_reminder=True).status_code == 302
    assert save(s).status_code == 302
    missed = timezone.now()
    assert save(s, party_reminder=True).status_code == 302
    monkeypatch.setattr(guest_lists, "due_at", lambda item: missed)
    party_notifications.capture_for_reservation(booking.pk)
    assert not BookingMessage.objects.filter(reservation=booking).exists()
    future = timezone.now()
    monkeypatch.setattr(guest_lists, "due_at", lambda item: future)
    party_notifications.capture_for_reservation(booking.pk)
    assert BookingMessage.objects.get(reservation=booking).notice_kind == "reminder"


def test_confirmation_off_stops_queued_but_staff_can_opt_in(notifications, mailoutbox):
    s = notifications
    item = booked(s)
    workshop_notifications.capture(item)
    queued = BookingMessage.objects.get(reservation=item, notice_kind='confirmation')
    assert save(s).status_code == 302
    assert messaging.process_batch(s.profile.pk) == 1
    queued.refresh_from_db()
    assert queued.state == 'suppressed' and not mailoutbox
    path = url(s, 'session_cancel', pk=s.session.pk)
    assert s.client.get(path).context['form']['email_customers'].value() is False
    assert s.client.post(path, cancel_data(s, email_customers='on', notification_template='default'), **HEADER).json() == {'saved': True}
    assert BookingMessage.objects.filter(reservation=item, notice_kind='canceled').count() == 1
    assert messaging.process_batch(s.profile.pk) == 1 and len(mailoutbox) == 1


@pytest.mark.parametrize('event,route', [('canceled', 'session_cancel'), ('rescheduled', 'session_edit')])
@pytest.mark.parametrize('choice', [False, True, None])
def test_staff_form_uses_saved_default(notifications, event, route, choice):
    booked(notifications)
    if choice is None:
        notifications.profile.notification_preferences.pop(event, None)
        notifications.profile.save()
        choice = preferences.enabled(notifications.profile, event)
    else:
        assert save(notifications, **{event: choice}).status_code == 302
    response = notifications.client.get(url(notifications, route, pk=notifications.session.pk))
    field = 'email_customers' if route == 'session_cancel' else 'notify_customers'
    assert response.context['form'][field].value() in ((True, '1') if choice else (False, '0'))


def failed(s):
    item = booked(s)
    workshop_notifications.capture(item)
    message = BookingMessage.objects.get(reservation=item, notice_kind='confirmation')
    message.state, message.attempts = 'failed', 3
    message.save()
    return message


@pytest.mark.parametrize('event,route,field', [('booking_updated', 'staff_booking_edit', 'notify_customer'),
    ('booking_canceled', 'reservation_cancel', 'email_customers')])
@pytest.mark.parametrize('choice', [True, False])
def test_reservation_forms_use_saved_default(notifications, event, route, field, choice):
    item = booked(notifications)
    assert save(notifications, **{event: choice}).status_code == 302
    response = notifications.client.get(url(notifications, route, public_id=item.public_id))
    assert response.status_code == 200
    assert response.context['form'][field].value() is choice


def test_school_stop_blocks_failed_resend_even_after_restore(notifications, mailoutbox):
    s = notifications
    message = failed(s)
    original = s.school.feature_flags
    for flags in ({**original, "email_notifications_enabled": False}, original):
        s.school.feature_flags = flags
        s.school.save(update_fields=["feature_flags"])
        path = url(s, 'message_detail', public_id=message.public_id) + '?history=1'
        response = s.client.post(path, {'action': 'resend', 'confirm': 'yes'})
        assert response.status_code == 400
        message.refresh_from_db()
        assert message.state == 'failed' and not mailoutbox


def test_failed_resend_preserves_snapshot_and_sends_once(notifications, mailoutbox):
    s = notifications
    message = failed(s)
    before = (message.subject, message.body, message.payload_digest)
    path = url(s, 'message_detail', public_id=message.public_id) + '?history=1'
    assert b'data-message-resend' in s.client.get(path).content
    assert s.client.post(path, {'action': 'resend', 'confirm': 'yes'}).status_code == 200
    assert s.client.post(path, {'action': 'resend', 'confirm': 'yes'}).status_code == 400
    message.refresh_from_db()
    assert (message.subject, message.body, message.payload_digest) == before
    assert message.state == 'queued' and message.attempts == 3
    assert messaging.process_batch(s.profile.pk) == 1 and len(mailoutbox) == 1
    assert messaging.process_batch(s.profile.pk) == 0


@pytest.mark.parametrize('change', ['uncertain', 'sent', 'sending', 'draft', 'limit', 'disabled', 'stale', 'role'])
def test_resend_rejects_unsafe_states(notifications, change):
    s = notifications
    message = failed(s)
    if change in {'uncertain', 'sent', 'sending', 'draft'}:
        message.state = change
        if change == 'sending':
            message.lease_token = uuid.uuid4()
            message.lease_expires_at = timezone.now() + timedelta(minutes=2)
    elif change == 'limit':
        message.attempts = 5
    elif change == 'stale':
        message.notice_signature = 'outdated'
    elif change == 'disabled':
        save(s)
    else:
        SchedulingMembership.objects.filter(user=s.user).update(role='scheduler')
    message.save()
    response = s.client.post(url(s, 'message_detail', public_id=message.public_id) + '?history=1',
        {'action': 'resend', 'confirm': 'yes'})
    assert response.status_code == (404 if change == 'role' else 400)
    message.refresh_from_db()
    assert message.state != 'queued'


def test_party_reminder_can_send_without_confirmation_and_stops_when_disabled(notifications, booking, monkeypatch, mailoutbox):
    from scheduling import guest_lists
    from scheduling.models import Reservation
    s = notifications
    Reservation.objects.filter(pk=booking.pk).update(created_at=timezone.now() - timedelta(days=2))
    assert save(s, party_reminder=True).status_code == 302
    deadline = timezone.now()
    monkeypatch.setattr(guest_lists, 'due_at', lambda item: deadline)
    party_notifications.capture_for_reservation(booking.pk)
    message = BookingMessage.objects.get(reservation=booking)
    assert message.notice_kind == 'reminder'
    assert save(s, party_confirmation=True).status_code == 302
    assert messaging.process_batch(s.profile.pk) == 1
    message.refresh_from_db()
    assert message.state == 'suppressed' and not mailoutbox


@pytest.mark.parametrize('kind', ['party', 'workshop'])
def test_appointment_preferences_independent_and_rechecked_at_delivery(notifications, booking, kind, mailoutbox):
    from scheduling import appointment_reminders
    from scheduling.models import Reservation
    from unittest.mock import patch
    s = notifications
    item = booking if kind == 'party' else booked(s)
    event = kind + '_appointment_reminder'
    assert save(s, **{event: True}).status_code == 302
    due = item.starts_at - timedelta(hours=24)
    Reservation.objects.filter(pk=item.pk).update(created_at=due - timedelta(days=1))
    with patch('django.utils.timezone.now', return_value=due):
        party_notifications.capture_for_reservation(item.pk)
        message = BookingMessage.objects.get(reservation=item, notice_kind=appointment_reminders.KIND)
    other = ('workshop' if kind == 'party' else 'party') + '_appointment_reminder'
    assert save(s, **{other: True}).status_code == 302
    with patch('django.utils.timezone.now', return_value=due):
        assert messaging.process_batch(s.profile.pk) == 1
    message.refresh_from_db()
    assert message.state == 'suppressed' and not mailoutbox


@pytest.mark.parametrize("kind", ["party", "workshop"])
def test_appointment_due_while_off_never_sends_after_restore(notifications, booking, kind, mailoutbox):
    from scheduling.models import Reservation
    s = notifications
    item = booking if kind == "party" else booked(s)
    event = kind + "_appointment_reminder"
    assert save(s).status_code == 302
    start = timezone.now() + timedelta(hours=23)
    Reservation.objects.filter(pk=item.pk).update(created_at=timezone.now() - timedelta(days=2),
        starts_at=start, ends_at=start + timedelta(hours=1))
    assert save(s, **{event: True}).status_code == 302
    party_notifications.capture_for_reservation(item.pk)
    assert not BookingMessage.objects.filter(reservation=item).exists() and not mailoutbox


def test_missing_choice_never_uses_old_flag_or_template(stock):
    stock.profile.party_notifications_enabled = True
    template(stock, booking_event='party_confirmation', is_active=False)
    assert not preferences.enabled(stock.profile, 'party_confirmation')


@pytest.mark.django_db(transaction=True)
def test_concurrent_resends_only_queue_once(notifications):
    message = failed(notifications)
    def retry():
        close_old_connections()
        try:
            messaging.change_message(notifications.user, notifications.school.slug, message.public_id, 'resend')
            return True
        except ValidationError:
            return False
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: retry(), range(2)))
    assert sorted(results) == [False, True]
    assert BookingMessage.objects.filter(pk=message.pk, state='queued').count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_preferences_migration_preserves_existing_flags():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    target = [('scheduling', '0083_notification_event_since'), ('core', '0090_school_email_notifications_since')]
    try:
        executor.migrate(target)
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        school = apps.get_model('core', 'School').objects.create(slug='migration-preferences')
        old = apps.get_model('scheduling', 'SchedulingProfile').objects.create(school_id=school.pk,
            enabled=True, party_notifications_enabled=True, workshop_notifications_enabled=False,
            appointment_reminders_enabled=True, payment_confirmations_enabled=True,
            notification_preferences={"workshop_appointment_reminder": False})
        for event in ("payment_received", "party_appointment_reminder", "party_confirmation"):
            apps.get_model('core', 'SchoolEmailTemplate').objects.create(school_id=school.pk, purpose="bookings",
                name=event, booking_event=event, is_active=False, subject="Existing", body="Existing")
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        updated = SchedulingProfile.objects.get(pk=old.pk)
        assert updated.school.automatic_email_preferences == {}
        assert updated.school.automatic_email_since == {}
        assert updated.notification_preferences == {key: key in {'party_confirmation', 'party_reminder'}
                                                    for key in preferences.AUTOMATIC}
        assert updated.notification_event_since == {}
        assert updated.party_notifications_enabled and not updated.workshop_notifications_enabled
    finally:
        MigrationExecutor(connection).migrate(latest)
