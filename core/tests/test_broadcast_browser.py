"""Broadcast: compose (audience popover, filter chips, merge fields), sent history and preview in a real browser."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import BroadcastMessage, BroadcastRecipient
from core.tests.factories import LeadFactory, SchoolAdminMembershipFactory, SchoolFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


@pytest.mark.parametrize('width', [1280, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
def test_broadcast_compose_history_and_preview(live_server, browser_page, width):
    def seed():
        school = SchoolFactory(slug='broadcast-browser', plan='pro',
                               feature_flags={'broadcast_enabled': True, 'student_tags_enabled': True})
        user = SchoolAdminMembershipFactory(school=school).user
        # An apostrophe in a program name used to break the inline onclick handlers.
        LeadFactory(school=school, email='kids@example.test', interested_in_value="Kids' piano")
        LeadFactory(school=school, email='voice@example.test', interested_in_value='Voice')
        sent = BroadcastMessage.objects.create(
            school=school, subject='Winter recital dates', body='Our recital is on Saturday.',
            include_leads=True, include_submissions=False, created_by=user,
            recipient_count=1, sent_count=1, delivery_state='complete')
        BroadcastRecipient.objects.create(broadcast=sent, email='kids@example.test', source='lead', status='sent')
        return school, user, sent
    school, user, sent = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, user)
    coarse = page.evaluate("matchMedia('(pointer: coarse)').matches")
    page.goto(live_server.url + reverse('school_broadcast', args=[school.slug]))
    expect(page.get_by_role('heading', level=1)).to_have_text('Broadcast')
    assert_fits(page)
    assert_accessible(page, 'main')

    # Tabs follow the tablist pattern: arrow keys move between New Message and Sent.
    compose_tab, sent_tab = page.locator('#tab-compose'), page.locator('#tab-sent')
    expect(compose_tab).to_have_attribute('aria-selected', 'true')
    compose_tab.focus()
    page.keyboard.press('ArrowRight')
    expect(sent_tab).to_have_attribute('aria-selected', 'true')
    expect(sent_tab).to_be_focused()
    expect(page.locator('#view-sent')).to_be_visible()
    expect(page.locator('#view-compose')).to_be_hidden()

    # A sent broadcast opens from the keyboard (it was a click-only row before).
    toggle = page.locator(f'#toggle-{sent.pk}')
    detail = page.locator(f'#detail-{sent.pk}')
    expect(detail).to_be_hidden()
    toggle.focus()
    page.keyboard.press('Enter')
    expect(detail).to_be_visible()
    expect(toggle).to_have_attribute('aria-expanded', 'true')
    expect(detail).to_contain_text('Our recital is on Saturday.')
    assert toggle.bounding_box()['height'] >= 44
    assert_fits(page)
    assert_accessible(page, 'main')
    page.locator(f'#bm-row-{sent.pk} .bc-sent-subject').click()  # the summary row is still a mouse target
    expect(detail).to_be_hidden()

    page.get_by_role('button', name='New broadcast').click()
    expect(page.locator('#view-compose')).to_be_visible()
    expect(compose_tab).to_be_focused()

    # The audience popover opens from its trigger and Escape returns focus there.
    people = page.locator('#people-btn')
    popover = page.locator('#afd')
    people.click()
    expect(popover).to_be_visible()
    expect(people).to_have_attribute('aria-expanded', 'true')
    assert_fits(page)
    page.keyboard.press('Escape')
    expect(popover).to_be_hidden()
    expect(people).to_be_focused()

    # Choose leads interested in "Kids' piano": a removable chip appears and the live count follows.
    people.click()
    leads = popover.get_by_role('button', name='Leads', exact=True)
    leads.click()
    expect(leads).to_have_attribute('aria-pressed', 'true')
    program = popover.get_by_role('button', name="Kids' piano")
    program.click()
    expect(program).to_have_attribute('aria-pressed', 'true')
    popover.get_by_role('button', name='Apply').click()
    expect(popover).to_be_hidden()
    chip = page.locator('.bc-chip')
    expect(chip).to_have_count(1)
    expect(chip).to_contain_text("Kids' piano")
    expect(page.locator('#recip-panel-title')).to_have_text('1 recipient')
    expect(page.locator('#recip-list')).to_contain_text('kids@example.test')
    remove = chip.get_by_role('button', name="Remove filter Kids' piano")
    box = remove.bounding_box()
    assert (box['width'], box['height']) == ((44, 44) if coarse else (32, 36)), (width, coarse, box)
    assert_fits(page)
    assert_accessible(page, 'main')
    remove.click()
    expect(page.locator('.bc-chip')).to_have_count(0)
    expect(page.locator('#recip-panel-title')).to_have_text('2 recipients')
    expect(page.locator('#action-note')).to_have_text('Sending to 2 recipients · each gets a separate email')

    # Borderless fields show focus by underlining their row.
    subject = page.locator('#bc-subject')
    subject.focus()
    assert page.locator('#bc-subject').evaluate("el => getComputedStyle(el.parentElement).boxShadow") != 'none'
    subject.fill('Spring concert')

    # Merge fields insert at the caret; the More menu closes on Escape.
    body = page.locator('textarea[name="body"]')
    body.fill('Hello ')
    token = page.locator('.bc-merge > [data-token]').first
    token_text = token.get_attribute('data-token')
    token.click()
    expect(body).to_have_value('Hello ' + token_text)
    more = page.locator('#more-tokens-btn')
    if more.count():
        more.click()
        expect(page.locator('#more-tokens-dd')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page.locator('#more-tokens-dd')).to_be_hidden()
        expect(more).to_be_focused()

    # Preview shows the composed email and the full recipient list on request.
    page.get_by_role('button', name='Preview & Send').click()
    expect(page.get_by_role('heading', level=1)).to_have_text('Preview & Send')
    assert_fits(page)
    assert_accessible(page, 'main')
    expect(page.locator('#preview-subject')).to_have_text('Spring concert')
    show_all = page.locator('#recip-toggle')
    show_all.click()
    expect(page.locator('#recip-list')).to_be_visible()
    expect(show_all).to_have_attribute('aria-expanded', 'true')
    picker = page.locator('#preview-recipient-select')
    second = picker.locator('option').nth(1).text_content()
    picker.select_option(index=1)
    expect(page.locator('#preview-to')).to_contain_text(second)
    assert_fits(page)
    expect(page.get_by_role('button', name='Send now — 2 emails')).to_be_enabled()
