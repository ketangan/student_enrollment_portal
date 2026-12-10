"""School admin dashboard in a real browser, with a mouse and on touch: KPIs, work queue tabs, empty state."""
import os
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.models import Submission
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]

# Row names are text links with a mouse (as on the submissions list) and grow to 44px on touch.
SMALL_TARGETS = """min => [...document.querySelectorAll(
    min < 44 ? 'main :is(a.pt-btn, button, .pt-tab, summary)'
             : 'main :is(a.pt-btn, button, .pt-tab, summary, .home-queue-table .pt-person > .pt-link)')]
  .filter(el => el.checkVisibility() && el.getBoundingClientRect().height < min)
  .map(el => el.outerHTML.slice(0, 90))"""


def seed(with_submissions=True):
    school = SchoolFactory(slug='home-browser', plan='pro')
    owner = SchoolAdminMembershipFactory(school=school, role='owner').user
    if with_submissions:
        for name, status, days in [('Ava Lindqvist', 'New', 0), ('Mateo Ruiz', 'New', 3),
                                   ('Hazel Okafor', 'Under Review', 9), ('Isla Brennan', 'Enrolled', 12)]:
            sub = Submission.objects.create(school=school, status=status, data={'student_name': name})
            Submission.objects.filter(pk=sub.pk).update(created_at=timezone.now() - timedelta(days=days),
                                                        updated_at=timezone.now() - timedelta(days=days))
    return school, owner


@pytest.mark.parametrize('width', [1280, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
def test_dashboard_queue_tabs_and_kpis(live_server, browser_page, width):
    school, owner = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, owner)
    minimum = 44 if page.evaluate("matchMedia('(pointer: coarse)').matches") else 36

    page.goto(live_server.url + reverse('school_dashboard', args=[school.slug]))
    expect(page.locator('.pt-stat')).to_have_count(4)  # leads on (Pro): four cards
    expect(page.get_by_role('region', name='At a glance')).to_be_visible()

    # The follow-up definition opens by click or tap (it used to be a hover-only tooltip).
    define = page.locator('.home-define')
    expect(define.get_by_text('Overdue:')).to_be_hidden()
    define.get_by_text('What counts?').click()
    expect(define.get_by_text('Overdue:')).to_be_visible()

    # Work queue: New is selected; click and arrow keys move the selection and the visible panel.
    tabs = page.get_by_role('tablist', name='Work queue')
    new, overdue, stale = (tabs.get_by_role('tab', name=n) for n in ('New', 'Overdue', 'Stale'))
    expect(new).to_have_attribute('aria-selected', 'true')
    panel = page.get_by_role('tabpanel')
    expect(panel).to_have_count(1)
    expect(panel.get_by_role('link', name='Ava Lindqvist', exact=True)).to_be_visible()
    expect(panel.get_by_role('link', name='Review Ava Lindqvist')).to_be_visible()
    overdue.click()
    expect(overdue).to_have_attribute('aria-selected', 'true')
    expect(page.locator('#queue-new')).to_be_hidden()
    expect(page.locator('#queue-overdue')).to_be_visible()
    overdue.press('ArrowRight')
    expect(stale).to_be_focused()
    expect(stale).to_have_attribute('aria-selected', 'true')
    expect(page.locator('#queue-stale')).to_be_visible()
    stale.press('Home')
    expect(new).to_be_focused()
    expect(page.locator('#queue-new')).to_be_visible()
    expect(page.get_by_role('region', name='Recent Activity')).to_be_visible()

    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []


@pytest.mark.parametrize('browser_page', [True], indirect=True, ids=['touch'])
def test_dashboard_empty_state_copies_apply_link(live_server, browser_page):
    school, owner = db_call(lambda: seed(with_submissions=False))
    page = browser_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=live_server.url)
    sign_in(page, live_server, owner)
    page.goto(live_server.url + reverse('school_dashboard', args=[school.slug]))
    expect(page.get_by_role('heading', name='No submissions yet')).to_be_visible()
    expect(page.get_by_role('button', name='Copy application link')).to_be_visible()
    copy = page.locator('[data-pt-copy="home-apply-url"]')  # by attribute: the name changes to "Copied"
    copy.click()
    expect(copy).to_have_text('Copied')
    assert page.evaluate('navigator.clipboard.readText()') == page.locator('#home-apply-url').input_value()
    expect(copy).to_have_text('Copy application link', timeout=4000)
    assert_fits(page)
    assert_accessible(page, 'main')
