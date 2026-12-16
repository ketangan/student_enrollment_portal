"""Real staff delivery entry and customer booking against dated incoming supply."""
from datetime import datetime, time, timedelta
from decimal import Decimal
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from core.payments.models import PaymentAttempt, PaymentOrder
from scheduling.experience_demo.config import configuration
from scheduling.models import ChoiceGroup, ChoiceOption, IncomingDelivery, Reservation, Session, StockAllocation, StockLevel
from scheduling.tests.test_experience_demo import SLUG, local
from scheduling.tests.test_inventory import stock, url
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.fixture
def incoming_workshop(stock, local):
    s = stock
    # Reuse the existing configured demo adapter and simulated checkout. Forecast,
    # forms, reservation allocation and browser JavaScript are not mocked.
    s.school.slug = SLUG
    s.school.is_demo = True
    s.school.feature_flags = {'booking_experience_demo': True, 'email_notifications_enabled': False}
    s.school.save()
    s.user.username = configuration(SLUG)['owner']
    s.user.save(update_fields=['username'])
    s.location.timezone_name = 'America/Los_Angeles'
    s.location.save()
    s.offering.price_per_participant = Decimal('65.00')
    s.offering.save()
    age = ChoiceGroup.objects.create(catalog=s.catalog, name='Age')
    s.age = ChoiceOption.objects.create(group=age, label='8')
    s.level.on_hand = 0
    s.level.save()
    from scheduling.inventory import StockForecast
    s.arrival = StockForecast.today(s.level) + timedelta(days=4)
    return s


def schedule(s, buffer_days):
    def save():
        s.location.inventory_buffer_days = buffer_days
        s.location.save()
        s.before = s.arrival + timedelta(days=buffer_days - 1)
        s.after = s.arrival + timedelta(days=buffer_days)
        zone = ZoneInfo(s.location.timezone_name)
        s.session.starts_at = datetime.combine(s.before, time(11), zone)
        s.session.ends_at = s.session.starts_at + timedelta(hours=1)
        s.session.save()
        start = datetime.combine(s.after, time(11), zone)
        s.later = Session.objects.create(offering=s.offering, room=s.room, starts_at=start,
            ends_at=start + timedelta(hours=1), capacity=10, is_published=True)
    db_call(save)


def capture(page, name):
    evidence = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    size = page.viewport_size
    page.screenshot(path=str(evidence / f'{name}-{size["width"]}x{size["height"]}.png'), full_page=True)


def add_delivery(page, server, s):
    sign_in(page, server, s.user)
    page.goto(server.url + url(s, 'inventory_stock', pk=s.level.pk))
    form = page.locator('.stock-entry-form')
    form.get_by_label('Quantity (pieces)*', exact=True).fill('1')
    form.get_by_label('Available date*', exact=True).click()
    calendar = page.get_by_role('dialog', name='Choose date', exact=True)
    day = calendar.locator(f'.flatpickr-day[aria-label="{s.arrival.strftime("%B")} {s.arrival.day}, {s.arrival.year}"]')
    if day.count() == 0:
        calendar.locator('.flatpickr-next-month').click()
    day.click()
    form.get_by_role('button', name='Save', exact=True).click()
    expect(page.locator('.stock-deliveries tbody')).to_contain_text('Expected')
    delivery = db_call(lambda: IncomingDelivery.objects.get(level=s.level))
    assert delivery.quantity == 1 and delivery.received == 0 and delivery.arrives_on == s.arrival
    assert db_call(lambda: StockLevel.objects.get(pk=s.level.pk).on_hand) == 0
    assert_fits(page)
    capture(page, 'incoming-staff-delivery')
    page.context.clear_cookies()
    return delivery


def choose_date(page, s, day):
    page.locator('#studio').select_option(str(s.location.pk))
    page.locator('#workshop').select_option(str(s.offering.pk))
    date = page.locator(f'#dates [data-date="{day.isoformat()}"]')
    if date.count() == 0:
        page.get_by_role('button', name='Next month', exact=True).click()
    date.click()
    page.get_by_role('group', name='Workshop times').get_by_role('button').click()
    page.get_by_role('link', name='Choose your plushies').click()
    expect(page.locator('#choices-form')).to_be_visible()
    page.get_by_role('group', name='Designs', exact=True).get_by_role('button', name='Cat', exact=True).click()
    return page.get_by_role('group', name='Colors', exact=True).get_by_role('button', name='Blue', exact=True)


