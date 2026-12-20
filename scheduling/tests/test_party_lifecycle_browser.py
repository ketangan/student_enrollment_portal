"""Package inquiry, staff approval, deposit, guest choices and balance in the UI."""
import os
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from playwright.sync_api import expect

from core.payments.models import PaymentAttempt
from core.payments.service import totals
from scheduling import guest_lists, party_notifications
from scheduling.message_models import BookingMessage
from scheduling.tests.test_staff_booking_journeys_browser import record_cash
from scheduling.models import PartyPackage, PartyRequest, PartySlot, Reservation
from scheduling.tests.test_plushie_checkout_browser import checkout_studio, fake_provider, paid_event
from scheduling.tests.test_incoming_stock_browser import incoming_workshop, stock, local
from scheduling.tests.test_inventory import url
from testing.browser import db_call, sign_in, assert_fits

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


def choose_datetime(page, day):
    page.locator('#id_starts_at').click()
    picker = page.get_by_role('dialog', name='Choose date and time', exact=True)
    target = picker.locator(f'.flatpickr-day[aria-label="{day.strftime("%B")} {day.day}, {day.year}"]')
    if target.count() == 0:
        picker.get_by_role('button', name='Next month').click()
    target.click()
    picker.locator('.flatpickr-hour').fill('12')
    picker.locator('.flatpickr-minute').fill('00')
    picker.get_by_role('button', name='PM', exact=True).click()
    picker.get_by_role('button', name='Close', exact=True).click()


