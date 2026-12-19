"""Public party revisions and the current staff email-to-payment handoff."""
import os
import re
from datetime import timedelta
from decimal import Decimal

import pytest
from playwright.sync_api import expect

from core.models import SchoolEmailTemplate
from core.payments.models import PaymentAccount, PaymentAttempt
from core.payments.service import totals
from scheduling import messaging, party_notifications
from scheduling.message_models import BookingMessage
from scheduling.models import PartyPackage, PartySlot, Reservation
from scheduling.tests.test_plushie_checkout_browser import checkout_studio, fake_provider, paid_event
from scheduling.tests.test_incoming_stock_browser import incoming_workshop, stock, local, capture
from scheduling.tests.test_guest_lists import booking
from scheduling.tests.test_inventory import url
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.mark.parametrize('width', [1440, 390])
def test_public_party_review_change_headcount_then_pay(checkout_studio, live_server, browser_page, settings, width):
    s, page = checkout_studio, browser_page
    def prepare():
        package = PartyPackage.objects.create(offering=s.offering, name='Birthday package',
            participant_limit=2, additional_participant_limit=3, additional_participant_price=Decimal('25'),
            total=Decimal('100'), deposit=Decimal('50'), tax_rate=Decimal('10'), duration_minutes=120,
            room=s.room, space='exclusive', booking_mode='direct', is_published=True)
        return package, PartySlot.objects.create(package=package, starts_at=s.session.starts_at + timedelta(days=2))
    package, slot = db_call(prepare)
    page.set_viewport_size({'width': width, 'height': 900})
    fake_provider(page, live_server)
    page.goto(live_server.url + url(s, 'party_start') + f'?offering={s.offering.pk}')
    page.locator('[name=package]').select_option(str(package.pk))
    from zoneinfo import ZoneInfo
    day = slot.starts_at.astimezone(ZoneInfo(s.location.timezone_name)).date()
    calendar = page.locator('#party-date-calendar')
    date = calendar.locator(f'.flatpickr-day[aria-label="{day.strftime("%B")} {day.day}, {day.year}"]:not(.nextMonthDay):not(.prevMonthDay)')
    if date.count() == 0:
        calendar.locator('.flatpickr-next-month').click()
    date.click()
    page.get_by_role('group', name='Available party times').get_by_role('button').click()
    page.get_by_role('button', name='Your group', exact=False).click()
    page.locator('[name=participant_estimate]').fill('2')
    page.locator('[name=age_range]').fill('8-10')
    page.locator('[name=occasion]').fill('Family celebration')
    page.locator('[name=organizer_name]').fill('Public Party Host')
    page.locator('[name=organizer_email]').fill('public-party@example.invalid')
    page.get_by_role('button', name='Review & pay', exact=False).click()
    expect(page.locator('#party-review-details')).to_be_visible()
    expect(page.locator('#party-total')).to_contain_text('110.00')
    page.get_by_role('button', name='Edit details', exact=True).click()
    page.locator('[name=participant_estimate]').fill('3')
    page.get_by_role('button', name='Review & pay', exact=False).click()
    expect(page.locator('#party-total')).to_contain_text('137.50')
    expect(page.get_by_role('heading', name='Before you book', exact=True)).to_be_visible()
    expect(page.locator('.party-acknowledgments input[type=checkbox]:visible')).to_have_count(3)
    for box in page.locator('.party-acknowledgments input[type=checkbox]:visible').all():
        box.check()
    assert not db_call(lambda: Reservation.objects.exists())
    assert_fits(page)
    capture(page, 'public-party-revised-review')
    page.locator('#party-submit').click()
    expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
    item = db_call(lambda: Reservation.objects.select_related('order').get())
    attempt = db_call(lambda: PaymentAttempt.objects.select_related('order').get())
    assert item.quantity == 3 and item.state == 'held' and item.order.total_cents == 13750
    assert attempt.amount_cents == 5000 and s.provider_calls == [attempt.pk]
    db_call(lambda: paid_event(attempt, settings))
    db_call(item.refresh_from_db)
    assert item.state == 'confirmed'
    assert db_call(lambda: totals(item.order)['outstanding_cents']) == 8750
    assert db_call(lambda: item.order.entries.count()) == 1


def test_staff_saved_payment_email_statement_to_customer_checkout(
        checkout_studio, booking, live_server, browser_page, settings, mailoutbox):
    s, item, page = checkout_studio, booking, browser_page
    def prepare():
        s.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
        s.profile.save()
        item.order.account = PaymentAccount.objects.get(school=s.school)
        item.order.merchant_reference = item.order.account.reference
        item.order.deposit_cents = 2500
        item.order.save()
        return SchoolEmailTemplate.objects.create(school=s.school, purpose='bookings', name='Deposit request',
            subject='Deposit for {{first_name}}', body='<p>Please pay your deposit.</p>', booking_link='payment')
    template = db_call(prepare)
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + url(s, 'reservation_detail', public_id=item.public_id))
    page.locator('[data-email-open]').click()
    composer = page.locator('#reservation-email-dialog')
    composer.locator('[name=template]').select_option(str(template.pk))
    expect(composer.locator('[name=subject]')).to_have_value('Deposit for Host')
    expect(composer.locator('[data-email-link-note]')).to_contain_text('$25.00')
    composer.locator('[name=document]').select_option('statement')
    capture(page, 'saved-payment-email-statement')
    composer.get_by_role('button', name='Send email', exact=True).click()
    expect(composer).not_to_be_visible()
    message = db_call(lambda: BookingMessage.objects.get(notice_kind='manual_payment'))
    assert message.recipient == 'host@example.invalid' and message.document_snapshot['kind'] == 'statement'
    # Local manual messages are intentionally drafts. Use the established capture
    # simulator to exercise rendering/delivery without enabling external email.
    db_call(lambda: BookingMessage.objects.filter(pk=message.pk).update(state='queued'))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['host@example.invalid']
    assert mailoutbox[0].attachments[0].content.startswith(b'%PDF')
    link = re.search(r'href="([^"]+/pay/[^\"]+)"', mailoutbox[0].body).group(1)
    assert link.startswith(live_server.url + '/')
    mailoutbox.clear()
    page.context.clear_cookies()
    fake_provider(page, live_server)
    page.goto(link)
    page.get_by_role('button', name='Continue to payment', exact=True).click()
    expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
    attempt = db_call(lambda: PaymentAttempt.objects.select_related('order').get())
    assert attempt.amount_cents == 2500
    db_call(lambda: paid_event(attempt, settings))
    db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert db_call(lambda: item.order.entries.count()) == 1
    assert db_call(lambda: totals(item.order)['outstanding_cents']) == 7500
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['host@example.invalid']
    assert db_call(lambda: BookingMessage.objects.filter(reservation=item, notice_kind='confirmation').count()) == 1
