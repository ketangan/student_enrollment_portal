"""Customer journeys use real forms and signed payment events, never provider IO."""
import os
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone
from playwright.sync_api import expect

from core.payments.models import PaymentAccount, PaymentAttempt, LedgerEntry
from core.payments.service import totals
from core.services import billing_stripe as gateway
from core.services.feature_flags import SCHOOL_EMAIL_FLAG
from scheduling import messaging, party_notifications
from scheduling.checkout import payment_token
from scheduling.models import Reservation
from testing.browser import sign_in
from scheduling.tests.test_checkout import session_for, event_for, post_event
from scheduling.tests.test_incoming_stock_browser import incoming_workshop, stock, local
from scheduling.tests.test_inventory import url
from testing.browser import db_call, assert_fits

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.fixture
def checkout_studio(incoming_workshop, settings, monkeypatch, request):
    s = incoming_workshop
    # The stock fixture pauses school email. Exercise delivery in memory unless explicitly paused.
    s.school.feature_flags[SCHOOL_EMAIL_FLAG] = getattr(request, 'param', True)
    s.school.save(update_fields=['feature_flags'])
    s.level.on_hand = 20
    s.level.save()
    s.offering.allow_deferred_selections = True
    s.offering.save()
    s.profile.notification_preferences.update(workshop_confirmation=True)
    s.profile.message_preview_enabled = True
    s.profile.save()
    settings.BOOKINGS_MESSAGE_PREVIEW = True
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = 'sk_test_local_unit_tests_only'
    settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = 'whsec_local_tests'
    PaymentAccount.objects.create(school=s.school, reference='acct_local_test', enabled=True)
    s.provider_calls = []
    def create(attempt):
        s.provider_calls.append(attempt.pk)
        return session_for(attempt)
    monkeypatch.setattr(gateway, 'create_order_checkout', create)
    return s


def fake_provider(page, server):
    # Stop the local application's provider redirect before the browser follows
    # it. Routing only the destination misses redirects in Chromium.
    def boundary(route):
        if route.request.method != 'POST':
            return route.fallback()
        response = route.fetch(max_redirects=0)
        if response.headers.get('location', '').startswith('https://checkout.stripe.com/'):
            return route.fulfill(status=200, content_type='text/html', body='<h1>Test payment provider</h1>')
        return route.fulfill(response=response)
    page.route(server.url + '/**', boundary)


def paid_event(attempt, settings):
    event = event_for(attempt)
    assert post_event(Client(), settings, event).status_code == 200
    assert post_event(Client(), settings, event).status_code == 200


