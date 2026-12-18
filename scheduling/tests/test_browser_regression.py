"""Release browser contracts for booking settings, cancellation and customer selection."""
import os
import re
from pathlib import Path

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from scheduling.models import Location, Reservation
from core.models import School
from scheduling.message_models import BookingMessage
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_session_changes import notifications, booked
from scheduling.tests.test_booking_email_templates import activate
from scheduling.tests.test_workshop_selections import pending_booking
from scheduling import messaging, workshop_followup
from testing.browser import sign_in, assert_fits, assert_separate, assert_accessible, db_call

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.mark.parametrize('width,height,browser_page', [
    (1440, 900, False), (768, 1024, True), (1024, 768, True), (390, 844, True)
], indirect=['browser_page'])
def test_shared_login_team_dialog(booking_member, live_server, browser_page, width, height):
    from core.tests.factories import SchoolAdminMembershipFactory, UserFactory
    from scheduling.models import SchedulingMembership

    def seed():
        user = UserFactory(username="shared.reception")
        SchoolAdminMembershipFactory(user=user)
        return SchedulingMembership.objects.create(user=user, profile=booking_member.profile, role="viewer")

    target = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, booking_member.user)
    slug = db_call(lambda: booking_member.profile.school.slug)
    page.goto(live_server.url + reverse('scheduling:access', args=[slug]))
    manage = page.get_by_role('button', name='Manage shared.reception')
    if width == 1440:
        manage.click()
    else:
        manage.tap()
    dialog = page.locator('dialog.team-dialog[open]')
    expect(dialog).to_contain_text('Contact support')
    expect(dialog.locator('input[name=email], input[name=first_name]')).to_have_count(0)
    expect(dialog.locator('input[name=location_access]').first).to_be_attached()
    assert_accessible(page, 'dialog.team-dialog[open]')
    assert_fits(page)
    page.keyboard.press('Escape')
    expect(manage).to_be_focused()
    manage.press('Enter')
    dialog.get_by_role('combobox', name='Role').select_option('scheduler')
    with page.expect_navigation():
        dialog.get_by_role('button', name='Save role').click()
    assert db_call(lambda: SchedulingMembership.objects.get(pk=target.pk).role) == 'scheduler'


@pytest.mark.parametrize('width,height', [(1440,900), (768,1024), (1024,768), (390,844)])
def test_shared_session_time_layout(stock, live_server, browser_page, width, height):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'session_new', offering_pk=stock.offering.pk))
    page.locator('[name=mode]').select_option('repeat')
    expect(page.locator('[name=capacity]')).to_have_value('1')
    expect(page.locator('[data-repeat-unit]')).to_have_text('week')
    expect(page.locator('[name=shared_start_time]')).to_be_visible()
    expect(page.locator('[data-time-day]')).to_have_count(0)
    fields = [page.locator(f'.form-field:has([name={name}]) input:visible').first for name in ('repeat_date', 'last_date', 'duration_minutes', 'capacity')]
    if width >= 768:
        tops = [field.bounding_box()['y'] for field in fields]
        assert max(tops) - min(tops) <= 1
    assert_fits(page)


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_settings_header_geometry_navigation_and_persistence(stock, live_server, browser_page, width, height):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    other = db_call(lambda: Location.objects.create(profile=stock.profile, name='Second studio'))
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'workspace'))
    location = page.get_by_label('Location', exact=True)
    expect(location).to_be_visible()
    assert_separate(location, page.locator('.pt-appbar__brand'))
    menu = page.get_by_role('button', name='Open navigation', exact=True)
    if width <= 900:
        assert_separate(location, menu)
        assert menu.bounding_box()['height'] >= 44
        menu.tap()
        expect(page.locator('#booking-nav')).to_be_visible()
        assert_separate(location, page.locator('#booking-nav'))
        expect(menu).to_have_attribute('aria-expanded', 'true')
        menu.tap()
        expect(page.locator('#booking-nav')).not_to_be_visible()
        expect(menu).to_have_attribute('aria-expanded', 'false')
    location.select_option(str(other.pk))
    expect(page.get_by_label('Location', exact=True)).to_have_value(str(other.pk))
    page.reload()
    expect(page.get_by_label('Location', exact=True)).to_have_value(str(other.pk))
    evidence = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    evidence.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(evidence / f'location-header-{width}x{height}.png'))
    widths = []
    for name in ['locations', 'guest_communication', 'email_settings', 'access', 'integrations', 'school_billing']:
        page.goto(live_server.url + url(stock, name))
        expect(page.locator('main h1').first).to_be_visible()
        assert_fits(page)
        widths.append(round(page.locator('main').bounding_box()['width']))
        if page.locator('#dashboard-location-filter select').count():
            assert_separate(page.get_by_label('Location', exact=True), page.locator('.pt-appbar__brand'))
    assert len(set(widths)) == 1, widths


