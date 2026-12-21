"""Touch-size, navigation and persistence checks for booking communication settings."""
import os
import re
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from core.models import SchoolEmailTemplate
from scheduling.models import SchedulingProfile
from scheduling.message_models import BookingMessage
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_session_changes import notifications
from scheduling.tests.test_notification_preferences import failed, template
from scheduling.tests.test_booking_email_templates import activate
from testing.browser import sign_in, db_call, assert_fits, assert_accessible

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


def test_phone_booking_template_card_fits_empty_and_populated(stock, live_server, browser_page):
    page = browser_page
    page.set_viewport_size({'width': 390, 'height': 844})
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'email_settings'))
    region = page.locator('[role="region"][aria-label="Booking email templates"]')
    expect(region.get_by_text('No booking email templates yet.')).to_be_visible()
    assert region.evaluate('el => el.scrollWidth <= el.clientWidth')
    db_call(lambda: SchoolEmailTemplate.objects.create(school=stock.school, purpose='bookings',
        name='Party prep checklist', subject='Party', body='Party details'))
    page.reload()
    edit = region.get_by_role('link', name='Edit Party prep checklist')
    expect(edit).to_be_visible()
    assert region.evaluate('el => el.scrollLeft === 0 && el.scrollWidth <= el.clientWidth')
    for locator in (edit, region.get_by_role('columnheader', name='Included button')):
        box, card = locator.bounding_box(), region.bounding_box()
        assert card['x'] <= box['x'] < box['x'] + box['width'] <= min(390, card['x'] + card['width'])
    edit.tap()
    page.wait_for_load_state('load')
    label = page.locator('[data-email-editor] label')
    expect(label).to_have_text('Message')
    expect(label).to_have_css('text-transform', 'none')
    expect(label).to_have_attribute('for', 'email-rich-message')


