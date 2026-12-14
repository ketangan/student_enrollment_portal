"""Public entry through confirmation, not just the staff inventory switch."""
import os

import pytest
from playwright.sync_api import expect

from core.payments.models import PaymentAttempt, PaymentOrder
from scheduling.models import MaterialRequirement, Reservation, Session, StockAllocation, StockLevel
from scheduling.tests.test_experience_demo import local
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_inventory_control import switch
from scheduling.tests.test_incoming_stock_browser import incoming_workshop, schedule, choose_date, review, capture
from testing.browser import assert_fits, db_call

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_manual_customer_booking_without_materials(incoming_workshop, live_server, browser_page,
                                                  mailoutbox, width, height):
    s, page = incoming_workshop, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    schedule(s, 0)
    db_call(lambda: switch(s, False))
    db_call(lambda: MaterialRequirement.objects.filter(variant=s.item).delete())
    page.goto(live_server.url + url(s, 'experience_start'))
    expect(choose_date(page, s, s.before)).to_be_enabled()
    review(page, s)
    assert_fits(page)
    page.get_by_role('button', name='Simulate booking').click()
    expect(page.get_by_text('Booking confirmed', exact=True)).to_be_visible()
    assert_fits(page)
    capture(page, 'manual-customer-confirmed')
    item = db_call(lambda: Reservation.objects.select_related('workshop_request').get())
    assert item.state == 'confirmed' and item.snapshot['manual_inventory']
    assert item.workshop_request.session_id == s.session.pk
    assert db_call(lambda: item.workshop_request.participants.count()) == 1
    assert db_call(lambda: StockLevel.objects.get(pk=s.level.pk).on_hand) == 0
    assert db_call(lambda: StockAllocation.objects.count()) == 0
    assert db_call(lambda: PaymentAttempt.objects.count()) == 0
    assert not mailoutbox


def test_enforcement_changed_after_review_rechecks_stock(incoming_workshop, live_server, browser_page, mailoutbox):
    s, page = incoming_workshop, browser_page
    schedule(s, 0)
    db_call(lambda: switch(s, False))
    page.goto(live_server.url + url(s, 'experience_start'))
    expect(choose_date(page, s, s.before)).to_be_enabled()
    review(page, s)
    db_call(lambda: switch(s, True))
    page.get_by_role('button', name='Simulate booking').click()
    expect(page.locator('#choices-form')).to_be_visible()
    expect(page.get_by_text('only 0', exact=False)).to_be_visible()
    assert db_call(lambda: Reservation.objects.count()) == 0
    assert db_call(lambda: PaymentOrder.objects.count()) == 0
    assert db_call(lambda: PaymentAttempt.objects.count()) == 0
    assert not mailoutbox


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_empty_schedule_has_message_then_new_session_becomes_bookable(incoming_workshop, live_server, browser_page, width, height):
    s, page = incoming_workshop, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    schedule(s, 0)
    db_call(lambda: Session.objects.filter(offering=s.offering).update(is_published=False))
    page.goto(live_server.url + url(s, 'experience_start'))
    expect(page.get_by_text('No workshops are currently available to book.', exact=False)).to_be_visible()
    expect(page.locator('#studio')).to_have_count(0)
    assert_fits(page)
    capture(page, 'empty-customer-schedule')
    db_call(lambda: Session.objects.filter(pk=s.session.pk).update(is_published=True))
    page.reload()
    expect(page.locator('#studio')).to_be_enabled()
    expect(choose_date(page, s, s.before)).to_be_disabled()
