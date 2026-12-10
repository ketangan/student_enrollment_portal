"""School admin billing and the feature-disabled page in a real browser, with a mouse and on touch."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]

SMALL_TARGETS = """min => [...document.querySelectorAll('main :is(a.pt-btn, .pt-back, button)')]
  .filter(el => el.checkVisibility() && el.getBoundingClientRect().height < min)
  .map(el => el.outerHTML.slice(0, 90))"""


@pytest.fixture
def stripe_prices(settings):
    settings.STRIPE_SECRET_KEY = 'sk_test_browser'
    settings.STRIPE_PUBLISHABLE_KEY = 'pk_test_browser'
    for name in ['STARTER', 'PRO', 'GROWTH']:
        setattr(settings, f'STRIPE_PRICE_{name}_MONTHLY', f'price_{name.lower()}_month')
        setattr(settings, f'STRIPE_PRICE_{name}_ANNUAL', f'price_{name.lower()}_year')


@pytest.mark.parametrize('width', [1280, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
def test_billing_plans_and_feature_gate(live_server, browser_page, width, stripe_prices):
    def seed():
        school = SchoolFactory(slug='billing-browser', plan='starter', feature_flags={'reports_enabled': False})
        return school, SchoolAdminMembershipFactory(school=school, role='owner').user
    school, owner = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, owner)
    minimum = 44 if page.evaluate("matchMedia('(pointer: coarse)').matches") else 36

    page.goto(live_server.url + reverse('school_billing', args=[school.slug]))
    expect(page.get_by_role('heading', level=1)).to_have_text('Billing & Plan')
    starter = page.locator('.billing-plan-card--current')
    expect(starter).to_have_count(1)
    expect(starter.get_by_role('heading', level=2)).to_have_text('Starter')
    expect(starter.get_by_text('Your Plan', exact=True)).to_be_visible()
    expect(starter.get_by_text("You're on this plan")).to_be_visible()
    # Pro and Growth each offer monthly and annual checkout; the current plan offers none.
    expect(page.locator('.billing-price-btn')).to_have_count(4)
    pro = page.get_by_role('region', name='Pro')
    expect(pro.get_by_role('button', name='Annual Save 17% $990 / year')).to_be_visible()
    assert page.locator('form:has(.billing-price-btn) input[name=price_id]').evaluate_all(
        'inputs => inputs.map(i => i.value)') == ['price_pro_month', 'price_pro_year',
                                                  'price_growth_month', 'price_growth_year']
    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []
    page.get_by_role('link', name='Back to settings').click()
    expect(page).to_have_url(live_server.url + reverse('school_settings', args=[school.slug]) + '?tab=billing')

    # A disabled feature keeps the staff navigation and offers the upgrade.
    response = page.goto(live_server.url + reverse('school_reports', args=[school.slug]))
    assert response.status == 403
    expect(page.get_by_role('heading', level=1)).to_have_text('Reports is disabled')
    expect(page.get_by_role('link', name='Upgrade plan')).to_have_attribute(
        'href', reverse('school_billing', args=[school.slug]))
    expect(page.get_by_role('link', name='Back to Dashboard')).to_be_visible()
    expect(page.locator('.pt-appbar')).to_be_visible()
    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []
