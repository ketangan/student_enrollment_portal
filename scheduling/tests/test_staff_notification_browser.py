import os
import re
from datetime import timedelta
from zoneinfo import ZoneInfo
from io import BytesIO
from pathlib import Path

import pytest
from playwright.sync_api import expect
from PIL import Image

from core.models import SchoolEmailTemplate
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_session_changes import notifications, booked
from scheduling.tests.test_booking_email_templates import activate
from scheduling.tests.test_staff_workshops import intake, create
from testing.browser import db_call, sign_in, assert_fits, assert_separate, assert_accessible

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


def screenshot(page, name):
    output = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    output.mkdir(parents=True, exist_ok=True)
    page.evaluate('scrollTo(0, 0)')
    frame = page.locator('[data-staff-notification] iframe')
    if frame.count() and frame.is_visible():
        expect(frame).to_have_css('opacity', '1')
        page.wait_for_function("!document.querySelector('[data-notification-status]').textContent")
        frame.scroll_into_view_if_needed()
        frame.screenshot(path=str(output / (name + '-email.png')))
        page.screenshot(path=str(output / (name + '-preview.png')))
    else:
        page.screenshot(path=str(output / (name + '.png')), full_page=True)


def assert_brand_painted(page):
    frame = page.locator('[data-staff-notification] iframe')
    expect(frame).to_have_css('opacity', '1')
    pixels = Image.open(BytesIO(frame.screenshot())).convert('RGB')
    blue = sum(r < 100 and 60 < g < 160 and b > 180 for r, g, b in pixels.getdata())
    assert blue > pixels.width * 10, 'The branded header exists in the DOM but is not painted'


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_shared_composer_modes_recipient_and_touch_layout(notifications, live_server, browser_page, width, height):
    s, page = notifications, browser_page
    def prepare():
        activate(s)
        ids = []
        for name in ['Alex Customer', 'Morgan Customer']:
            item = booked(s)
            item.workshop_request.purchaser_name = name
            item.workshop_request.save()
            ids.append(item.pk)
        SchoolEmailTemplate.objects.create(school=s.school, purpose='bookings', name='Short update',
            subject='Update for {{first_name}}', body='<p>Saved note for {{first_name}}</p>', booking_kind='both')
        return ids
    ids = db_call(prepare)
    sign_in(page, live_server, s.user)
    page.set_viewport_size({'width': width, 'height': height})
    page.goto(live_server.url + url(s, 'session_cancel', pk=s.session.pk))
    page.locator('[name=resolution][value=without_refund]').check()
    page.locator('[name=email_customers]').check()
    affected = page.get_by_role("region", name="Affected bookings")
    expect(affected).to_contain_text("2 reservations \u00b7 2 seats")
    expect(affected.get_by_text("1 seat", exact=True)).to_have_count(2)
    composer = page.locator('[data-staff-notification]')
    message = composer.locator('[name=customer_message]')
    expect(message).not_to_be_visible()
    expect(composer.locator('[data-template-message]')).to_contain_text('Hi Alex,')
    expect(composer.locator('[data-template-message]')).not_to_contain_text('Participants')
    expect(composer.locator('[data-notification-preview]')).not_to_be_visible()
    expect(composer).to_have_css('padding-inline-start', '20px')
    expect(composer).to_have_css('padding-inline-end', '20px')
    fields = composer.locator('[data-notification-fields]').bounding_box()
    selector = page.get_by_label('Template', exact=True).bounding_box()
    assert selector['x'] == fields['x']
    assert selector['width'] == fields['width']
    page.get_by_role('button', name='Preview email', exact=True).tap()
    recipient = page.get_by_label('Preview for', exact=True)
    assert recipient.bounding_box()['width'] <= 180
    assert recipient.bounding_box()['height'] >= 44
    assert_separate(recipient, page.get_by_role('button', name='Hide preview', exact=True))
    recipient.select_option(str(ids[1]))
    preview = page.frame_locator('iframe[title="Booking email preview"]')
    expect(preview.locator('body')).to_contain_text('Hi Morgan,')
    expect(preview.get_by_text('Test Studio', exact=True)).to_be_visible()
    assert_brand_painted(page)
    assert_fits(page)
    screenshot(page, f'staff-composer-default-{width}x{height}')
    page.get_by_label('Template', exact=True).select_option(label='Short update')
    expect(preview.locator('body')).to_contain_text('Saved note for Morgan')
    expect(message).not_to_be_visible()
    page.get_by_label('Template', exact=True).select_option('custom')
    expect(message).to_be_visible()
    message.fill('Our instructor is unavailable. Please contact us to rebook.')
    y = page.evaluate('scrollY')
    expect(preview.locator('body')).to_contain_text('Our instructor is unavailable.')
    expect(preview.get_by_text('Test Studio', exact=True)).to_be_visible()
    assert abs(page.evaluate('scrollY') - y) < 3
    expect(message).to_be_focused()
    assert_brand_painted(page)
    for absent in ['Participants', 'Previous time', 'Hi Morgan', 'Your workshop has been canceled']:
        expect(preview.locator('body')).not_to_contain_text(absent)
    assert_fits(page)
    screenshot(page, f'staff-composer-custom-{width}x{height}')
    page.get_by_role('button', name='Hide preview', exact=True).tap()
    expect(composer.locator('[data-notification-preview]')).not_to_be_visible()
    original_message = message.input_value()
    page.locator('[name=email_customers]').uncheck()
    expect(message).to_be_disabled()
    with page.expect_response(lambda response: response.request.headers.get('x-notification-preview') == '1') as refreshed:
        page.locator('[name=email_customers]').check()
    refreshed.value.finished()
    expect(composer.locator('[data-notification-status]')).to_be_empty()
    expect(message).to_have_value(original_message)
    if width == 1440:
        assert_accessible(page, '[data-staff-notification]')


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_reservation_edit_reuses_composer_and_previews_unsaved_contact(intake, live_server, browser_page, width, height):
    s, page = intake, browser_page
    item = db_call(lambda: create(s))
    sign_in(page, live_server, s.user)
    page.set_viewport_size({'width': width, 'height': height})
    page.goto(live_server.url + url(s, 'staff_booking_edit', public_id=item.public_id))
    page.locator('[name=purchaser_name]').fill('Alex Updated')
    composer = page.locator('[data-staff-notification]')
    expect(composer).to_be_visible()
    page.get_by_role('button', name='Preview email', exact=True).click()
    preview = page.frame_locator('iframe[title="Booking email preview"]')
    expect(preview.locator('body')).to_contain_text('Hi Alex,')
    page.get_by_label('Template', exact=True).select_option('custom')
    composer.locator('[name=customer_message]').fill('Your new booking time is confirmed.')
    expect(preview.locator('body')).to_contain_text('Your new booking time is confirmed.')
    expect(preview.locator('body')).not_to_contain_text('Balance due')
    assert_fits(page)
    screenshot(page, f'staff-composer-edit-{width}x{height}')
    source = db_call(lambda: type(item.workshop_request).objects.get(pk=item.workshop_request_id))
    assert source.purchaser_name != 'Alex Updated'


