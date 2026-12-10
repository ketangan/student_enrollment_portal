"""School admin settings in a real browser: sections, copy links, recipients validation, team dialogs,
inactive programs and form content overrides, with a mouse and on touch."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import School, SchoolProgram
from core.tests.factories import SchoolAdminMembershipFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]

# Visible controls in the open section that are shorter than a touch target.
SMALL_TARGETS = """min => [...document.querySelectorAll(
    'main :is(a.pt-btn, button, .pt-tab, input:not([type=hidden], [type=checkbox], [type=radio]), select, textarea, summary, .pt-check)')]
  .filter(el => el.checkVisibility() && el.getBoundingClientRect().height < min)
  .map(el => el.outerHTML.slice(0, 90))"""


def _seed():
    # SBMC's config has form content overrides; a program field adds the Programs card.
    school, _ = School.objects.get_or_create(slug='south-bay-music')
    school.program_field_key = 'program'
    school.config_overrides = {}
    school.save(update_fields=['program_field_key', 'config_overrides'])
    SchoolProgram.objects.create(school=school, name='Piano', code='piano', is_active=True, display_order=0)
    SchoolProgram.objects.create(school=school, name="Kids' choir", code='choir', is_active=False, display_order=1)
    owner = SchoolAdminMembershipFactory(school=school, role='owner').user
    SchoolAdminMembershipFactory(school=school, role='editor')
    return school, owner


@pytest.mark.parametrize('width', [1280, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
def test_settings_sections_and_controls(live_server, browser_page, width):
    school, owner = db_call(_seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, owner)
    coarse = page.evaluate("matchMedia('(pointer: coarse)').matches")
    minimum = 44 if coarse else 36
    url = live_server.url + reverse('school_settings', args=[school.slug])
    page.goto(url)
    expect(page.get_by_role('heading', level=1)).to_have_text('Settings')
    nav = page.get_by_role('navigation', name='Settings sections')
    general = nav.get_by_role('button', name='General', exact=True)
    expect(general).to_have_attribute('aria-current', 'page')
    expect(page.locator('.settings-panel[data-tab="email"]')).to_be_hidden()
    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []

    # Copy confirms on the button, then restores its label (pontora/copy.js reports a refused clipboard).
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=live_server.url)
    copy = page.locator('#copy-link-btn')
    copy.click()
    expect(copy).to_contain_text('Copied')
    expect(copy).to_contain_text('Copy Link', timeout=4000)

    # Sections switch in place and keep ?tab= in the URL.
    nav.get_by_role('button', name='Email settings', exact=True).click()
    expect(page.locator('.settings-panel[data-tab="email"]')).to_be_visible()
    expect(page.locator('.settings-panel[data-tab="general"]')).to_be_hidden()
    expect(general).not_to_have_attribute('aria-current', 'page')
    assert 'tab=email' in page.url
    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []

    # Recipient addresses are checked before the form posts.
    page.locator('#notif-cc').fill('not-an-address')
    page.get_by_role('button', name='Save Recipients').click()
    error = page.locator('#notif-cc-error')
    expect(error).to_have_text('Invalid: not-an-address')
    expect(page.locator('#notif-cc')).to_have_attribute('aria-invalid', 'true')
    # CC without To also fails, and focus goes to the first invalid field.
    expect(page.locator('#notif-to-error')).to_have_text("'To' is required when CC or BCC is set.")
    expect(page.locator('#notif-to')).to_be_focused()
    page.locator('#notif-cc').fill('')  # a flagged field re-checks as it is edited
    expect(error).to_be_hidden()

    # Team: the add dialog opens and closes back onto its trigger.
    nav.get_by_role('button', name='Team Access', exact=True).click()
    add = page.get_by_role('button', name='Add team member')
    add.click()
    dialog = page.locator('#team-add')
    expect(dialog).to_be_visible()
    expect(dialog.get_by_label('Email')).to_be_visible()
    assert_accessible(page, '#team-add')
    dialog.get_by_role('button', name='Close').click()
    expect(dialog).to_be_hidden()
    expect(add).to_be_focused()
    manage = page.locator('[data-settings-dialog^="team-member-"]').first
    manage.click()
    member = page.locator('dialog.team-dialog[open]')
    expect(member.get_by_role('button', name='Save role')).to_be_visible()
    assert page.evaluate("(() => { const d = document.querySelector('dialog[open]'); return d.scrollWidth <= d.clientWidth; })()")
    page.keyboard.press('Escape')
    expect(member).to_have_count(0)
    assert_fits(page)
    assert page.evaluate(SMALL_TARGETS, minimum) == []

    # Forms: inactive programs show on request; overrides track unsaved and default values.
    nav.get_by_role('button', name='Forms', exact=True).click()
    choir = page.get_by_role('row', name="Kids' choir")
    expect(choir).to_be_hidden()
    page.get_by_label('Show inactive').check()
    expect(choir).to_be_visible()
    field = page.locator('input[data-slot-key]').first
    key = field.get_attribute('data-slot-key')
    badge, reset = page.locator(f'#badge_{key}'), page.locator(f'#reset_{key}')
    field.fill('A custom value')
    expect(badge).to_have_text('Unsaved')
    expect(reset).to_be_visible()
    reset.click()
    expect(field).to_have_value(field.get_attribute('data-default'))
    expect(badge).to_have_text('Using default')
    expect(reset).to_be_hidden()
    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []

    # Billing renders from a direct link.
    page.goto(url + '?tab=billing')
    expect(page.get_by_role('heading', name='Plan & Billing')).to_be_visible()
    expect(page.locator('.settings-panel[data-tab="general"]')).to_be_hidden()
    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []
