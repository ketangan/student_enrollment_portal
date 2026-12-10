"""Submission and lead records: layout, inline editing and the message composer in a real browser."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory, SubmissionFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


@pytest.mark.parametrize('width', [1280, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
def test_record_pages_compose_edit_and_fit(live_server, browser_page, width):
    def seed():
        school = SchoolFactory(slug='south-bay-music-review', is_demo=True, plan='pro',
                               feature_flags={'student_tags_enabled': True, 'leads_enabled': True})
        user = SchoolAdminMembershipFactory(school=school).user
        submission = SubmissionFactory(school=school)
        submission.data = {**submission.data, 'parent_email': 'parent@example.test', 'parent_phone': '555-0100'}
        submission.save(update_fields=['data'])
        lead = LeadFactory(school=school, email='lead@example.test', phone='555-0101')
        return school, user, submission, lead
    school, user, submission, lead = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, user)
    coarse = page.evaluate("matchMedia('(pointer: coarse)').matches")
    submission_url = reverse('school_submission_detail', args=[school.slug, submission.pk])
    records = [
        (submission_url, '', 'sub-'),
        (reverse('school_lead_detail', args=[school.slug, lead.pk]), 'lead-', 'lead-'),
    ]
    for url, prefix, popover_prefix in records:
        page.goto(live_server.url + url)
        expect(page.get_by_role('heading', level=1)).to_be_visible()
        assert_fits(page)
        assert_accessible(page, 'main')
        # Copy buttons sit beside the address: 32px for a mouse, 44px on touch.
        copy = page.get_by_role('button', name='Copy email')
        assert copy.bounding_box()['height'] == (44 if coarse else 32)

        # Unfilled placeholders are flagged while typing and cleared once replaced.
        warning = page.locator(f'#{prefix}token-warning')
        subject = page.locator(f'#{prefix}msg-subject')
        expect(warning).to_be_hidden()
        subject.fill('About [Student name]')
        expect(warning).to_be_visible()
        expect(page.locator(f'#{prefix}token-warning-list')).to_have_text('[Student name]')
        subject.fill('About your application')
        expect(warning).to_be_hidden()

        # An empty message is refused in place and marked invalid until the editor is used again.
        editor = page.locator(f'#{prefix}msg-body-editor')
        page.get_by_role('button', name='Send', exact=True).click()
        expect(editor).to_have_attribute('aria-invalid', 'true')
        assert page.url == live_server.url + url
        expect(editor).to_be_focused()
        editor.press_sequentially('Hi')
        expect(editor).not_to_have_attribute('aria-invalid', 'true')

        # Clicking a link in the message previews its address; Close dismisses the preview.
        editor.evaluate("el => { el.innerHTML = 'See <a href=\"https://example.com/guide\">the guide</a>'; }")
        editor.locator('a').click()
        popover = page.locator(f'#{popover_prefix}link-popover')
        expect(popover).to_be_visible()
        expect(popover).to_contain_text('https://example.com/guide')
        assert_fits(page)
        popover.get_by_role('button', name='Close').click()
        expect(popover).to_be_hidden()

    # The application switches between its summary and the inline edit form.
    page.goto(live_server.url + submission_url)
    view, edit = page.locator('#snap-view'), page.locator('#snap-edit')
    expect(edit).to_be_hidden()
    page.get_by_role('button', name='Edit', exact=True).click()
    expect(edit).to_be_visible()
    expect(view).to_be_hidden()
    assert_fits(page)
    assert_accessible(page, 'main')
    edit.get_by_role('button', name='Cancel').first.click()
    expect(view).to_be_visible()
    expect(edit).to_be_hidden()


@pytest.mark.parametrize('width', [1280, 390])
def test_bulk_print_opens_a_print_document_from_the_list(live_server, browser_page, width):
    def seed():
        school = SchoolFactory(slug='bulk-print-review', plan='pro')
        user = SchoolAdminMembershipFactory(school=school).user
        for name in ('Ada', 'Grace'):
            submission = SubmissionFactory(school=school)
            submission.data = {**submission.data, 'student_first_name': name, 'parent_email': f'{name.lower()}@example.test'}
            submission.save(update_fields=['data'])
        return school, user
    school, user = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse('school_submissions', args=[school.slug]))
    for checkbox in page.locator('.submission-checkbox').all():
        checkbox.check()
    with page.expect_popup() as popup:
        page.locator('#bulk-action-bar').get_by_role('button', name='Print').click()
    sheet = popup.value
    sheet.set_viewport_size({'width': width, 'height': 900})
    expect(sheet.get_by_role('heading', level=1)).to_contain_text('Applications')
    expect(sheet.locator('.submission-block')).to_have_count(2)
    expect(sheet.get_by_role('heading', level=2)).to_have_count(2)
    toolbar = sheet.get_by_role('toolbar', name='Print')
    expect(toolbar).to_contain_text('2 submissions ready to print.')
    assert toolbar.get_by_role('button', name='Print / Save PDF').bounding_box()['height'] >= 36
    assert_fits(sheet)
    assert_accessible(sheet, 'body')
    # The toolbar is for the screen only.
    sheet.emulate_media(media='print')
    expect(toolbar).to_be_hidden()
    sheet.close()
