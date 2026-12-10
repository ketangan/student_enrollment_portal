"""School admin forms on Pontora components: their inline scripts, touch sizes and accessibility."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


def _touch_height(page, locator):
    return locator.evaluate('el => el.getBoundingClientRect().height')


@pytest.mark.parametrize('width,height', [(1024, 768), (390, 844)])
def test_legacy_email_editor_link_tokens_and_used_token_removal(live_server, browser_page, width, height):
    """Without email branding the school keeps the legacy editor; its scripts toggle `hidden`."""
    from core.models import SchoolCustomToken, SchoolEmailTemplate

    def seed():
        school = SchoolFactory(plan='starter')
        user = SchoolAdminMembershipFactory(school=school).user
        token = SchoolCustomToken.objects.create(school=school, key='teacher', label='Teacher name')
        SchoolEmailTemplate.objects.create(school=school, name='Lesson reminder', subject='Lesson',
                                           body='Your teacher is {{teacher}}.')
        return school, user, token
    school, user, token = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, user)
    create_url = live_server.url + reverse('school_email_template_create', args=[school.slug])
    page.goto(create_url)

    editor = page.locator('#body-editor')
    expect(editor).to_have_attribute('aria-labelledby', 'body-label')
    popover = page.locator('#link-popover')
    link = page.get_by_role('button', name='Link', exact=True)
    expect(popover).to_be_hidden()
    editor.click()
    page.keyboard.type('Hello ')
    link.click()
    expect(popover).to_be_visible()
    expect(link).to_have_attribute('aria-expanded', 'true')
    # A pt-btn with the hidden attribute must not render (components.css [hidden] rule).
    expect(page.get_by_role('button', name='Remove', exact=True)).to_be_hidden()
    page.keyboard.press('Escape')
    expect(popover).to_be_hidden()
    expect(link).to_have_attribute('aria-expanded', 'false')

    first_name = page.get_by_role('button', name='{{first_name}}', exact=True)
    assert _touch_height(page, first_name) >= 44
    for name in ('Bold', 'Italic', 'Underline'):
        assert _touch_height(page, page.get_by_role('button', name=name, exact=True)) >= 44
    editor.click()
    page.keyboard.press('End')
    first_name.click()
    expect(editor).to_contain_text('{{first_name}}')

    add = page.get_by_role('button', name='+ Add token', exact=True)
    panel = page.locator('#ct-add-panel')
    expect(panel).to_be_hidden()
    add.click()
    expect(panel).to_be_visible()
    expect(add).to_be_hidden()
    expect(page.get_by_label('Key', exact=True)).to_be_focused()
    panel.get_by_role('button', name='Cancel', exact=True).click()
    expect(panel).to_be_hidden()
    expect(add).to_be_focused()
    assert_fits(page)
    assert_accessible(page, 'main')

    # The link field sits inside the template form: its leftover "https://" must not block saving.
    assert page.evaluate("document.getElementById('tmpl-form').checkValidity()")
    page.get_by_label('Template Name').fill('Welcome note')
    page.get_by_label('Subject Line').fill('Welcome')
    with page.expect_navigation():
        page.get_by_role('button', name='Save Template', exact=True).click()
    saved = db_call(lambda: SchoolEmailTemplate.objects.get(school=school, name='Welcome note'))
    assert '{{first_name}}' in saved.body and 'Hello' in saved.body

    # A token that a template uses is removed only after the confirmation page (a POST response).
    page.goto(create_url)
    page.once('dialog', lambda dialog: dialog.accept())
    with page.expect_navigation():
        page.get_by_role('button', name='Remove teacher', exact=True).click()
    expect(page.get_by_role('heading', level=1)).to_have_text('Remove Custom Token')
    expect(page.locator('main')).to_contain_text('Lesson reminder')
    delete = page.get_by_role('button', name='Delete anyway', exact=True)
    assert _touch_height(page, delete) >= 44
    assert_fits(page)
    assert_accessible(page, 'main')
    assert db_call(lambda: SchoolCustomToken.objects.filter(pk=token.pk).exists())
    with page.expect_navigation():
        delete.click()
    assert not db_call(lambda: SchoolCustomToken.objects.filter(pk=token.pk).exists())


@pytest.mark.parametrize('route', ['school_program_edit', 'school_session_generate'])
def test_auto_enroll_reveals_waitlist_option(live_server, browser_page, route):
    from core.models import SchoolProgram

    def seed():
        school = SchoolFactory(plan='pro')
        user = SchoolAdminMembershipFactory(school=school).user
        program = SchoolProgram.objects.create(school=school, name='Piano', code='piano')
        return school, user, program
    school, user, program = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': 390, 'height': 844})
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse(route, args=[school.slug, program.pk]))
    auto_enroll = page.get_by_label('Auto-enroll on submit')
    waitlist = page.get_by_label('Enable waitlist when at capacity')
    expect(auto_enroll).not_to_be_checked()
    expect(waitlist).to_be_hidden()
    assert page.locator('label.pt-check').first.bounding_box()['height'] >= 44
    auto_enroll.check()
    expect(waitlist).to_be_visible()
    auto_enroll.uncheck()
    expect(waitlist).to_be_hidden()
    assert_fits(page)
    assert_accessible(page, 'main')
