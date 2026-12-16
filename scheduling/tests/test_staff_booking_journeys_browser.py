"""Staff submits real booking/payment/calendar forms and checks persisted outcomes."""
import os
from datetime import timedelta

import pytest
from playwright.sync_api import expect

from core.payments.service import totals
from scheduling import messaging
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation, Session
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_staff_workshops import intake
from scheduling.tests.test_session_changes import notifications, booked
from scheduling.tests.test_recurring_session_editor import series, endpoint
from testing.browser import db_call, sign_in, assert_fits

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


def record_cash(page, amount):
    page.locator('[data-payment-dialog="terminal-payment-dialog"]').click()
    dialog = page.locator('#terminal-payment-dialog')
    expect(dialog).to_be_visible()
    dialog.locator('[name=method][value=cash]').check()
    dialog.locator('[name=amount]').fill(amount)
    dialog.locator('[data-payment-submit]').click()
    expect(dialog).not_to_be_visible()


@pytest.mark.parametrize('width,height,browser_page', [
    (1440, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=['browser_page'])
def test_phone_booking_cash_payment_and_calendar_roster(intake, live_server, browser_page, width, height):
    s, page = intake, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + s.path + f'?session={s.session.pk}')
    page.locator('[name=purchaser_name]').fill('Phone family')
    page.locator('[name=purchaser_email]').fill('phone-family@example.invalid')
    page.locator('[name=quantity]').fill('2')
    # Wait for the reservation page's load: its deferred admin.js binds the payment dialog's
    # opener, and the HTML alone is visible before that script has run.
    with page.expect_navigation(wait_until='load'):
        page.get_by_role('button', name='Save', exact=True).click()
    expect(page.locator('[data-reservation-workspace]')).to_be_visible()
    item = db_call(lambda: Reservation.objects.select_related('order', 'workshop_request').get())
    assert item.state == 'confirmed' and item.quantity == 2 and item.session_id == s.session.pk
    assert db_call(lambda: totals(item.order)['outstanding_cents']) == 13000
    assert db_call(lambda: item.workshop_request.participants.filter(selections_deferred=True).count()) == 2
    record_cash(page, '50.00')
    assert db_call(lambda: totals(item.order)['outstanding_cents']) == 8000
    page.reload()
    record_cash(page, '80.00')
    page.reload()
    assert db_call(lambda: totals(item.order)['net_cents']) == 13000
    assert db_call(lambda: item.order.entries.filter(kind='payment', channel='cash').count()) == 2
    assert db_call(lambda: item.order.attempts.count()) == 0
    assert db_call(lambda: BookingMessage.objects.filter(reservation=item, notice_kind='confirmation').count()) == 1
    page.goto(live_server.url + url(s, 'workspace') + '?view=calendar&date=' + s.session.starts_at.date().isoformat())
    page.locator('.ec-event').first.click()
    expect(page.locator('#calendar-detail')).to_contain_text('Phone family')
    assert db_call(lambda: Reservation.objects.count()) == 1
    assert_fits(page)


@pytest.mark.parametrize('scope', ['one', 'following'])
def test_recurring_editor_submits_selected_scope_and_delivers_exact_recipients(
        notifications, live_server, browser_page, mailoutbox, scope):
    s, page = notifications, browser_page
    def prepare():
        s.session.starts_at = s.session.starts_at.replace(second=0, microsecond=0)
        s.session.ends_at = s.session.starts_at + timedelta(hours=1)
        s.session.save()
        other = series(s)
        first = booked(s)
        original = s.session
        s.session = other
        second = booked(s)
        s.session = original
        for item, email in [(first, 'first@example.invalid'), (second, 'second@example.invalid')]:
            source = item.workshop_request
            source.purchaser_email = email
            source.save()
        return other, first, second
    other, first, second = db_call(prepare)
    page.set_viewport_size({'width': 768, 'height': 1024})
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + endpoint(s))
    page.locator(f'[name=scope][value={scope}]').check()
    page.locator('[name=duration_minutes]').fill('75')
    page.locator('[name=capacity]').fill('4')
    page.locator('[data-notification-toggle]').check()
    page.locator('[name=notification_template]').select_option('custom')
    page.locator('[name=customer_message]').fill('Your session is now 75 minutes.')
    page.locator('[name=capacity]').blur()
    expect(page.locator('[data-session-live-review] .session-change-highlight').first).to_be_visible()
    page.get_by_role('button', name='Save', exact=True).click()
    expect(page.locator('[data-recurring-editor]')).to_have_count(0)
    for item in (s.session, other, first, second):
        db_call(item.refresh_from_db)
    assert s.session.ends_at - s.session.starts_at == timedelta(minutes=75)
    assert s.session.capacity == 4 and first.ends_at == s.session.ends_at
    assert other.capacity == (4 if scope == 'following' else 100)
    assert second.ends_at == other.ends_at
    expected = {'first@example.invalid', 'second@example.invalid'} if scope == 'following' else {'first@example.invalid'}
    db_call(lambda: messaging.process_batch(s.profile.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert {email.to[0] for email in mailoutbox} == expected
    assert len(mailoutbox) == len(expected)
    assert all('Your session is now 75 minutes.' in email.body for email in mailoutbox)
    page.goto(live_server.url + url(s, 'session_edit', pk=s.session.pk))
    expect(page.locator('[name=duration_minutes]')).to_have_value('75')
    assert_fits(page)