def snapshot(page, name):
    output = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    output.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(output / (name + '.png')), full_page=True)


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_old_notifications_page_reloads_saved_choices(notifications, live_server, browser_page, width, height):
    s, page = notifications, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, s.user)
    path = live_server.url + url(s, 'guest_communication')
    page.goto(path)
    # Unchecked controls on the old page sent only the action and CSRF token.
    with page.expect_navigation() as submitted:
        page.locator('[data-notification-settings]').evaluate("""form => {
            form.querySelector('[name=notification_preferences_version]').remove();
            form.querySelectorAll('input[type=checkbox]').forEach(input => input.checked = false);
            form.requestSubmit();
        }""")
    assert submitted.value.status == 400
    alert = page.get_by_role('alert').filter(has_text='Nothing was saved')
    expect(alert).to_be_visible()
    expect(page.get_by_role('button', name='Save notifications')).to_have_count(0)
    assert_fits(page)
    assert_accessible(page, '.communication-section')
    snapshot(page, f'notifications-outdated-{width}x{height}')
    reload_link = alert.get_by_role('link', name='Reload', exact=True)
    expect(reload_link).to_have_attribute('href', url(s, 'guest_communication'))
    with page.expect_navigation():
        if width == 1440:
            reload_link.press('Enter')
        else:
            reload_link.tap()
    expect(page.locator('[name=workshop_confirmation]')).to_be_checked()
    expect(page.locator('[name=party_confirmation]')).not_to_be_checked()
    page.locator('[name=party_reminder]').tap()
    with page.expect_navigation():
        page.get_by_role('button', name='Save notifications').tap()
    choices = db_call(lambda: SchedulingProfile.objects.get(pk=s.profile.pk).notification_preferences)
    assert choices['workshop_confirmation'] and choices['party_reminder'] and not choices['party_confirmation']


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_open_email_before_history_script_loads(notifications, live_server, browser_page, width, height):
    s, page = notifications, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    message = db_call(lambda: failed(s))
    sign_in(page, live_server, s.user)
    pending_scripts = []
    page.route('**/email-history.js*', lambda route: pending_scripts.append(route))
    page.goto(live_server.url + url(s, 'guest_communication') + '?email_status=failed',
              wait_until='commit')
    row = page.locator(f'details[data-message-id="{message.public_id}"]')
    expect(row.locator('summary')).to_be_visible()
    row.evaluate("el => el.addEventListener('toggle', () => {el.dataset.toggled = 'true';})")
    row.locator('summary').tap()
    expect(row).to_have_attribute('data-toggled', 'true')
    expect(row).to_have_attribute('open', '')
    assert pending_scripts, 'History script must remain blocked until after the native toggle'
    pending_scripts.pop().continue_()
    resend = row.get_by_role('button', name='Resend', exact=True)
    expect(resend).to_be_visible()
    assert_fits(page)
    resend.tap()
    expect(row.locator('[data-message-load-status]')).to_have_text('Email queued.')
    assert db_call(lambda: BookingMessage.objects.get(pk=message.pk).state) == 'queued'


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_notifications_saved_messages_delete_and_resend(notifications, live_server, browser_page, width, height):
    s, page = notifications, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    def prepare():
        activate(s)
        return template(s, is_active=False), failed(s)
    saved, message = db_call(prepare)
    sign_in(page, live_server, s.user)
    path = live_server.url + url(s, 'guest_communication')
    page.goto(path)
    expect(page.locator('.communication-notifications input[type=checkbox]')).to_have_count(11)
    for group in ("Automatic emails", "Staff defaults", "On request"):
        expect(page.get_by_role("heading", name=group, exact=True)).to_be_visible()
    expect(page.get_by_role('button', name='Save notifications')).to_be_disabled()
    toggle = page.locator('[name=party_appointment_reminder]')
    # The entire labelled row is the touch target, including the text.
    target = page.locator('label.pt-switch').filter(has=toggle)
    bounds = target.bounding_box()
    assert bounds['height'] >= 44 and bounds['width'] >= 44
    toggle.tap()
    expect(toggle).to_be_checked()
    toggle.tap()
    expect(toggle).not_to_be_checked()
    target.tap(position={'x': 12, 'y': 16})
    expect(toggle).to_be_checked()
    with page.expect_navigation(wait_until='load'):
        page.get_by_role('button', name='Save notifications').tap()
    page.reload()
    expect(page.locator('[name=party_appointment_reminder]')).to_be_checked()
    expect(page.locator('[name=workshop_appointment_reminder]')).not_to_be_checked()
    assert db_call(lambda: SchedulingProfile.objects.get(pk=s.profile.pk).notification_preferences['party_appointment_reminder'])
    assert_fits(page)
    assert_accessible(page, '.communication-section')
    snapshot(page, f'notifications-{width}x{height}')
    edit = page.get_by_role('link', name='Edit Party appointment reminder', exact=True)
    assert edit.bounding_box()['width'] >= 44
    edit.tap()
    expect(page.get_by_role('textbox', name='Name', exact=True)).to_have_value('Party appointment reminder')
    expect(page.locator('[name=is_active]')).to_have_count(0)
    expect(page.locator('[data-template-delete-open]')).to_have_count(0)
    assert_fits(page)
    page.goto(path)
    # Finish the tab's fragment navigation before tapping the editor link.
    with page.expect_navigation(wait_until='load'):
        page.get_by_role('link', name='Saved messages', exact=False).tap()
    page.get_by_role('link', name='Edit Saved wording', exact=True).tap()
    expect(page).to_have_url(re.compile(rf'/settings/email/templates/{saved.pk}/$'))
    # email-editor.js is deferred: it attaches the Delete handler and then reveals
    # the rich editor in one run, so the editor's visibility proves Delete works.
    expect(page.locator('[contenteditable]')).to_be_visible()
    expect(page.locator('.email-template-list')).to_contain_text('Saved wording')
    expect(page.locator('[name=is_active]')).to_have_count(0)
    expect(page.locator('[data-template-delete-open]')).to_have_css('color', 'rgb(185, 28, 28)')
    page.get_by_role('button', name='Delete', exact=True).tap()
    confirmation = page.locator('[data-template-delete-confirm]')
    expect(confirmation).to_be_visible()
    expect(confirmation.get_by_role('button', name='Delete', exact=True)).to_have_css('background-color', 'rgb(185, 28, 28)')  # --pt-danger
    expect(confirmation.get_by_role('button', name='Delete', exact=True)).to_have_css('color', 'rgb(255, 255, 255)')
    expect(page.get_by_role('button', name='Keep', exact=True)).to_be_focused()
    assert_fits(page)
    snapshot(page, f'delete-saved-message-{width}x{height}')
    page.get_by_role('button', name='Keep', exact=True).tap()
    expect(confirmation).not_to_be_visible()
    expect(page.locator('[data-template-delete-open]')).to_be_focused()
    assert db_call(lambda: SchoolEmailTemplate.objects.filter(pk=saved.pk).exists())
    page.locator('[contenteditable]').fill('')
    page.get_by_role('button', name='Delete', exact=True).tap()
    confirmation.get_by_role('button', name='Delete', exact=True).tap()
    expect(page).to_have_url(path + '?notification_tab=saved')
    page.wait_for_load_state('load')
    assert not db_call(lambda: SchoolEmailTemplate.objects.filter(pk=saved.pk).exists())
    def delayed_filter(route):
        response = route.fetch()
        time.sleep(0.3)  # Exercise the asynchronous list replacement on slower CI.
        route.fulfill(response=response)
    page.route('**/*email_history=1*', delayed_filter)
    failed_filter = page.get_by_role('link', name='Failed', exact=True)
    with page.expect_response(lambda response: 'email_history=1' in response.url):
        failed_filter.tap()
    # The old list contains this same message until the filter response arrives.
    expect(failed_filter).to_have_attribute('aria-current', 'true')
    expect(page.locator('[data-email-list]')).not_to_have_attribute('aria-busy', 'true')
    row = page.locator(f'details[data-message-id="{message.public_id}"]')
    row.locator('summary').tap()
    resend = row.get_by_role('button', name='Resend', exact=True)
    expect(resend).to_be_visible()
    assert resend.bounding_box()['height'] >= 44
    assert_fits(page)
    snapshot(page, f'failed-email-{width}x{height}')
    resend.tap()
    expect(row.locator('[data-message-load-status]')).to_have_text('Email queued.')
    expect(resend).to_have_count(0)
    assert db_call(lambda: BookingMessage.objects.get(pk=message.pk).state) == 'queued'
    assert_fits(page)


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_event_save_and_notification_toggle_are_independent(notifications, live_server, browser_page,
                                                             mailoutbox, width, height):
    from scheduling import messaging, party_notifications
    from scheduling.tests.test_session_changes import booked

    s, page = notifications, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    record = db_call(lambda: template(s, booking_kind='workshop', booking_event='workshop_confirmation',
                                     is_active=False))
    sign_in(page, live_server, s.user)
    path = live_server.url + url(s, 'guest_communication')
    toggle = page.locator('[name=workshop_confirmation]')

    def switch():
        toggle.tap()
        with page.expect_navigation():
            page.get_by_role('button', name='Save notifications').tap()

    page.goto(path)
    expect(toggle).to_be_checked()
    switch()
    expect(toggle).not_to_be_checked()
    page.get_by_role('link', name='Edit Workshop confirmation', exact=True).tap()
    notice = page.get_by_text('Standard wording is in use.', exact=False)
    expect(notice).to_be_visible()
    expect(page.locator('[contenteditable]')).to_be_visible()
    preview = page.frame_locator('[data-preview-frame]').locator('body')
    expect(preview).to_contain_text('Saved body')
    assert_fits(page)
    snapshot(page, f'inactive-event-{width}x{height}')
    page.locator('[name=subject]').fill('Studio confirmation')
    page.locator('[contenteditable]').fill('See you in the studio')
    expect(preview).to_contain_text('See you in the studio')
    assert not db_call(lambda: SchoolEmailTemplate.objects.get(pk=record.pk).is_active)
    with page.expect_navigation():
        page.get_by_role('button', name='Save template', exact=True).tap()
    expect(notice).to_have_count(0)
    assert db_call(lambda: SchoolEmailTemplate.objects.get(pk=record.pk).is_active)
    page.goto(path)
    expect(toggle).not_to_be_checked()

    def confirm_booking():
        item = booked(s)
        party_notifications.capture_for_reservation(item.pk)
        return messaging.process_batch(s.profile.pk)

    assert db_call(confirm_booking) == 0 and not mailoutbox
    switch()
    expect(toggle).to_be_checked()
    assert db_call(confirm_booking) == 1
    assert [m.subject for m in mailoutbox] == ['Studio confirmation']
    assert 'See you in the studio' in mailoutbox[0].body


@pytest.mark.parametrize('branded', [False, True])
def test_enrollment_template_keeps_existing_controls_without_booking_delete(live_server, browser_page, branded):
    from core.tests.factories import SchoolFactory, SchoolAdminMembershipFactory
    from django.urls import reverse
    page = browser_page
    page.set_viewport_size({'width': 768, 'height': 1024})
    def prepare():
        school = SchoolFactory(feature_flags={'enable_email_branding': branded})
        member = SchoolAdminMembershipFactory(school=school, role='owner')
        record = SchoolEmailTemplate.objects.create(school=school, name='Enrollment welcome', subject='Welcome', body='<p>Hello</p>')
        return school, member.user, record
    school, user, record = db_call(prepare)
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse('school_email_template_edit', args=[school.slug, record.pk]))
    if branded:
        expect(page.locator('[name=is_active]')).to_be_visible()
    else:
        expect(page.get_by_role('button', name='Save Changes', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='Delete Template', exact=True)).to_be_visible()
    expect(page.locator('[data-template-delete-open]')).to_have_count(0)
    expect(page.locator('main')).not_to_contain_text('Saved messages')
    assert_fits(page)
    snapshot(page, f'enrollment-editor-branding-{branded}')
