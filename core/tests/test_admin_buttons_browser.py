"""Geometry and interactions, not merely HTTP success, for shared admin actions."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.tests.factories import SchoolFactory, SchoolAdminMembershipFactory, SubmissionFactory, LeadFactory
from testing.browser import assert_fits, assert_separate, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


@pytest.mark.parametrize('width', [1440, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
@pytest.mark.parametrize('slug', ['south-bay-music-review', 'enrollment-request-demo'])
def test_admin_action_geometry_and_menus(live_server, browser_page, width, slug):
    def seed():
        # A long name is the header's worst case: it must truncate, not widen the page.
        school = SchoolFactory(slug=slug, is_demo=True, plan='pro',
            display_name='Rodriguez, Montgomery and Fitzgerald-Hernandez Academy of Music and Arts',
            feature_flags={'student_tags_enabled': True})
        user = SchoolAdminMembershipFactory(school=school).user
        SubmissionFactory(school=school)
        LeadFactory(school=school)
        return school, user
    school, user = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, user)
    for route in ('school_submissions', 'school_leads'):
        page.goto(live_server.url + reverse(route, args=[school.slug]))
        search = page.get_by_role('button', name='Search', exact=True)
        expect(search).to_be_visible()
        controls = page.locator('.dash-action-btn--compact:visible')
        metrics = controls.evaluate_all('''els => els.map(el => ({
            label: el.textContent.trim(), height: el.getBoundingClientRect().height,
            font: getComputedStyle(el).fontSize, family: getComputedStyle(el).fontFamily
        }))''')
        assert len(metrics) >= 4, metrics
        expected_height = 44 if width <= 1024 or page.evaluate("matchMedia('(pointer: coarse)').matches") else 30
        assert {m['height'] for m in metrics} == {expected_height}, metrics
        assert len({(m['font'], m['family']) for m in metrics}) == 1, metrics
        assert page.locator('.dash-search-input').bounding_box()['height'] == expected_height
        if route == 'school_submissions':
            tags = page.get_by_role('button', name='Tags', exact=True)
            assert_separate(search, tags)
            tags.click()
            expect(tags).to_have_attribute('aria-expanded', 'true')
            page.keyboard.press('Escape')
            expect(tags).to_have_attribute('aria-expanded', 'false')
        columns = page.get_by_role('button', name='Columns', exact=True)
        columns.click()
        panel = page.locator('.col-toggle-panel')
        expect(panel).to_be_visible()
        columns.click()
        expect(panel).to_be_hidden()
        assert_fits(page)
