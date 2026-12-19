from datetime import timedelta
import uuid

import pytest
from django.core.exceptions import ValidationError

from scheduling import booking_edits, booking_update_notifications as notices, party_notifications
from scheduling.message_models import BookingMessage
from scheduling.models import PartyRequest
from scheduling.tests.test_booking_edits import edit_data, save
from scheduling.tests.test_staff_workshops import intake, create
from scheduling.tests.test_inventory import stock

pytestmark = pytest.mark.django_db


def updates(item):
    return BookingMessage.objects.filter(reservation=item, notice_kind=notices.KIND)


@pytest.mark.parametrize("notify", [True, False])
def test_price_only_workshop_edit_uses_existing_update_email_once(intake, notify):
    s = intake
    item = create(s)
    body = edit_data(s, item, price_adjustment="-10", notify_customer="on" if notify else "",
        adjustment_note="Internal adjustment", customer_message="Courtesy discount applied.")
    _, form, preview = save(s, item, body)
    assert preview and not updates(item).exists()
    body["review_token"] = form.data["review_token"]
    saved, _, _ = save(s, item, body)
    save(s, saved, body)
    assert updates(saved).count() == int(notify)
    if notify:
        message = updates(saved).get()
        assert "Balance due: USD 120.00" in message.body
        assert "Courtesy discount applied." in message.body
        assert "Internal adjustment" not in message.body
        assert party_notifications.deliverable(message)


@pytest.mark.parametrize("branded", [False, True])
def test_custom_note_is_escaped_and_templates_keep_balance(intake, branded):
    from scheduling import booking_email_templates as emails
    s = intake
    s.school.feature_flags = {"enable_email_branding": True}
    s.school.use_email_branding = branded
    s.school.save()
    emails.seed_defaults(s.profile)
    item = create(s)
    saved, form, _ = save(s, item, edit_data(s, item, purchaser_name="Changed",
        notify_customer="on", customer_message="<script>alert(1)</script>"))
    assert saved and not form.errors
    message = updates(item).get()
    text, html = emails.presentation(message.body, message.email_layout)
    assert "<script>" not in html
    assert "Balance due" in text and "130.00" in text
    assert "alert(1)" in text


def test_edit_page_exposes_original_values_and_default_notification(intake):
    s = intake
    item = create(s)
    response = s.client.get(f"/bookings/{s.school.slug}/reservations/{item.public_id}/edit/")
    assert response.status_code == 200
    assert response.context["form"]["notify_customer"].value() is True
    assert response.context["booking_change_fields"]
    assert b'data-booking-notification' in response.content
    assert b'class="reservation-editor setup-editor-surface session-editor-surface"' in response.content
    popup = s.client.get(f"/bookings/{s.school.slug}/reservations/{item.public_id}/edit/", HTTP_X_CALENDAR_EDITOR="1")
    assert popup.status_code == 200
    assert b'class="reservation-editor"' in popup.content
    assert b'<h2>Edit Reservation</h2>' in popup.content


def test_update_captured_once_with_note_and_stale_delivery_suppressed(intake):
    s = intake
    item = create(s)
    body = edit_data(s, item, purchaser_name="Updated customer", notify_customer="on",
        customer_message="Please arrive ten minutes early.")
    saved, form, preview = save(s, item, body)
    assert saved and not form.errors and not preview
    message = updates(saved).get()
    assert "Please arrive ten minutes early." in message.body
    assert "Balance due:" in message.body
    assert party_notifications.deliverable(message)
    save(s, saved, body)
    assert updates(saved).count() == 1
    party_notifications.capture_for_reservation(saved.pk)
    assert not BookingMessage.objects.filter(reservation=saved, notice_kind="confirmation",
        created_at__gt=message.created_at).exists()
    saved.workshop_request.purchaser_email = "changed@example.invalid"
    saved.workshop_request.save()
    assert not party_notifications.deliverable(message)


@pytest.mark.parametrize("change,notify", [(False, True), (True, False)])
def test_no_change_or_opt_out_does_not_send_update_or_new_confirmation(intake, change, notify):
    s = intake
    item = create(s)
    count = BookingMessage.objects.count()
    values = edit_data(s, item, notify_customer="on" if notify else "",
        purchaser_name="Different" if change else item.workshop_request.purchaser_name)
    saved, form, _ = save(s, item, values)
    assert saved and not form.errors
    assert not updates(item).exists()
    if change:
        party_notifications.capture_for_reservation(saved.pk)
        assert BookingMessage.objects.count() == count


def test_invalid_edit_and_disabled_notifications_do_not_capture(intake):
    s = intake
    item = create(s)
    with pytest.raises(ValidationError):
        save(s, item, edit_data(s, item, edit_token="bad", notify_customer="on"))
    assert not updates(item).exists()
    s.school.feature_flags = {**s.school.feature_flags, "email_notifications_enabled": False}
    s.school.save()
    saved, _, _ = save(s, item, edit_data(s, item, purchaser_name="Changed", notify_customer="on"))
    assert saved and not updates(item).exists()


def test_note_length_and_price_preview_do_not_enqueue(intake):
    s = intake
    item = create(s)
    saved, form, _ = save(s, item, edit_data(s, item, customer_message="x" * 1001))
    assert not saved and "customer_message" in form.errors
    values = edit_data(s, item, quantity="3", notify_customer="on")
    saved, form, preview = save(s, item, values)
    assert not saved and preview and not updates(item).exists()
    values["review_token"] = form.data["review_token"]
    saved, form, _ = save(s, item, values)
    assert saved and not form.errors
    message = updates(item).get()
    assert "Participants: 3" in message.body
    assert "Balance due: USD 195.00" in message.body


def test_party_update_preserves_deposit_and_does_not_repeat_confirmation(intake):
    from scheduling import reservations
    s = intake
    s.profile.party_notifications_enabled = True
    s.profile.save()
    source = PartyRequest.objects.create(offering=s.offering, organizer_name="Party", organizer_email="party@example.invalid",
        starts_at=s.session.starts_at + timedelta(days=4), ends_at=s.session.ends_at + timedelta(days=4),
        group_size=2, space="exclusive", room=s.room, proposed_total=100, proposed_deposit=50, status="reviewed",
        offering_snapshot={"workshop": s.offering.name, "timezone": "UTC"},
        submission_key=uuid.uuid4(), submission_digest="party", browser_digest="party")
    item = reservations.create_reservation(s.user, s.school.slug, "party", source.public_id)
    reservations.settle_offline(s.user, s.school.slug, item.public_id, key=uuid.uuid4(), kind="payment", amount_cents=5000, reference="Deposit")
    item.refresh_from_db()
    values = edit_data(s, item, starts_at=(item.starts_at + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
        notify_customer="on", customer_message="See you then.")
    saved, form, _ = save(s, item, values)
    assert saved and not form.errors
    message = updates(item).get()
    assert party_notifications.deliverable(message)
    assert "Balance due: USD 50.00" in message.body
    party_notifications.capture_for_reservation(saved.pk)
    assert not BookingMessage.objects.filter(reservation=saved, notice_kind="confirmation", created_at__gt=message.created_at).exists()