@pytest.mark.parametrize('mode,width,height', [('review', 1440, 900), ('direct', 768, 1024)])
def test_party_booking_deposit_guest_choices_headcount_and_balance(
        checkout_studio, live_server, browser_page, settings, monkeypatch, mode, width, height):
    s, page = checkout_studio, browser_page
    def prepare():
        s.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
        s.profile.save()
        package = PartyPackage.objects.create(offering=s.offering, name='Birthday package',
            participant_limit=2, additional_participant_limit=3, additional_participant_price=Decimal('25'),
            total=Decimal('100'), deposit=Decimal('50'), tax_rate=Decimal('10'), duration_minutes=120,
            room=s.room, space='exclusive', booking_mode=mode, is_published=True)
        slot = PartySlot.objects.create(package=package, starts_at=s.session.starts_at + timedelta(days=2))
        return package, slot
    package, slot = db_call(prepare)
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + url(s, 'staff_party_create') + f'?offering={s.offering.pk}')
    page.locator('[name=package]').select_option(str(package.pk))
    if mode == 'direct':
        page.locator('[name=party_slot]').select_option(str(slot.pk))
    else:
        choose_datetime(page, (s.session.starts_at - timedelta(days=10)).date())
    page.locator('[name=group_size]').fill('2')
    page.locator('[name=age_range]').fill('8-10')
    page.locator('[name=occasion]').fill('Birthday')
    page.locator('[name=birthday_name]').fill('Alex')
    page.locator('[name=birthday_age]').fill('8')
    page.locator('[name=organizer_name]').fill('Party Host')
    page.locator('[name=organizer_email]').fill('party-host@example.invalid')
    page.locator('#party-submit').click()
    if mode == 'review':
        expect(page.get_by_role('button', name='Save review')).to_be_visible()
        assert db_call(lambda: Reservation.objects.count()) == 0
        page.locator('[name=proposed_total]').fill('110')
        page.locator('[name=proposed_deposit]').fill('50')
        # Room is configured by the selected package; still exercise approval.
        page.locator('[name=status]').select_option('reviewed')
        page.get_by_role('button', name='Save review').click()
        page.get_by_role('link', name='Create reservation', exact=True).click()
        page.locator('[name=online]').check()
        page.locator('[name=confirm]').check()
        page.get_by_role('button', name='Create reservation', exact=True).click()
    expect(page.locator('[data-reservation-workspace]')).to_be_visible()
    item = db_call(lambda: Reservation.objects.select_related('order', 'party_request').get())
    assert item.state == 'confirmed' and item.quantity == 2 and item.order.total_cents == 11000
    assert db_call(lambda: PartyRequest.objects.count()) == 1
    from scheduling.checkout import payment_token
    payment = live_server.url + url(s, 'customer_payment', token=db_call(lambda: payment_token(item)))
    if mode == 'review':
        page.context.clear_cookies()
        fake_provider(page, live_server)
        page.goto(payment)
        page.get_by_role('button', name='Continue to payment', exact=True).click()
        expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
        attempt = db_call(lambda: PaymentAttempt.objects.select_related('order').get())
        assert attempt.amount_cents == 5000
        db_call(lambda: paid_event(attempt, settings))
    else:
        assert item.order.account_id is None
        record_cash(page, '50')
        page.context.clear_cookies()
    guest_path = live_server.url + url(s, 'guest_list', token=db_call(lambda: guest_lists.token_for(item)))
    page.goto(guest_path)
    for index, name in enumerate(['Alex Guest', 'Morgan Guest']):
        rows = page.locator('#material-rows .guest-row')
        if rows.count() <= index:
            page.get_by_role('button', name='Add next', exact=True).click()
        row = rows.nth(index)
        row.locator('[name$="-guest_name"]').fill(name)
        row.locator('[name$="-guest_age"]').fill('8')
        row.get_by_role('button', name='Cat', exact=True).click()
        row.get_by_role('button', name='Blue', exact=True).click()
    page.get_by_role('button', name='Submit guest list', exact=True).click()
    expect(page.get_by_text('Guest list submitted. The studio has your selections.', exact=True)).to_be_visible()
    db_call(item.refresh_from_db)
    assert not item.snapshot['guest_selections_pending']
    assert db_call(lambda: len(item.party_request.materials)) == 2
    db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    due = db_call(lambda: guest_lists.due_at(item))
    assert due is not None
    with monkeypatch.context() as clock:
        clock.setattr(timezone, 'now', lambda: due + timedelta(minutes=1))
        db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    assert db_call(lambda: BookingMessage.objects.filter(reservation=item, notice_kind='confirmation').count()) == 1
    assert not db_call(lambda: BookingMessage.objects.filter(reservation=item, notice_kind='reminder').exists())
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + url(s, 'staff_booking_edit', public_id=item.public_id))
    page.locator('[name=quantity]').fill('3')
    page.locator('[data-reservation-save]').click()
    expect(page.get_by_text('Changes are not saved yet.', exact=False)).to_be_visible()
    expect(page.locator('[data-booking-notification]')).to_have_attribute('data-mounted', '1')
    page.get_by_role('button', name='Confirm changes', exact=True).click()
    expect(page.locator('[data-reservation-workspace]')).to_be_visible()
    db_call(item.refresh_from_db)
    item = db_call(lambda: Reservation.objects.select_related('order', 'party_request').get(pk=item.pk))
    assert item.quantity == 3 and item.order.total_cents == 13750
    assert db_call(lambda: totals(item.order)['net_cents']) == 5000
    assert db_call(lambda: len(item.party_request.materials)) == 2
    if mode == 'review':
        page.context.clear_cookies()
        page.goto(payment + '?action=payment')
        expect(page.locator('.price-due')).to_contain_text('$87.50')
        page.get_by_role('button', name='Continue to payment', exact=True).click()
        expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
        balance = db_call(lambda: PaymentAttempt.objects.select_related('order').latest('pk'))
        assert balance.amount_cents == 8750
        db_call(lambda: paid_event(balance, settings))
        page.goto(payment)
        expect(page.locator('.price-due')).to_contain_text('$0.00')
    else:
        record_cash(page, '87.50')
        page.reload()
        assert db_call(lambda: PaymentAttempt.objects.count()) == 0
    assert db_call(lambda: totals(item.order)['outstanding_cents']) == 0
    assert db_call(lambda: item.order.entries.filter(kind='payment').count()) == 2
    assert db_call(lambda: Reservation.objects.count()) == 1
    assert_fits(page)
