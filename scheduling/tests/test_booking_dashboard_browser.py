"""Bookings dashboard in a real browser, with a mouse and on touch: stats, agenda, view toggle, setup checklist."""
import os
import re
from datetime import timedelta

import pytest
from django.utils import timezone
from playwright.sync_api import expect

from scheduling.models import Session
from scheduling.tests.test_inventory import stock, url  # noqa: F401  (fixture)
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]

# Controls reach 36px with a mouse and 44px on touch; agenda and checklist links are text links
# with a mouse and grow to 44px on touch.
SMALL_TARGETS = """min => [...document.querySelectorAll(
    min < 44 ? 'main :is(a.pt-btn, button, .pt-segment, summary)'
             : 'main :is(a.pt-btn, button, .pt-segment, summary, a.pt-link, a.pt-list__link)')]
  .filter(el => el.checkVisibility() && (el.getBoundingClientRect().height < min || el.getBoundingClientRect().width < min))
  .map(el => el.outerHTML.slice(0, 90))"""

# A stat label wraps to at most two lines (it used to need a 10px font to fit at 390px).
LABEL_LINES = """() => [...document.querySelectorAll('.pt-stat > .pt-overline')].map(el =>
    Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)))"""


def upcoming_session(stock):
    stock.profile.calendar_enabled = True  # Plushie's configuration: the Dashboard/Calendar toggle shows
    stock.profile.save(update_fields=['calendar_enabled'])
    start = timezone.now() + timedelta(days=2)
    Session.objects.create(offering=stock.offering, room=stock.room, starts_at=start,
                           ends_at=start + timedelta(hours=2), capacity=10, is_published=True)


@pytest.mark.parametrize('width,height,browser_page', [
    (1280, 900, False), (1024, 768, True), (768, 1024, True), (390, 844, True)],
    indirect=['browser_page'], ids=['desktop-mouse', 'tablet-landscape', 'tablet-portrait', 'phone'])
def test_booking_dashboard_stats_agenda_toggle_and_checklist(stock, live_server, browser_page, width, height):
    db_call(lambda: upcoming_session(stock))
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, stock.user)
    minimum = 44 if page.evaluate("matchMedia('(pointer: coarse)').matches") else 36

    page.goto(live_server.url + url(stock, 'workspace') + '?view=overview')
    expect(page.get_by_role('heading', level=1)).to_have_text(re.compile(r'^Good (morning|afternoon|evening)$'))
    stats = page.get_by_role('region', name='Needs attention').locator('.pt-stat')
    expect(stats.filter(has_text='Reservations')).to_have_count(1)
    expect(stats.filter(has_text='Payment follow-up')).to_have_count(1)
    assert max(page.evaluate(LABEL_LINES)) <= 2

    agenda = page.get_by_role('region', name='Upcoming sessions')
    expect(agenda.get_by_role('link', name='Workshop', exact=True)).to_be_visible()
    expect(page.get_by_role('region', name='Recent activity')).to_be_visible()

    # Setup checklist: a real disclosure, opened by click or tap and closed again.
    checklist = page.locator('details.booking-setup')
    summary = checklist.locator('summary')
    was_open = checklist.evaluate('el => el.open')
    summary.click()
    assert checklist.evaluate('el => el.open') is not was_open
    assert_fits(page)
    assert page.evaluate(SMALL_TARGETS, minimum) == []
    summary.click()
    assert checklist.evaluate('el => el.open') is was_open

    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []

    # The view toggle marks the current view and switches to the calendar.
    toggle = page.get_by_role('navigation', name='Dashboard view')
    expect(toggle.get_by_role('link', name='Dashboard')).to_have_attribute('aria-current', 'page')
    toggle.get_by_role('link', name='Calendar').click()
    page.wait_for_url('**view=calendar**')
    expect(page.get_by_role('navigation', name='Dashboard view').get_by_role('link', name='Calendar')).to_have_attribute('aria-current', 'page')
    page.wait_for_load_state('load')
    toolbar = page.locator('section.booking-calendar .calendar-toolbar')
    outlined = toolbar.locator('[data-calendar-action], #calendar-filter-button')
    expect(outlined).to_have_count(4)
    for button in outlined.all():
        expect(button).to_be_visible()
        assert button.evaluate("""(el, min) => {
            const css = getComputedStyle(el);
            return parseFloat(css.borderTopWidth) > 0 && css.borderTopColor !== 'rgba(0, 0, 0, 0)'
                && css.borderTopColor !== css.backgroundColor && el.offsetHeight >= min && el.offsetWidth >= min;
        }""", minimum)
    if page.viewport_size['width'] >= 1024:
        aligned = """bar => {
            const buttons = bar.querySelectorAll('[data-calendar-action], [data-calendar-range], #calendar-add-session');
            const centers = [...buttons].map(el => el.getBoundingClientRect().top + el.offsetHeight / 2);
            return Math.max(...centers) - Math.min(...centers) <= 1;
        }"""
        assert toolbar.evaluate(aligned)
        # A week spanning two years has a longer title than a normal week.
        page.goto(live_server.url + url(stock, 'workspace') + '?view=calendar&range=week&date=2026-12-29')
        expect(toolbar.locator('#calendar-range')).to_have_text(re.compile(r'2026.*2027'))
        assert toolbar.evaluate(aligned)
        assert_fits(page)
    for name in ('Day', 'Month', 'Week'):
        choice = toolbar.get_by_role('button', name=name, exact=True)
        choice.click()
        expect(choice).to_have_attribute('aria-pressed', 'true')
        expect(toolbar.locator('[data-calendar-range][aria-pressed=true]')).to_have_count(1)
        assert choice.evaluate("""(el, min) => {
            const other = el.parentElement.querySelector('[aria-pressed=false]');
            return getComputedStyle(el).backgroundColor !== getComputedStyle(other).backgroundColor
                && el.offsetWidth >= min && el.offsetHeight >= min;
        }""", minimum)
        assert_fits(page)