@pytest.mark.parametrize('deferred,width,checkout_studio', [
    (False, 1440, True), (True, 390, True), pytest.param(False, 1440, False, id='email-paused'),
], indirect=['checkout_studio'])
def test_multi_participant_booking_review_payment_and_confirmation(
        checkout_studio, live_server, browser_page, settings, mailoutbox, deferred, width):
    s, page = checkout_studio, browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    fake_provider(page, live_server)
    page.goto(live_server.url + url(s, 'experience_start'))
    page.locator('#count').select_option('2')
    page.get_by_role('group', name='Workshop times').get_by_role('button').click()
    page.get_by_role('link', name='Choose your plushies').click()
    if deferred:
        page.get_by_label('Choose later', exact=True).check()
    for index, name in enumerate(['Alex Browser', 'Morgan Browser']):
        page.locator('#person-tabs > *').nth(index).locator('button').first.click()
        person = page.locator('.participant').nth(index)
        person.locator('[name$="-name"]').fill(name)
        person.locator('[name$="-name"]').press('Tab')
        person.locator('label[data-field="Age"] select').select_option(str(s.age.pk))
        if not deferred:
            person.get_by_role('button', name='Cat', exact=True).click()
            person.get_by_role('button', name='Blue', exact=True).click()
    page.get_by_label('Your name', exact=True).fill('Family Browser')
    page.get_by_label('Email', exact=True).fill('family@example.invalid')
    page.locator('[name=policy_ack]').check()
    page.get_by_role('button', name='Review booking').click()
    expect(page.get_by_role('heading', name='One last look before the fun.')).to_be_visible()
    assert db_call(lambda: Reservation.objects.count()) == 0
    page.get_by_role('button', name='Edit selections', exact=True).click()
    expect(page.get_by_label('Your name', exact=True)).to_have_value('Family Browser')
    page.get_by_label('Your name', exact=True).fill('Family Updated')
    page.get_by_role('button', name='Review booking').click()
    expect(page.locator('.contact')).to_contain_text('Family Updated')
    assert_fits(page)
    page.get_by_role('button', name='Continue to payment').click()
    expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
    item = db_call(lambda: Reservation.objects.select_related('order', 'workshop_request').get())
    assert item.quantity == 2 and item.state == 'held'
    assert item.workshop_request.purchaser_name == 'Family Updated'
    assert item.order.total_cents == 13000
    assert db_call(lambda: item.workshop_request.participants.filter(selections_deferred=True).count()) == (2 if deferred else 0)
    attempt = db_call(lambda: PaymentAttempt.objects.select_related('order').get())
    db_call(lambda: paid_event(attempt, settings))
    page.goto(live_server.url + url(s, 'experience_booking', public_id=item.workshop_request.public_id))
    expect(page.get_by_text('Booking confirmed', exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_text('Booking confirmed', exact=True)).to_be_visible()
    db_call(item.refresh_from_db)
    assert item.state == 'confirmed'
    assert db_call(lambda: totals(item.order)['net_cents']) == 13000
    assert db_call(lambda: LedgerEntry.objects.filter(order=item.order, kind='payment').count()) == 1
    assert db_call(lambda: Reservation.objects.count()) == 1
    assert len(s.provider_calls) == 1
    db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    if s.school.feature_flags[SCHOOL_EMAIL_FLAG]:
        assert len(mailoutbox) == 1 and mailoutbox[0].to == ['family@example.invalid']
    else:
        assert not mailoutbox
    assert_fits(page)


def test_interrupted_checkout_reuses_attempt_and_return_cannot_fake_payment(
        checkout_studio, live_server, browser_page, settings):
    from scheduling.tests.test_inventory import request as workshop_request
    from scheduling.reservations import create_reservation
    s, page = checkout_studio, browser_page
    def prepare():
        source = workshop_request(s, 2)
        return create_reservation(s.user, s.school.slug, 'workshop', source.public_id,
                                  total_cents=13000, deposit_cents=5000, online=True)
    item = db_call(prepare)
    path = live_server.url + url(s, 'customer_payment', token=db_call(lambda: payment_token(item)))
    fake_provider(page, live_server)
    page.goto(path)
    page.locator('[name=payment_option][value=due]').check()
    page.get_by_role('button', name='Continue to payment', exact=True).click()
    expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
    page.goto(path + '?success=true&payment_status=paid')
    db_call(item.refresh_from_db)
    assert item.state == 'held'
    assert db_call(lambda: LedgerEntry.objects.filter(order=item.order).count()) == 0
    page.get_by_role('button', name='Continue to payment', exact=True).click()
    expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
    assert len(s.provider_calls) == 1
    attempt = db_call(lambda: PaymentAttempt.objects.select_related('order').get())
    db_call(lambda: paid_event(attempt, settings))
    page.goto(path)
    expect(page.get_by_text('Your reservation is confirmed.', exact=False).first).to_be_visible()
    page.get_by_role('button', name='Pay remaining balance: $80.00', exact=True).click()
    expect(page.get_by_role('heading', name='Test payment provider')).to_be_visible()
    balance = db_call(lambda: PaymentAttempt.objects.select_related('order').latest('pk'))
    assert balance.pk != attempt.pk and balance.amount_cents == 8000
    db_call(lambda: paid_event(balance, settings))
    page.goto(path)
    expect(page.get_by_text('Paid in full', exact=False).first).to_be_visible()
    assert db_call(lambda: totals(item.order)['net_cents']) == 13000
    assert db_call(lambda: LedgerEntry.objects.filter(order=item.order, kind='payment').count()) == 2
    assert db_call(lambda: Reservation.objects.count()) == 1
    assert len(s.provider_calls) == 2


@pytest.mark.parametrize('whole_session', [False, True])
def test_paid_cancellation_refunds_only_affected_families(
        checkout_studio, live_server, browser_page, settings, monkeypatch, mailoutbox, whole_session):
    from core.payments import refunds
    from core.payments.models import Refund
    from scheduling.checkout import prepare_booking_checkout
    from scheduling.tests.test_inventory import request as workshop_request
    from scheduling.tests.test_payment_recovery import refund_for
    from scheduling.reservations import create_reservation
    from scheduling.message_models import BookingMessage
    from scheduling.tests.test_calendar import enable
    s, page = checkout_studio, browser_page
    def prepare():
        enable(s)
        items = []
        for name in ['Alex', 'Morgan']:
            source = workshop_request(s, 1)
            source.purchaser_name = name
            source.purchaser_email = name.lower() + '@example.invalid'
            source.save()
            item = create_reservation(s.user, s.school.slug, 'workshop', source.public_id,
                                      total_cents=6500, deposit_cents=0, online=True)
            attempt = prepare_booking_checkout(item, live_server.url + '/')
            paid_event(attempt, settings)
            item.refresh_from_db()
            items.append(item)
        BookingMessage.objects.all().delete()
        return items
    first, second = db_call(prepare)
    calls = []
    def pending(refund):
        calls.append(refund.pk)
        return refund_for(refund, 'pending')
    monkeypatch.setattr(gateway, 'create_order_refund', pending)
    monkeypatch.setattr(gateway, 'retrieve_order_refund', lambda refund: refund_for(refund))
    page.set_viewport_size({'width': 1024, 'height': 768})
    sign_in(page, live_server, s.user)
    route = url(s, 'session_cancel', pk=s.session.pk) if whole_session else url(s, 'reservation_cancel', public_id=first.public_id)
    page.goto(live_server.url + route)
    page.locator('[name=resolution][value=with_refund]').check()
    page.locator('[name=email_customers]').check()
    page.locator('[name=reason]').fill('PRIVATE refund investigation')
    page.get_by_role('button', name='Cancel session' if whole_session else 'Cancel reservation', exact=True).click()
    expect(page.locator('[name=resolution]')).to_have_count(0)
    for item in (first, second):
        db_call(item.refresh_from_db)
    assert first.state == 'canceled'
    assert second.state == ('canceled' if whole_session else 'confirmed')
    expected = {'alex@example.invalid', 'morgan@example.invalid'} if whole_session else {'alex@example.invalid'}
    pending_refunds = db_call(lambda: list(Refund.objects.select_related('attempt__order__account', 'attempt__account')))
    assert len(pending_refunds) == len(expected)
    assert all(refund.state in {'queued', 'pending'} for refund in pending_refunds)
    assert db_call(lambda: LedgerEntry.objects.filter(kind='refund').count()) == 0
    now = timezone.now()
    for minutes in (6, 12):
        with monkeypatch.context() as clock:
            clock.setattr(timezone, 'now', lambda: now + timedelta(minutes=minutes))
            for refund in pending_refunds:
                db_call(lambda refund=refund: refunds.process(refund, force=True))
    assert len(calls) == len(expected)
    assert db_call(lambda: LedgerEntry.objects.filter(kind='refund').count()) == len(expected)
    assert db_call(lambda: totals(first.order)['net_cents']) == 0
    assert db_call(lambda: totals(second.order)['net_cents']) == (0 if whole_session else 6500)
    db_call(lambda: messaging.process_batch(s.profile.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    from scheduling.reservation_cancellation import KIND
    canceled = db_call(lambda: list(BookingMessage.objects.filter(notice_kind='canceled' if whole_session else KIND)))
    assert {message.recipient for message in canceled} == expected
    assert all('PRIVATE refund investigation' not in message.body for message in canceled)
    assert len(mailoutbox) == len(expected)
    page.reload()
    assert db_call(lambda: Refund.objects.count()) == len(expected)
    assert_fits(page)
