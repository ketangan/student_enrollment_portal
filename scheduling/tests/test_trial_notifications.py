from unittest.mock import Mock
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import os

import pytest
from django.core.management import call_command
from django.db import close_old_connections
from django.utils import timezone

from scheduling import trial_notifications as notices, trial_checkout as payment
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer
from scheduling.tests.test_trial_checkout import trial, reserve, attempt_for, snapshot

pytestmark = pytest.mark.django_db


def hosted(trial, settings):
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    settings.DEBUG = False
    trial.school.automatic_email_preferences = {'trial_updates': True}
    trial.school.save(update_fields=['automatic_email_preferences'])


def confirm(trial, settings):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    hosted(trial, settings)
    payment.settle_snapshot(attempt, snapshot(attempt))
    return booking, attempt


def transport(monkeypatch, result=1):
    connection = Mock()
    connection.send_messages.side_effect = result if isinstance(result, Exception) else None
    connection.send_messages.return_value = result
    monkeypatch.setattr('scheduling.party_notifications.get_school_email_connection', lambda school: connection)
    return connection


@pytest.mark.parametrize("master", [True, False])
@pytest.mark.parametrize("preference", [True, False, None], ids=["on", "off", "missing"])
@pytest.mark.parametrize("before_payment", [True, False], ids=["creation", "delivery"])
def test_trial_email_switches_preserve_booking_without_replay(
        trial, settings, monkeypatch, master, preference, before_payment):
    profile = trial.m['profile']
    school = profile.school
    booking = reserve(trial)
    attempt = attempt_for(booking)
    hosted(trial, settings)
    flags = school.feature_flags
    preferences = school.automatic_email_preferences

    def configure():
        school.feature_flags = {**flags, 'email_notifications_enabled': master}
        school.automatic_email_preferences = {} if preference is None else {'trial_updates': preference}
        school.save(update_fields=['feature_flags', 'automatic_email_preferences'])

    if before_payment:
        configure()
    payment.settle_snapshot(attempt, snapshot(attempt))
    connection = transport(monkeypatch)
    if not before_payment:
        configure()
    allowed = master and preference is True
    notices.process(profile.pk)
    assert connection.send_messages.call_count == int(allowed)
    school.feature_flags = flags
    school.automatic_email_preferences = preferences
    if preference is not True:
        # Restoring the workflow via Email Settings records its activation time.
        school.automatic_email_since = {'trial_updates': timezone.now().isoformat()}
    school.save(update_fields=['feature_flags', 'automatic_email_preferences', 'automatic_email_since'])
    payment.settle_snapshot(attempt, snapshot(attempt))
    notices.process(profile.pk)
    booking.refresh_from_db()
    assert booking.booked_occurrence.state == 'scheduled'
    # A disabled workflow never queues its draft. A school-wide pause or a
    # later withdrawal suppresses delivery instead. Neither may replay.
    expected = 'sent' if allowed else 'suppressed'
    if before_payment and master and not preference:
        expected = 'draft'
    assert booking.notices.get().delivery.state == expected
    assert connection.send_messages.call_count == int(allowed)


def test_preference_restore_does_not_release_previous_trial_receipt(trial, settings, monkeypatch):
    booking, _ = confirm(trial, settings)
    school = trial.school
    connection = transport(monkeypatch)
    school.automatic_email_preferences = {}
    school.save(update_fields=["automatic_email_preferences"])
    assert notices.process(booking.series.profile_id) == 0
    school.automatic_email_preferences = {"trial_updates": True}
    school.automatic_email_since = {"trial_updates": timezone.now().isoformat()}
    school.save(update_fields=["automatic_email_preferences", "automatic_email_since"])
    notices.process(booking.series.profile_id)
    assert booking.notices.get().delivery.state == "suppressed"
    connection.send_messages.assert_not_called()


@pytest.mark.parametrize("paused,trial_enabled", [(True, True), (False, False)], ids=["school-paused", "trial-not-approved"])
def test_snapshot_rejects_queued_trial_without_both_permissions(trial, settings, monkeypatch, paused, trial_enabled):
    from django.core.management.base import CommandError
    booking, _ = confirm(trial, settings)
    school = trial.school
    trial.config.raw["scheduling"]["workflows"]["demo_trial_emails"] = trial_enabled
    monkeypatch.setattr("core.services.config_loader.load_school_config", lambda slug: trial.config)
    school.automatic_email_preferences = {}
    school.feature_flags = {**school.feature_flags, "email_notifications_enabled": not paused}
    school.save(update_fields=["automatic_email_preferences", "feature_flags"])
    with pytest.raises(CommandError, match="Review queued"):
        call_command("prepare_email_preferences", school=school.slug, environment="demo",
                     approve="trial_updates" if trial_enabled else "none", continue_trials=1)
    school.refresh_from_db()
    assert school.automatic_email_preferences == {}
    assert booking.notices.get().delivery.state == "queued"