@pytest.mark.parametrize('width', [390, 768])
@pytest.mark.parametrize('action', ['session_edit', 'session_cancel', 'reservation_edit', 'reservation_cancel'])
def test_calendar_dialog_mounts_same_composer(notifications, live_server, browser_page, mailoutbox, width, action):
    s, page = notifications, browser_page
    def prepare():
        # Saturday evening locally is Sunday UTC: exercise the week boundary.
        start = s.session.starts_at.astimezone(ZoneInfo(s.location.timezone_name))
        start = (start + timedelta(days=(5-start.weekday()) % 7)).replace(hour=17, minute=0, second=0, microsecond=0)
        s.session.starts_at, s.session.ends_at = start, start + timedelta(hours=1)
        s.session.save(update_fields=['starts_at', 'ends_at'])
        s.session.refresh_from_db()
        return booked(s)
    item = db_call(prepare)
    sign_in(page, live_server, s.user)
    page.set_viewport_size({'width': width, 'height': 1024})
    local_date = s.session.starts_at.astimezone(ZoneInfo(s.location.timezone_name)).date()
    page.goto(live_server.url + url(s, 'workspace') + '?view=calendar&date=' + local_date.isoformat())
    page.locator('.ec-event').first.click()
    detail = page.locator('#calendar-detail')
    expect(detail).to_be_visible()
    if action == 'session_edit':
        detail.get_by_role('button', name='Edit session', exact=True).click()
    elif action == 'session_cancel':
        detail.get_by_role('button', name='Cancel session', exact=True).click()
    else:
        detail.get_by_role('button', name=re.compile('^Edit booking for' if action == 'reservation_edit' else '^Cancel reservation for')).click()
    editor = page.locator('dialog[open] [data-calendar-editor]')
    expect(editor).to_be_visible()
    if 'cancel' in action:
        editor.locator('[name=resolution][value=without_refund]').check()
        editor.locator('[name=email_customers]').check()
    if action == 'reservation_edit':
        editor.locator('[name=purchaser_name]').fill('Alex Modal')
    composer = editor.locator('[data-staff-notification]')
    expect(composer).to_have_count(1)
    expect(composer.locator('[data-notification-preview]')).not_to_be_visible()
    composer.get_by_label('Template', exact=True).select_option('custom')
    composer.locator('[name=customer_message]').fill('A message from the calendar.')
    assert composer.locator('[data-customer-note]').evaluate('el => getComputedStyle(el).marginTop') == '16px'
    assert composer.locator('.notification-recipient').evaluate('el => getComputedStyle(el).display') == 'flex'
    assert composer.locator('.notification-recipient').bounding_box()['height'] <= 48
    assert composer.locator('[data-preview-recipient]').bounding_box()['width'] <= 180
    composer.get_by_role('button', name='Preview email', exact=True).click()
    expect(composer.frame_locator('iframe').locator('body')).to_contain_text('A message from the calendar.')
    expect(composer.frame_locator('iframe').locator('body')).not_to_contain_text('Participants')
    assert_fits(page)
    screenshot(page, f'staff-composer-modal-{action}-{width}')
    original = db_call(lambda: type(item).objects.get(pk=item.pk))
    assert original.state == 'confirmed'
    if action == 'session_edit':
        editor.locator('[name=duration_minutes]').fill('75')
        editor.locator('[name=duration_minutes]').blur()
        expect(editor.locator('[data-session-live-review]')).to_contain_text('6:15 PM')
        submit = editor.get_by_role('button', name=re.compile('^(Save session|Confirm changes)$'))
    elif action == 'reservation_edit':
        submit = editor.locator('[data-reservation-save]')
    else:
        submit = editor.get_by_role('button', name='Cancel session' if action == 'session_cancel' else 'Cancel reservation', exact=True)
    submit.click()
    expect(page.locator('dialog[open] [data-calendar-editor]')).to_have_count(0)
    db_call(item.refresh_from_db)
    db_call(s.session.refresh_from_db)
    if 'cancel' in action:
        assert item.state == 'canceled'
        assert s.session.is_published is (action != 'session_cancel')
    elif action == 'session_edit':
        assert s.session.ends_at - s.session.starts_at == timedelta(minutes=75)
        assert item.ends_at == s.session.ends_at
    else:
        assert db_call(lambda: item.workshop_request.purchaser_name) == 'Alex Modal'
    from scheduling import messaging
    db_call(lambda: messaging.process_batch(s.profile.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert len(mailoutbox) == 1
    assert mailoutbox[0].to == [db_call(lambda: item.workshop_request.purchaser_email)]
    assert 'A message from the calendar.' in mailoutbox[0].body
    page.reload()
    expect(page.locator('.ec')).to_be_visible()


def test_recurring_scope_updates_composer_recipient_choices(notifications, live_server, browser_page):
    from scheduling.tests.test_recurring_session_editor import series, endpoint
    s, page = notifications, browser_page
    def prepare():
        other = series(s)
        first = booked(s)
        seed = s.session
        s.session = other
        second = booked(s)
        s.session = seed
        return first.pk, second.pk
    first, second = db_call(prepare)
    sign_in(page, live_server, s.user)
    page.set_viewport_size({'width': 768, 'height': 1024})
    page.goto(live_server.url + endpoint(s))
    recipient = page.locator('[data-preview-recipient]')
    expect(recipient.locator('option')).to_have_count(2)
    recipient.select_option(str(second))
    page.locator('[name=scope][value=one]').check()
    expect(recipient.locator('option')).to_have_count(1)
    expect(recipient).to_have_value(str(first))
    expect(page.locator('[data-notification-recipient-count]')).to_have_text('1 recipient')
    page.get_by_role('button', name='Preview email', exact=True).click()
    expect(page.locator('[data-notification-status]')).to_be_empty()
    expect(page.locator('[data-staff-notification] iframe')).to_have_css('opacity', '1')
    assert_fits(page)
    screenshot(page, 'staff-composer-recurring-768x1024')