def test_notification_settings_and_preview_toggle_survive_reload(stock, live_server, browser_page, mailoutbox):
    page = browser_page
    db_call(lambda: activate(stock))
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'guest_communication'))
    checkbox = page.locator('[name=workshop_appointment_reminder]')
    expect(page.get_by_role('button', name='Save notifications')).to_be_disabled()
    checkbox.check()
    page.get_by_role('button', name='Save notifications').click()
    page.reload()
    expect(page.locator('[name=workshop_appointment_reminder]')).to_be_checked()
    assert_accessible(page, '.communication-notifications')
    assert db_call(lambda: type(stock.profile).objects.get(pk=stock.profile.pk).appointment_reminders_enabled)
    page.goto(live_server.url + url(stock, 'email_settings'))
    toggle = page.locator('[data-preview-toggle]')
    expect(toggle).to_have_attribute('aria-expanded', 'true')
    toggle.focus()
    page.keyboard.press('Enter')
    expect(page.locator('#template-preview')).not_to_be_visible()
    expect(toggle).to_have_attribute('aria-expanded', 'false')
    page.keyboard.press('Enter')
    expect(page.locator('#template-preview')).to_be_visible()
    page.get_by_label('Email address', exact=True).fill('browser-test@example.invalid')
    action = page.locator('[data-email-form]').evaluate("form => new URL(form.getAttribute('action'), location.href).href")
    posts = []
    page.on('response', lambda r: posts.append(r) if r.url == action and r.request.method == 'POST' else None)
    page.get_by_role('button', name='Send test', exact=True).click()
    status = page.locator('[data-test-email-status]')
    expect(status).to_contain_text('captured locally', timeout=15000)
    assert [r.json()['message'] for r in posts if r.status == 200 and 'message' in r.json()] == [status.inner_text()]
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['browser-test@example.invalid']