def test_snapshot_keeps_reviewed_trial_receipt_without_releasing_other_mail(trial, settings, monkeypatch):
    from django.core.management.base import CommandError
    from scheduling.message_models import BookingMessage
    booking, _ = confirm(trial, settings)
    school = trial.school
    message = booking.notices.get().delivery
    assert message.state == "queued"
    trial.config.raw["scheduling"]["workflows"]["demo_trial_emails"] = True
    monkeypatch.setattr("core.services.config_loader.load_school_config", lambda slug: trial.config)
    # Simulate the additive migration on an already operating demo stream.
    school.automatic_email_preferences = {}
    school.save(update_fields=["automatic_email_preferences"])
    connection = transport(monkeypatch)
    unrelated = BookingMessage.objects.create(profile=trial.m["profile"], event_key="workshop",
        group_key="other", recipient="guest@example.invalid", state="queued")
    assert notices.process(message.profile_id) == 0
    args = dict(school=school.slug, environment="demo", approve="trial_updates")
    for count in (None, 2):
        with pytest.raises(CommandError, match="Review queued"):
            call_command("prepare_email_preferences", **args, continue_trials=count)
    message.state = "uncertain"
    message.save(update_fields=["state"])
    with pytest.raises(CommandError, match="Reconcile"):
        call_command("prepare_email_preferences", **args, continue_trials=1)
    message.state = "queued"
    message.save(update_fields=["state"])
    call_command("prepare_email_preferences", **args, continue_trials=1)
    school.refresh_from_db()
    assert school.automatic_email_since == {}
    connection.send_messages.assert_not_called()
    assert notices.process(message.profile_id) == 1
    assert notices.process(message.profile_id) == 0
    connection.send_messages.assert_called_once()
    unrelated.refresh_from_db()
    assert unrelated.state == "queued"


def test_verified_payment_queues_branded_receipt_and_sends_once(trial, settings, monkeypatch):
    booking, attempt = confirm(trial, settings)
    message = booking.notices.get().delivery
    assert message.state == 'queued'
    assert message.email_layout['heading'] == 'Trial lesson confirmed'
    connection = transport(monkeypatch)
    payment.settle_snapshot(attempt, snapshot(attempt))
    assert notices.process(trial.m['profile'].pk) == 1
    assert notices.process(trial.m['profile'].pk) == 0
    message.refresh_from_db()
    assert message.state == 'sent' and message.attempts == 1
    email = connection.send_messages.call_args.args[0][0]
    assert email.to == [booking.contact_email]
    assert 'localhost' not in email.body
    assert email.alternatives and 'Your trial lesson is booked.' in email.alternatives[0][0]


@pytest.mark.parametrize('gate', ['production', 'disabled', 'live_school', 'schedule_off'])
def test_delivery_gates_do_not_activate_other_environments(trial, settings, monkeypatch, gate):
    booking, _ = confirm(trial, settings)
    if gate == 'production': settings.PORTAL_DEPLOYMENT_ENV = 'production'
    if gate == 'disabled':
        trial.school.automatic_email_preferences = {}
        trial.school.save(update_fields=['automatic_email_preferences'])
    if gate == 'live_school':
        trial.school.is_demo = False
        trial.school.save()
    if gate == 'schedule_off':
        trial.m['profile'].lessons_enabled = False
        trial.m['profile'].save()
    connection = transport(monkeypatch)
    assert notices.process(trial.m['profile'].pk) == 0
    connection.send_messages.assert_not_called()
    assert booking.notices.get().delivery.state == 'queued'


