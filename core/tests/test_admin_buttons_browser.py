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
        coarse = page.evaluate("matchMedia('(pointer: coarse)').matches")
        # The search field and its button share one full-size row; dense list actions (create, export,
        # Columns, row Open/Review) are 36px for a mouse and 44px on touch.
        assert page.locator('.records-search .pt-input').bounding_box()['height'] == 44
        assert search.bounding_box()['height'] == 44
        controls = page.locator('.records-list .pt-btn--sm:visible')
        metrics = controls.evaluate_all('''els => els.map(el => ({
            label: el.textContent.trim(), height: el.getBoundingClientRect().height,
            font: getComputedStyle(el).fontSize, family: getComputedStyle(el).fontFamily
        }))''')
        assert len(metrics) >= 3, metrics
        assert {m['height'] for m in metrics} == {44 if coarse else 36}, metrics
        assert len({(m['font'], m['family']) for m in metrics}) == 1, metrics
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
        expect(columns).to_have_attribute('aria-expanded', 'true')
        heights = panel.locator('label').evaluate_all('els => els.map(el => el.getBoundingClientRect().height)')
        assert heights and min(heights) >= 44, heights
        assert_fits(page)
        columns.click()
        expect(panel).to_be_hidden()
        # Column menus are buttons: the keyboard opens them and Escape returns focus.
        status = page.locator('[data-column-menu$="-status"]')
        status.focus()
        # Focusing may scroll the table region; its scroll event (which closes open menus) is
        # dispatched on the next frame, so let it land before opening, as a real keypress would.
        page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
        page.keyboard.press('Enter')
        menu = page.locator('#' + status.get_attribute('aria-controls'))
        expect(menu).to_be_visible()
        expect(menu).to_have_css('text-transform', 'none')
        page.keyboard.press('Escape')
        expect(menu).to_be_hidden()
        expect(status).to_be_focused()
        # Selecting a row shows the bulk bar; Cancel clears the selection and hides it.
        row_box = page.locator('.submission-checkbox, .lead-checkbox').first
        bar = page.locator('#bulk-action-bar')
        expect(bar).to_be_hidden()
        row_box.check()
        expect(bar).to_be_visible()
        expect(page.locator('#bulk-count')).to_have_text('1 selected')
        bar_heights = bar.locator('button, select, input').evaluate_all(
            'els => els.map(el => el.getBoundingClientRect().height)')
        assert set(bar_heights) == {44 if coarse else 36}, bar_heights
        assert_fits(page)
        bar.get_by_role('button', name='Cancel', exact=True).click()
        expect(bar).to_be_hidden()
        expect(row_box).not_to_be_checked()
        assert_fits(page)
