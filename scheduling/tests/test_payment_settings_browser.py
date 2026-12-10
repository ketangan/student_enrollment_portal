import os
from datetime import timedelta
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from scheduling.models import SquareConnection
from scheduling.tests.test_inventory import stock, url
from testing.browser import sign_in, db_call, assert_fits, assert_accessible, assert_separate
from core.tests.factories import SchoolFactory, SchoolAdminMembershipFactory

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_payment_account_panels_and_rename(stock, live_server, browser_page, settings, width, height):
    settings.PAYMENTS_SQUARE_TEST_APPLICATION_ID = 'sandbox-sq0idb-example'
    settings.PAYMENTS_SQUARE_TEST_APPLICATION_SECRET = 'local-test-secret'
    settings.PAYMENTS_SQUARE_TEST_OAUTH_REDIRECT_URI = live_server.url + reverse('scheduling:square_oauth_callback')
    settings.BOOKINGS_INTEGRATION_KEYS = [Fernet.generate_key()]

    def seed():
        stock.school.is_demo = True
        stock.school.save()
        connected = SquareConnection.objects.create(profile=stock.profile, environment='test',
            label='Main studio account', merchant_id='TEST-MERCHANT', status='connected',
            expires_at=timezone.now() + timedelta(days=30), checked_at=timezone.now())
        SquareConnection.objects.create(profile=stock.profile, environment='test', label='Pending studio')
        return connected.pk

    account_id = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'integrations'))
    add = page.get_by_role('button', name='Add Square account', exact=True)
    expect(page.locator('#square-add')).not_to_be_visible()
    add.tap()
    expect(add).to_have_attribute('aria-expanded', 'true')
    expect(page.locator('#square-new-name')).to_be_focused()
    page.locator('#square-new-name').fill('Unsaved draft')
    page.get_by_role('button', name='Cancel', exact=True).tap()
    expect(add).to_be_focused()
    expect(page.locator('#square-add')).not_to_be_visible()
    assert db_call(lambda: SquareConnection.objects.filter(profile=stock.profile).count()) == 2
    add.tap()
    account = page.get_by_role('article', name='Main studio account', exact=True)
    account.get_by_role('button', name='Manage', exact=True).tap()
    panel = page.locator(f'[id="square-manage-{account_id}"]')
    expect(panel.get_by_label('Account name', exact=True)).to_be_focused()
    expect(account.get_by_role('button', name='Close', exact=True)).to_have_attribute('aria-expanded', 'true')
    assert_separate(panel, account.locator('.square-account-row'))
    assert_fits(page)


    assert_accessible(page)
    for button in panel.get_by_role('button').all():
        assert button.bounding_box()['height'] >= 44
    output = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    page.screenshot(path=str(output / f'payment-panels-{width}.png'), full_page=True)
    panel.get_by_label('Account name', exact=True).fill('Renamed studio')
    panel.get_by_role('button', name='Save name', exact=True).tap()
    expect(page.get_by_role('article', name='Renamed studio', exact=True)).to_be_visible()
    assert db_call(lambda: SquareConnection.objects.get(pk=account_id).label) == 'Renamed studio'
    assert db_call(lambda: SquareConnection.objects.get(pk=account_id).status) == 'connected'
    page.get_by_role('article', name='Pending studio', exact=True).get_by_role('button', name='Manage', exact=True).tap()
    expect(page.get_by_role('article', name='Pending studio', exact=True).get_by_role('button', name='Disconnect', exact=True)).to_have_count(0)
    assert_fits(page)


@pytest.mark.parametrize('slug', ['south-bay-music', 'learn-french-with-brigitte'])
@pytest.mark.parametrize('width', [1440, 390])
def test_shared_school_settings_navigation_contrast(live_server, browser_page, slug, width):
    def seed():
        school = SchoolFactory(slug=slug, plan='starter')
        return SchoolAdminMembershipFactory(school=school, role='owner').user
    user = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse('school_settings', args=[slug]))
    expect(page.get_by_role('navigation', name='Settings sections')).to_be_visible()
    assert_accessible(page, 'nav[aria-label="Settings sections"]')
    assert_fits(page)