def test_maintenance_does_not_backfill_old_drafts(trial, settings, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    settings.DEBUG = False
    payment.settle_snapshot(attempt, snapshot(attempt))
    assert booking.notices.get().delivery.state == 'draft'
    hosted(trial, settings)
    connection = transport(monkeypatch)
    call_command('process_trial_notifications')
    connection.send_messages.assert_not_called()
    assert booking.notices.get().delivery.state == 'draft'


@pytest.mark.parametrize('change', ['cancelled', 'recipient'])
def test_stale_confirmation_suppressed(trial, settings, monkeypatch, change):
    booking, _ = confirm(trial, settings)
    if change == 'cancelled': booking.series.occurrences.update(state='canceled')
    else:
        booking.contact_email = 'changed@example.invalid'
        booking.save()
    connection = transport(monkeypatch)
    assert notices.process(trial.m['profile'].pk) == 1
    connection.send_messages.assert_not_called()
    assert booking.notices.get().delivery.state == 'suppressed'


@pytest.mark.parametrize('result,state', [(0, 'retry'), (TimeoutError(), 'uncertain')])
def test_transport_failure_preserves_shared_retry_safety(trial, settings, monkeypatch, result, state):
    booking, _ = confirm(trial, settings)
    connection = transport(monkeypatch, result)
    assert notices.process(trial.m['profile'].pk) == 1
    assert booking.notices.get().delivery.state == state
    assert notices.process(trial.m['profile'].pk) == 0
    assert connection.send_messages.call_count == 1


@pytest.mark.django_db(transaction=True)
def test_two_trial_workers_cannot_claim_same_receipt(trial, settings):
    booking, _ = confirm(trial, settings)
    def worker(_):
        close_old_connections()
        try:
            message = notices.claim(trial.m['profile'].pk)
            return message.pk if message else None
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, range(2)))
    assert sum(value is not None for value in results) == 1
    assert booking.notices.get().delivery.attempts == 1


def test_late_payment_review_still_notifies_after_lesson_time(trial, settings, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    hosted(trial, settings)
    late = booking.series.occurrences.get().starts_at + timedelta(minutes=1)
    monkeypatch.setattr(timezone, 'now', lambda: late)
    payment.settle_snapshot(attempt, snapshot(attempt))
    assert booking.notices.get().delivery.state == 'queued'
    connection = transport(monkeypatch)
    notices.process(trial.m['profile'].pk)
    assert 'could not be confirmed' in connection.send_messages.call_args.args[0][0].body


@pytest.mark.parametrize('limit', [0, 21])
def test_worker_limit_bounded(limit):
    from django.core.management import CommandError
    with pytest.raises(CommandError): call_command('process_trial_notifications', limit=limit)


def test_worker_failure_is_reported_without_private_error(trial, settings, monkeypatch):
    from io import StringIO
    from django.core.management import CommandError
    hosted(trial, settings)
    monkeypatch.setattr('scheduling.management.commands.process_trial_notifications.process',
        Mock(side_effect=RuntimeError('private transport credentials')))
    output = StringIO()
    with pytest.raises(CommandError, match='1 school'):
        call_command('process_trial_notifications', stderr=output)
    assert 'private transport credentials' not in output.getvalue()


def test_worker_skips_disabled_policy(trial, settings, monkeypatch):
    hosted(trial, settings)
    trial.school.automatic_email_preferences = {}
    trial.school.save(update_fields=['automatic_email_preferences'])
    sender = Mock()
    monkeypatch.setattr('scheduling.management.commands.process_trial_notifications.process', sender)
    call_command('process_trial_notifications')
    sender.assert_not_called()


def test_non_trial_and_wrong_order_messages_cannot_send(trial, settings):
    booking, _ = confirm(trial, settings)
    notice = booking.notices.get()
    message = notice.delivery
    notice.delivery = None
    notice.save(update_fields=['delivery'])
    assert not notices.deliverable(message)
    notice.booking.order.environment = 'live'
    assert not notices.eligible_notice(notice)
    notice.booking.order.environment = 'test'
    notice.booking.order.purpose = 'reservation'
    assert not notices.eligible_notice(notice)


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')
@pytest.mark.parametrize('width,height', [(1280, 800), (390, 844)])
def test_real_trial_receipt_render(trial, settings, browser_page, width, height):
    from core.services.email_branding import presentation
    from testing.browser import db_call, assert_fits
    def render():
        trial.school.feature_flags = {'enable_email_branding': True}
        trial.school.use_email_branding = True
        trial.school.email_brand_name = 'Music Conservatory'
        trial.school.save()
        booking, _ = confirm(trial, settings)
        message = booking.notices.get().delivery
        return presentation(message.body, message.email_layout)[1]
    html = db_call(render)
    browser_page.set_viewport_size({'width': width, 'height': height})
    browser_page.set_content(html)
    assert_fits(browser_page)
    assert browser_page.get_by_role('heading', name='Trial lesson confirmed').is_visible()
    assert browser_page.get_by_text('Music Conservatory', exact=True).is_visible()
    output = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    output.mkdir(parents=True, exist_ok=True)
    browser_page.screenshot(path=str(output / f'trial-receipt-{width}.png'), full_page=True)
