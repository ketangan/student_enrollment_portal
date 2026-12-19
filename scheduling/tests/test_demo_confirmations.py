from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from scheduling import party_notifications, reservation_email
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation
from .test_demo_manual_email import demo
from .test_guest_lists import booking
from .test_inventory import stock, reserve, confirm

pytestmark = pytest.mark.django_db


@pytest.fixture
def delivery(monkeypatch):
    sent = []
    class Transport:
        def send_messages(self, messages):
            sent.extend(messages)
            return 1
    monkeypatch.setattr(party_notifications, "get_school_email_connection", lambda school: Transport())
    return sent


def test_booking_only_transition_preserves_receipts_without_inquiry_mail(
        demo, delivery, settings, mailoutbox, request):
    from core.services.notifications import send_lead_confirmation
    from core.tests.factories import LeadFactory

    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    settings.DEMO_BASE_URL = "https://demo.example.invalid"
    school = demo.school
    school.feature_flags["email_notifications_enabled"] = False
    school.automatic_email_preferences = {}
    school.save(update_fields=["feature_flags", "automatic_email_preferences"])
    demo.profile.notification_preferences.update(
        party_confirmation=True, party_reminder=True, workshop_confirmation=True)
    demo.profile.save(update_fields=["notification_preferences"])
    call_command("prepare_email_preferences", school=school.slug, environment="demo", approve="none")
    school.refresh_from_db()
    assert not school.allows_email()
    paused = reserve(demo)
    confirm(demo, paused)
    call_command("process_party_notifications", all_schools=True)
    assert not delivery

    # Rehearse an explicit Ops resume before reopening intake, never a new default.
    school.feature_flags["email_notifications_enabled"] = True
    school.save(update_fields=["feature_flags"])
    assert school.features.leads_enabled and not any(school.automatic_email_preferences.values())
    lead = LeadFactory(school=school, email="inquiry@example.invalid")
    assert not send_lead_confirmation(lead=lead, school=school, config_raw={}, school_name="Studio")
    party = request.getfixturevalue("booking")
    workshop = reserve(demo)
    confirm(demo, workshop)
    for _ in range(2):
        call_command("process_party_notifications", all_schools=True)
    sent = BookingMessage.objects.filter(state="sent", notice_kind="confirmation")
    assert set(sent.values_list("reservation_id", flat=True)) == {party.pk, workshop.pk}
    assert len(delivery) == 2 and not mailoutbox


@pytest.mark.parametrize("kind", ["workshop", "party"])
def test_new_demo_confirmation_to_actual_recipient_once(demo, booking, delivery, kind, settings):
    settings.DEMO_BASE_URL = "https://demo.example.invalid"
    item = booking if kind == "party" else reserve(demo)
    if kind == "workshop":
        confirm(demo, item)
    demo.profile.notification_preferences.update(party_confirmation=True, party_reminder=True, workshop_confirmation=True)
    demo.profile.save()
    for _ in range(2):
        call_command("process_party_notifications", all_schools=True)
    message = BookingMessage.objects.get(reservation=item, notice_kind="confirmation")
    assert message.state == "sent" and message.attempts == 1
    assert len([email for email in delivery if email.to == [message.recipient]]) == 1
    assert message.recipient == (item.party_request.organizer_email if kind == "party" else item.workshop_request.purchaser_email)
    assert "https://demo.example.invalid/bookings/" in message.body
    assert message.subject.startswith("[Demo] ")
    assert "not a real reservation" in message.body


@pytest.mark.parametrize("change", ["old", "off", "live", "canceled", "past"])
def test_demo_cannot_backfill_or_send_ineligible_confirmation(demo, booking, delivery, change):
    demo.profile.notification_preferences.update(party_confirmation=change != "off", party_reminder=change != "off")
    demo.profile.save()
    if change == "old":
        Reservation.objects.filter(pk=booking.pk).update(created_at=demo.profile.demo_notifications_since - timedelta(seconds=1))
    elif change == "live":
        booking.order.environment = "live"; booking.order.save()
    elif change == "canceled":
        booking.state = "canceled"; booking.save()
    elif change == "past":
        Reservation.objects.filter(pk=booking.pk).update(starts_at=timezone.now()-timedelta(hours=2), ends_at=timezone.now()-timedelta(hours=1))
    call_command("process_party_notifications", all_schools=True)
    assert not delivery
    assert not BookingMessage.objects.filter(state="sent").exists()


def test_disable_after_queue_suppresses_without_transport(demo, booking, delivery):
    demo.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
    demo.profile.save()
    party_notifications.capture_for_reservation(booking.pk)
    message = BookingMessage.objects.get()
    assert message.state == "queued"
    demo.profile.notification_preferences.update(party_confirmation=False, party_reminder=False)
    demo.profile.save()
    party_notifications.process(demo.profile.pk)
    message.refresh_from_db()
    assert message.state == "suppressed" and not delivery


def test_old_queued_messages_and_reminders_are_not_replayed(demo, booking, delivery):
    demo.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
    demo.profile.save()
    Reservation.objects.filter(pk=booking.pk).update(created_at=demo.profile.demo_notifications_since - timedelta(days=1))
    for kind in ("confirmation", "reminder"):
        BookingMessage.objects.create(profile=demo.profile, reservation=booking, notice_kind=kind,
            event_key=kind, group_key=kind, recipient=booking.party_request.organizer_email, subject="Old", body="Old", state="queued")
    call_command("process_party_notifications", all_schools=True)
    assert not delivery and BookingMessage.objects.filter(state="queued").count() == 2


def test_production_is_never_enabled_by_demo_policy(demo, booking):
    demo.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
    demo.profile.save()
    demo.school.is_demo = False; demo.school.save()
    booking.refresh_from_db()
    assert not reservation_email.demo_confirmation_allowed(booking)


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_demo_notification_migration_keeps_old_records_and_switches():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [("scheduling", "0058_lesson_booking_enrollment_submission")]
    try:
        executor.migrate(old)
        # Other apps can remain ahead of the scheduling rollback target.
        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
        school = apps.get_model("core", "School").objects.create(slug="migration-demo-email", is_demo=True)
        profile = apps.get_model("scheduling", "SchedulingProfile").objects.create(
            school=school, enabled=True, party_notifications_enabled=False, workshop_notifications_enabled=True)
        before = timezone.now()
        MigrationExecutor(connection).migrate(latest)
        from scheduling.models import SchedulingProfile
        updated = SchedulingProfile.objects.get(pk=profile.pk)
        assert before <= updated.demo_notifications_since <= timezone.now()
        assert not updated.party_notifications_enabled and updated.workshop_notifications_enabled
        assert updated.created_at == profile.created_at < updated.demo_notifications_since
    finally:
        MigrationExecutor(connection).migrate(latest)
