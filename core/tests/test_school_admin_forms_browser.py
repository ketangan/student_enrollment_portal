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


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844)])
@pytest.mark.parametrize('approval', [True, False])
def test_forms_catalog_placement_round_trip(live_server, browser_page, width, height, approval):
    from core.models import SchoolProgram, Submission

    def seed():
        school = SchoolFactory(plan='custom',
            slug='enrollment-request-demo' if approval else 'south-bay-music',
            unified_program_catalog=not approval,
            program_field_key='interested_in' if approval else 'instrument')
        user = SchoolAdminMembershipFactory(school=school, role='editor').user
        program = SchoolProgram.objects.create(school=school, name='Practice', code='practice',
                                               capacity=2 if approval else None, auto_enroll=approval,
                                               waitlist_enabled=True)
        pending = Submission.objects.create(school=school, program=program, status='New')
        return school, user, program, pending

    school, user, program, pending = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, user)
    forms = live_server.url + reverse('school_settings', args=[school.slug]) + '?tab=forms'
    page.goto(forms)
    section = page.locator('#programs')
    expect(section).to_be_visible()
    expect(section.get_by_text('Staff approval required.', exact=False)).to_have_count(int(approval))
    expect(section.get_by_role('link', name='Practice', exact=True)).to_have_count(0)
    if not approval:
        expect(section).to_contain_text('These are the options shown in the instrument field on your enrollment form.')
        expect(section.get_by_role('cell', name='Unlimited')).to_be_visible()
        expect(section.get_by_role('cell', name='Off', exact=True)).to_be_visible()
    assert_fits(page)
    edit = section.get_by_role('link', name='Edit Practice', exact=True)
    edit.scroll_into_view_if_needed()
    expect(edit).to_be_in_viewport()
    edit.tap()
    expect(page.locator('#id_auto_enroll')).to_have_count(int(not approval))
    if approval:
        expect(page.get_by_text('Staff approval required.', exact=False)).to_be_visible()
    else:
        expect(page.locator('#id_auto_enroll')).not_to_be_checked()
        expect(page.locator('main')).to_contain_text("Submissions are automatically marked Enrolled.")
        page.locator('#id_auto_enroll').check()
        expect(page.locator('#id_waitlist_enabled')).to_be_checked()
        page.locator('#id_auto_enroll').uncheck()
    page.locator('#id_capacity').fill('3')
    assert_fits(page)
    page.get_by_role('button', name='Save Changes', exact=True).tap()
    expect(page).to_have_url(forms)
    expect(section.get_by_role('cell', name='3', exact=True)).to_be_visible()
    db_call(program.refresh_from_db)
    db_call(pending.refresh_from_db)
    assert (program.capacity, program.auto_enroll, program.waitlist_enabled) == (3, approval, True)
    assert pending.status == 'New'