def test_cancel_session_recipient_preview_typing_and_actual_notifications(notifications, live_server, browser_page, mailoutbox):
    s, page = notifications, browser_page
    def prepare():
        items = [booked(s, 2), booked(s)]
        for item, name in zip(items, ['Alex Customer', 'Morgan Customer']):
            item.workshop_request.purchaser_name = name
            item.workshop_request.purchaser_email = name.split()[0].lower() + '@example.invalid'
            item.workshop_request.save()
        return [item.pk for item in items]
    ids = db_call(prepare)
    sign_in(page, live_server, s.user)
    page.set_viewport_size({'width': 768, 'height': 1024})
    page.goto(live_server.url + url(s, 'session_cancel', pk=s.session.pk))
    panel = page.locator('[data-notification-preview]')
    expect(panel).not_to_be_visible()
    expect(page.locator('.session-customer-list li')).to_have_count(2)
    page.locator('[name=resolution][value=without_refund]').check()
    page.locator('[name=email_customers]').check()
    page.get_by_role('button', name='Preview email', exact=True).click()
    recipient = page.locator('[data-preview-recipient]')
    recipient.select_option(str(ids[1]))
    preview = page.frame_locator('iframe[title="Booking email preview"]')
    expect(preview.locator('body')).to_contain_text('Hi Morgan,')
    recipient.select_option(str(ids[0]))
    expect(preview.locator('body')).to_contain_text('Hi Alex,')
    page.get_by_label('Template', exact=True).select_option('custom')
    message = page.locator('[name=customer_message]')
    message.fill('Please join our next session instead.')
    before = page.evaluate('scrollY')
    expect(preview.locator('body')).to_contain_text('Please join our next session instead.')
    expect(preview.locator('body')).not_to_contain_text('Participants')
    assert abs(page.evaluate('scrollY') - before) < 3
    expect(message).to_be_focused()
    page.locator('[name=reason]').fill('INTERNAL ONLY')
    expect(preview.locator('body')).not_to_contain_text('INTERNAL ONLY')
    page.get_by_role('button', name='Cancel session', exact=True).click()
    assert db_call(lambda: Reservation.objects.filter(pk__in=ids, state='canceled').count()) == 2
    assert db_call(lambda: messaging.process_batch(s.profile.pk)) == 2
    assert {email.to[0] for email in mailoutbox} == {'alex@example.invalid', 'morgan@example.invalid'}
    assert all('Please join our next session instead.' in email.body and 'INTERNAL ONLY' not in email.body for email in mailoutbox)
    assert db_call(lambda: BookingMessage.objects.filter(reservation_id__in=ids, notice_kind='canceled').count()) == 2


def test_customer_selection_form_updates_real_reservation(stock, live_server, browser_page):
    page = browser_page
    item, person = db_call(lambda: pending_booking(stock, mixed=True))
    path = reverse('scheduling:workshop_selections', args=[stock.school.slug, db_call(lambda: workshop_followup.token_for(item))])
    page.goto(live_server.url + path)
    page.locator('[name=selection-guest_name]').fill('Alex Browser')
    page.get_by_role('group', name='Designs', exact=True).get_by_role('button', name='Cat', exact=True).click()
    page.get_by_role('group', name='Colors', exact=True).get_by_role('button', name='Blue', exact=True).click()
    page.get_by_role('button', name='Save selection', exact=True).click()
    expect(page.get_by_text('All participants have chosen', exact=False)).to_be_visible()
    assert db_call(lambda: type(person).objects.get(pk=person.pk).name) == 'Alex Browser'
    assert not db_call(lambda: type(person).objects.get(pk=person.pk).selections_deferred)
    assert db_call(lambda: type(item.order).objects.get(pk=item.order.pk).total_cents) == item.order.total_cents


def test_branding_fields_update_preview_and_saved_preferences(stock, live_server, browser_page):
    page = browser_page
    db_call(lambda: activate(stock))
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'email_settings') + '?tab=branding')
    page.get_by_role('button', name='Blue', exact=True).click()
    frame = page.locator('iframe[title="Booking email preview"]')
    expect(frame).to_have_attribute('srcdoc', re.compile('#2563eb'))
    page.get_by_role('textbox', name='Business name', exact=True).fill('Browser Studio')
    page.get_by_role('textbox', name='Sign-off', exact=True).fill('See you at the studio')
    preview = page.frame_locator('iframe[title="Booking email preview"]')
    expect(preview.locator('body')).to_contain_text('Browser Studio')
    expect(preview.locator('body')).to_contain_text('See you at the studio')
    page.get_by_role('button', name='Save branding', exact=True).click()
    page.reload()
    expect(page.get_by_role('textbox', name='Business name', exact=True)).to_have_value('Browser Studio')
    saved = db_call(lambda: School.objects.get(pk=stock.school.pk))
    assert (saved.email_brand_color, saved.email_signoff) == ('#2563eb', 'See you at the studio')
    page.locator('[name=branded_booking_email]').uncheck()
    expect(page.locator('[name=branded_booking_email]')).to_be_enabled()
    page.reload()
    expect(page.locator('[name=branded_booking_email]')).not_to_be_checked()
    saved = db_call(lambda: School.objects.get(pk=stock.school.pk))
    assert not saved.use_email_branding and saved.email_brand_color == '#2563eb'