def review(page, s):
    page.get_by_role('group', name='Colors', exact=True).get_by_role('button', name='Blue', exact=True).click()
    page.get_by_label('Participant name', exact=True).fill('Incoming Stock Customer')
    page.locator('label[data-field="Age"] select').select_option(str(s.age.pk))
    page.get_by_label('Your name', exact=True).fill('Inventory Browser')
    page.get_by_label('Email', exact=True).fill('inventory-browser@example.invalid')
    page.get_by_role('checkbox', name='I have reviewed the workshop and cancellation information.').check()
    page.get_by_role('button', name='Review booking').click()
    expect(page.get_by_role('heading', name='One last look before the fun.')).to_be_visible()
    expect(page.locator('.review-person')).to_contain_text('Cat')
    expect(page.locator('.review-person')).to_contain_text('Blue')


@pytest.mark.parametrize('width,height,buffer_days', [
    (1440, 900, 0), (390, 844, 0), (768, 1024, 3), (1024, 768, 3),
])
def test_incoming_delivery_controls_customer_dates_and_checkout(
        incoming_workshop, live_server, browser_page, mailoutbox, width, height, buffer_days):
    s, page = incoming_workshop, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    schedule(s, buffer_days)
    delivery = add_delivery(page, live_server, s)
    page.goto(live_server.url + url(s, 'experience_start'))
    expect(choose_date(page, s, s.before)).to_be_disabled()
    assert_fits(page)
    capture(page, 'incoming-before-available')
    assert db_call(lambda: Reservation.objects.count()) == 0
    page.get_by_role('link', name='Change workshop', exact=True).click()
    expect(choose_date(page, s, s.after)).to_be_enabled()
    review(page, s)
    assert_fits(page)
    page.get_by_role('button', name='Simulate booking').click()
    expect(page.get_by_text('Booking confirmed', exact=True)).to_be_visible()
    item = db_call(lambda: Reservation.objects.select_related('order', 'workshop_request').get())
    assert item.state == 'confirmed' and item.workshop_request.session_id == s.later.pk
    allocation = db_call(lambda: StockAllocation.objects.get(reservation=item, level=s.level))
    assert allocation.quantity == 1
    assert db_call(lambda: StockLevel.objects.get(pk=s.level.pk).on_hand) == 0
    assert db_call(lambda: IncomingDelivery.objects.get(pk=delivery.pk).received) == 0
    assert db_call(lambda: PaymentAttempt.objects.count()) == 0
    assert not mailoutbox
    capture(page, 'incoming-confirmed')
    page.context.clear_cookies()
    page.goto(live_server.url + url(s, 'experience_start'))
    expect(choose_date(page, s, s.after)).to_be_disabled()
    assert_fits(page)


@pytest.mark.parametrize('change', ['delay', 'cancel'])
def test_checkout_rechecks_delivery_changed_after_customer_review(
        incoming_workshop, live_server, browser_page, mailoutbox, change):
    s, page = incoming_workshop, browser_page
    schedule(s, 0)
    delivery = add_delivery(page, live_server, s)
    page.goto(live_server.url + url(s, 'experience_start'))
    expect(choose_date(page, s, s.after)).to_be_enabled()
    review(page, s)
    # Supplier changes after this browser has received a valid signed review.
    updates = {'arrives_on': s.after + timedelta(days=1)} if change == 'delay' else {'canceled': True}
    db_call(lambda: IncomingDelivery.objects.filter(pk=delivery.pk).update(**updates))
    page.get_by_role('button', name='Simulate booking').click()
    expect(page.locator('#choices-form')).to_be_visible()
    expect(page.get_by_text('Booking confirmed', exact=True)).to_have_count(0)
    expect(page.get_by_text('only 0', exact=False)).to_be_visible()
    assert db_call(lambda: Reservation.objects.count()) == 0
    assert db_call(lambda: StockAllocation.objects.count()) == 0
    assert db_call(lambda: PaymentOrder.objects.count()) == 0
    assert db_call(lambda: PaymentAttempt.objects.count()) == 0
    assert not mailoutbox
    assert_fits(page)
