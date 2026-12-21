"""Customer follow-up, studio fulfilment and location-aware staff journeys."""
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone
from playwright.sync_api import expect

from core.payments import refunds
from core.payments.service import totals
from scheduling import appointment_reminders, financial_notifications, guest_lists, messaging, party_notifications, reservations
from scheduling.inventory import reserved
from scheduling.tests.test_booking_refunds import approve, result
from scheduling.tests.test_checkout import online, prepare
from scheduling.tests.test_reservations import party_request
from scheduling.tests.test_square_payments import pay, post_event, square_account
from scheduling.message_models import BookingMessage
from scheduling.models import Location, Offering, Room, SchedulingMembership, Session, StockAdjustment
from scheduling.tests.test_inventory import stock, request as workshop_request, confirm, url
from scheduling.tests.test_session_changes import notifications
from scheduling.tests.test_studio_preparation import query
from scheduling.tests.test_workshop_selections import pending_booking
from scheduling.tests.test_guest_lists import booking
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


def deferred_family(s):
    source = workshop_request(s, 2)
    source.participants.update(selections=[], selections_deferred=True)
    for person, name in zip(source.participants.order_by('position'), ['Alex', 'Morgan']):
        person.name = name
        person.save()
    item = reservations.create_reservation(s.user, s.school.slug, 'workshop', source.public_id,
        total_cents=13000, deposit_cents=0)
    confirm(s, item)
    item.refresh_from_db()
    return item


@pytest.mark.parametrize('finish,width', [(False, 1440), (True, 390)])
def test_email_link_partial_choices_reload_and_reminder_refresh(
        notifications, live_server, browser_page, mailoutbox, monkeypatch, finish, width):
    s, page = notifications, browser_page
    item = db_call(lambda: deferred_family(s))
    db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['p@example.invalid']
    link = re.search(r'https?://[^\s<>]+/workshop-selections/[^\s<>]+', mailoutbox[0].body).group(0)
    assert urlsplit(link).netloc == urlsplit(live_server.url).netloc
    mailoutbox.clear()
    def enable_reminder():
        s.profile.notification_preferences.update(party_appointment_reminder=True, workshop_appointment_reminder=True)
        s.profile.save()
    db_call(enable_reminder)
    due = item.starts_at - timedelta(hours=24)
    monkeypatch.setattr(timezone, 'now', lambda: due)
    db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    notice = db_call(lambda: BookingMessage.objects.get(reservation=item, notice_kind=appointment_reminders.KIND))
    assert appointment_reminders.SELECTION_PROMPT in notice.email_layout['paragraphs']
    page.set_viewport_size({'width': width, 'height': 844})
    page.goto(link)
    page.get_by_role('button', name='Cat', exact=True).click()
    page.get_by_role('button', name='Blue', exact=True).click()
    page.get_by_role('button', name='Save selection', exact=True).click()
    page.reload()
    assert db_call(lambda: item.workshop_request.participants.filter(selections_deferred=True).count()) == 1
    expect(page.get_by_role('navigation', name='Participants')).to_contain_text('Alex')
    # Returning to the original emailed link must resume the unfinished person.
    page.goto(link)
    expect(page.get_by_role('heading', name='Morgan', exact=True)).to_be_visible()
    if finish:
        page.get_by_role('button', name='Cat', exact=True).click()
        page.get_by_role('button', name='Blue', exact=True).click()
        page.get_by_role('button', name='Save selection', exact=True).click()
        page.reload()
        expect(page.get_by_text('All participants have chosen their designs.', exact=False)).to_be_visible()
    db_call(lambda: messaging.process_batch(s.profile.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['p@example.invalid']
    assert (appointment_reminders.SELECTION_PROMPT in mailoutbox[0].body) is not finish
    assert ('/workshop-selections/' in mailoutbox[0].body) is not finish
    assert db_call(lambda: item.order.total_cents) == 13000
    assert db_call(lambda: item.order.entries.count()) == 1
    assert db_call(lambda: item.stock_allocations.get().quantity) == (2 if finish else 1)
    assert_fits(page)


def test_customer_already_open_form_rejects_save_after_cutoff(notifications, live_server, browser_page, monkeypatch):
    from scheduling.workshop_followup import token_for
    s, page = notifications, browser_page
    item = db_call(lambda: deferred_family(s))
    link = live_server.url + url(s, 'workshop_selections', token=db_call(lambda: token_for(item)))
    page.goto(link)
    page.get_by_role('button', name='Cat', exact=True).click()
    page.get_by_role('button', name='Blue', exact=True).click()
    monkeypatch.setattr(timezone, 'now', lambda: item.starts_at + timedelta(seconds=1))
    page.get_by_role('button', name='Save selection', exact=True).click()
    expect(page.get_by_text('Online selections are closed. Please speak with the studio.', exact=True).first).to_be_visible()
    assert db_call(lambda: item.workshop_request.participants.filter(selections_deferred=True).count()) == 2
    assert not db_call(lambda: item.stock_allocations.exists())
    page.reload()
    expect(page.get_by_role('button', name='Save selection')).to_have_count(0)


@pytest.mark.parametrize('width,height', [(390, 844), (768, 1024), (1024, 768), (1280, 900)])
def test_monthly_prep_preview_and_print_fit(stock, live_server, browser_page, width, height):
    page = browser_page
    item, _ = db_call(lambda: pending_booking(stock, mixed=True))
    params = db_call(lambda: query(item, period='month', print='1'))
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'studio_preparation') + '?' + urlencode(params))
    report = page.get_by_role('region', name='Monthly bookings').first
    expect(report.locator('tbody tr').first).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    assert report.get_by_text('People', exact=True).evaluate(
        """th => {
            const range = document.createRange();
            range.selectNodeContents(th);
            return range.getClientRects().length === 1;
        }""")
    report.evaluate('region => region.scrollLeft = region.scrollWidth')
    expect(report.get_by_role('columnheader', name='Prep', exact=True)).to_be_in_viewport(ratio=0.95)
    page.emulate_media(media='print')
    expect(page.locator('#print-report')).to_be_hidden()
    assert report.evaluate('region => region.scrollWidth <= region.clientWidth + 1')


@pytest.mark.parametrize('width,height', [(1280, 900), (768, 1024), (1024, 768), (390, 844)])
@pytest.mark.parametrize('script_loaded', [True, False])
def test_studio_prep_choices_note_print_and_completion(stock, live_server, browser_page, width, height, script_loaded):
    s, page = stock, browser_page
    item, person = db_call(lambda: pending_booking(s, mixed=True))
    path = live_server.url + url(s, 'studio_preparation') + '?' + urlencode(db_call(lambda: query(item)))
    page.set_viewport_size({'width': width, 'height': height})
    if not script_loaded:
        page.route('**/studio-preparation.js*', lambda route: route.abort())
    sign_in(page, live_server, s.user)
    page.goto(path)
    row = page.locator(f'#prep-{item.pk}-{person.pk}')
    expect(row.get_by_role('checkbox')).to_be_disabled()
    row.get_by_role('link', name='Edit Child', exact=True).click()
    row.locator('[name=name]').fill('Morgan Prepared')
    row.locator(f'[name=choice_{s.design.pk}]').select_option(str(s.cat.pk))
    row.locator(f'[name=choice_{s.color.pk}]').select_option(str(s.blue.pk))
    row.get_by_role('button', name='Save participant', exact=True).click()
    expect(row).to_contain_text('Morgan Prepared')
    booking = page.locator(f'#booking-{item.pk}')
    booking.get_by_role('link', name='Add note', exact=True).click()
    booking.locator('textarea').fill('Use the window table for this family.')
    booking.get_by_role('button', name='Save note', exact=True).click()
    expect(booking.locator('.prep-note')).to_contain_text('Use the window table for this family.')
    page.reload()
    expect(booking).to_contain_text('Use the window table for this family.')
    booking.get_by_role('link', name='Edit internal note', exact=True).click()
    expect(booking.locator('textarea')).to_have_value('Use the window table for this family.')
    booking.locator('textarea').fill('Use the window table for this family. Bring extra chairs.')
    booking.get_by_role('button', name='Save note', exact=True).click()
    expect(booking.locator('.prep-note')).to_contain_text('Bring extra chairs.')
    page.reload()
    expect(booking.locator('.prep-note')).to_have_count(1)
    expect(booking.locator('.prep-note')).to_contain_text('Bring extra chairs.')
    for index in range(2):
        booking.get_by_role('checkbox').nth(index).click()
        expect(booking.get_by_role('checkbox').nth(index)).to_have_attribute('aria-checked', 'true')
    db_call(item.refresh_from_db)
    assert item.prepared_at is not None
    assert db_call(lambda: type(s.level).objects.get(pk=s.level.pk).on_hand) == 5
    assert db_call(lambda: item.stock_allocations.get().quantity) == 2
    if script_loaded:
        toggle = page.get_by_role('switch', name='Hide prepared').first
        toggle.check()
        expect(booking).to_be_hidden()
        assert 'hide_prepared=1' in page.locator('.prep-print').get_attribute('href')
        toggle.uncheck()
        expect(booking).to_be_visible()
        assert 'hide_prepared' not in page.locator('.prep-print').get_attribute('href')
    with page.expect_popup() as printed:
        page.get_by_role('link', name='Print selected week', exact=True).click()
    print_page = printed.value
    print_page.emulate_media(media='print')
    expect(print_page.locator('#print-report')).to_be_hidden()
    expect(print_page.get_by_text('Bring extra chairs.', exact=False)).to_be_visible()
    expect(print_page.locator('th[scope=row]').filter(has_text='Morgan Prepared')).to_be_visible()
    expect(print_page.get_by_text('Use the window table for this family.', exact=False)).to_be_visible()
    output = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    print_page.screenshot(path=str(output / f'prep-print-{width}.png'), full_page=True)
    assert print_page.pdf(path=str(output / f'prep-print-{width}.pdf')).startswith(b'%PDF')
    print_page.close()
    booking.locator('.prep-booking-title a').click()
    page.get_by_role('link', name='Mark workshop completed', exact=True).first.click()
    page.get_by_role('button', name='Workshop completed', exact=True).click()
    page.reload()
    db_call(item.refresh_from_db)
    assert item.state == 'completed'
    assert db_call(lambda: type(s.level).objects.get(pk=s.level.pk).on_hand) == 3
    assert db_call(lambda: StockAdjustment.objects.filter(level=s.level, delta=-2).count()) == 1
    assert db_call(lambda: item.order.entries.count()) == 1
    page.goto(path)
    expect(page.locator(f'#booking-{item.pk}')).to_have_count(0)
    page.get_by_role('link', name='Show completed bookings').click()
    expect(page.locator('.prep-completed')).to_contain_text('Parent')
    assert_fits(page)


@pytest.mark.parametrize('width', [1440, 390])
def test_party_email_link_save_progress_and_resume(notifications, booking, live_server, browser_page, mailoutbox, width):
    s, item, page = notifications, booking, browser_page
    def capture():
        s.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
        s.profile.save()
        party_notifications.capture_for_reservation(item.pk)
        messaging.process_batch(s.profile.pk)
    db_call(capture)
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['host@example.invalid']
    page.set_viewport_size({'width': width, 'height': 900})
    complete_guest_list(s, item, page, live_server, mailoutbox[0])
    assert db_call(lambda: item.order.entries.count()) == 0


def complete_guest_list(s, item, page, live_server, confirmation):
    # Follow the actual delivered token rather than generating another timestamped link.
    link = next(value for value in re.findall(r'https?://[^\s<>]+', confirmation.body)
                if '/guests/' in urlsplit(value).path)
    assert urlsplit(link).netloc == urlsplit(live_server.url).netloc
    token = urlsplit(link).path.rstrip('/').rsplit('/', 1)[-1]
    assert db_call(lambda: guest_lists.resolve(s.school.slug, token).pk) == item.pk
    page.goto(link)
    first = page.locator('.guest-row').first
    first.locator('[name$="-guest_name"]').fill('Alex Party')
    first.get_by_role('button', name='Cat', exact=True).click()
    first.get_by_role('button', name='Blue', exact=True).click()
    page.get_by_role('button', name='Save progress', exact=True).click()
    expect(page.get_by_role('status')).to_contain_text('1 of 2 guests saved')
    page.reload()
    expect(first.locator('[name$="-guest_name"]')).to_have_value('Alex Party')
    db_call(item.refresh_from_db)
    assert db_call(lambda: item.stock_allocations.get().quantity) == 1
    assert db_call(lambda: len(guest_lists.saved_rows(item))) == 1
    page.goto(link)
    page.get_by_role('button', name='Add next', exact=True).click()
    second = page.locator('.guest-row').nth(1)
    second.locator('[name$="-guest_name"]').fill('Morgan Party')
    second.get_by_role('button', name='Cat', exact=True).click()
    second.get_by_role('button', name='Blue', exact=True).click()
    page.get_by_role('button', name='Submit guest list', exact=True).click()
    expect(page.get_by_role('status')).to_contain_text('Guest list submitted')
    page.reload()
    db_call(item.refresh_from_db)
    assert not item.snapshot['guest_selections_pending']
    assert db_call(lambda: [row['guest_name'] for row in guest_lists.saved_rows(item)]) == ['Alex Party', 'Morgan Party']
    assert db_call(lambda: item.stock_allocations.get().quantity) == 2
    assert db_call(lambda: item.order.total_cents) == 10000
    assert_fits(page)


@pytest.fixture
def inventory(notifications):
    # Use the same materials, school and room for the Square and party fixtures.
    s = notifications
    return s.profile, s.offering, s.room, s.session


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_party_deposit_to_refund(inventory, notifications, square_account, live_server, browser_page,
                                 mailoutbox, settings, monkeypatch, width, height):
    """Keep the guest and staff browser views on the same simulated payment ledger."""
    s, page = notifications, browser_page
    page.set_viewport_size({'width': width, 'height': height})

    def deposit():
        s.profile.notification_preferences.update(party_confirmation=True, payment_received=True, refund_completed=True)
        s.profile.payment_confirmations_since = s.profile.refund_confirmations_since = timezone.now()
        s.profile.demo_notifications_since = timezone.now()
        s.profile.save()
        source = party_request(inventory, size=2)
        source.organizer_email = 'host@example.invalid'
        source.proposed_total, source.proposed_deposit = 100, 25
        source.save()
        item = online(s, source)
        attempt = prepare(item)
        assert attempt.amount_cents == 2500 and attempt.account_id == square_account.pk
        pay(attempt, monkeypatch)
        for event in ('deposit', 'deposit', 'same-payment'):
            assert post_event(s.client, settings, attempt, event_id=event).status_code == 200
            party_notifications.capture_for_reservation(item.pk)
            financial_notifications.capture_due(s.profile)
            messaging.process_batch(s.profile.pk)
        item.refresh_from_db()
        assert item.state == 'confirmed' and item.order.entries.count() == 1
        assert totals(item.order)['outstanding_cents'] == 7500
        return item, attempt

    def pause():
        east = Location.objects.create(profile=s.profile, name='East studio')
        user = get_user_model().objects.create_user('east-only')
        member = SchedulingMembership.objects.create(profile=s.profile, user=user, role='scheduler', all_locations=False)
        member.locations.add(east)
        assert s.profile.native_reservations_enabled
        s.profile.native_reservations_enabled = False
        s.profile.save(update_fields=['native_reservations_enabled'])
        source = party_request(inventory, start=s.start + timedelta(days=2))
        with pytest.raises(ValidationError, match='Native reservations are not enabled'):
            online(s, source)
        return user

    def cancel_and_refund():
        assert reserved(s.level) == 2
        canceled = reservations.cancel_reservation(s.user, s.school.slug, item.public_id)
        assert canceled.state == 'canceled' and reserved(s.level) == 0
        refund = approve(canceled, attempt, s, amount=2500)
        for _ in range(2):
            refunds.apply_snapshot(refund, result(refund))
            financial_notifications.capture_due(s.profile)
            messaging.process_batch(s.profile.pk)
        assert totals(canceled.order)['net_cents'] == 0 and canceled.order.entries.count() == 2
        s.level.refresh_from_db()
        assert s.level.on_hand == 5
        s.profile.native_reservations_enabled = True
        s.profile.save(update_fields=['native_reservations_enabled'])
        s.profile.refresh_from_db()
        assert s.profile.native_reservations_enabled
        party_notifications.capture_for_reservation(item.pk)
        financial_notifications.capture_due(s.profile)
        assert messaging.process_batch(s.profile.pk) == 0

    def customer_mail():
        for message in mailoutbox:
            if message.to == settings.PAYMENT_ALERT_RECIPIENTS:
                assert '[Pontora payments]' in message.subject
            else:
                assert message.recipients() == ['host@example.invalid']
        return [m for m in mailoutbox if m.to == ['host@example.invalid']]

    item, attempt = db_call(deposit)
    confirmation, = customer_mail()
    restricted = db_call(pause)
    complete_guest_list(s, item, page, live_server, confirmation)
    detail = live_server.url + url(s, 'reservation_detail', public_id=item.public_id)
    sign_in(page, live_server, restricted)
    assert page.goto(detail).status == 404
    sign_in(page, live_server, s.user)
    assert page.goto(detail).status == 200
    expect(page.locator('.payment-balance')).to_contain_text('$25.00 of $100.00 received')
    db_call(cancel_and_refund)
    assert page.reload().status == 200
    expect(page.locator('.payment-heading')).to_contain_text('Canceled')
    expect(page.locator('.payment-balance')).to_contain_text('$0.00 of $100.00 received')
    expect(page.locator('.payment-balance-value')).to_have_text('Not due')
    original, receipt = customer_mail()
    assert original is confirmation and 'Amount refunded: USD 25.00' in receipt.body
    assert db_call(lambda: list(BookingMessage.objects.filter(reservation=item).order_by('pk')
                                .values_list('notice_kind', flat=True))) == ['confirmation', 'refund_completed']


@pytest.mark.parametrize('month,width', [(1, 1440), (7, 390)])
def test_location_switch_keeps_calendar_editor_and_email_local_time(
        notifications, live_server, browser_page, mailoutbox, monkeypatch, month, width):
    s, page = notifications, browser_page
    zones = [('West', 'America/Los_Angeles'), ('Central', 'America/Chicago'), ('East', 'America/New_York')]
    def prepare():
        s.session.is_published = False
        s.session.save()
        items = []
        for name, zone in zones:
            location = Location.objects.create(profile=s.profile, name=name, timezone_name=zone)
            room = Room.objects.create(location=location, name=name + ' room', capacity=8)
            offering = Offering.objects.create(location=location, name=name + ' workshop', is_published=True)
            start = datetime(timezone.now().year + 1, month, 15, 10, tzinfo=ZoneInfo(zone))
            session = Session.objects.create(offering=offering, room=room, starts_at=start,
                ends_at=start + timedelta(hours=1), capacity=8, is_published=True)
            original = s.session
            s.session = session
            source = workshop_request(s)
            s.session = original
            source.session_snapshot = {'workshop': offering.name, 'timezone': zone}
            source.purchaser_name = name + ' family'
            source.purchaser_email = name.lower() + '@example.invalid'
            source.participants.update(selections=[])
            source.save()
            item = reservations.create_reservation(s.user, s.school.slug, 'workshop', source.public_id,
                total_cents=100, deposit_cents=0)
            confirm(s, item)
            items.append((location, session, item))
        user = get_user_model().objects.create_user('west-scheduler')
        member = SchedulingMembership.objects.create(profile=s.profile, user=user, role='scheduler', all_locations=False)
        member.locations.add(items[0][0])
        return items, user
    items, restricted = db_call(prepare)
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, s.user)
    day = items[0][1].starts_at.date().isoformat()
    calendar = live_server.url + url(s, 'workspace') + '?view=calendar&date=' + day
    for location, session, item in items:
        page.goto(calendar)
        with page.expect_navigation():
            page.get_by_label('Location', exact=True).select_option(str(location.pk))
        page.reload()
        expect(page.get_by_label('Location', exact=True)).to_have_value(str(location.pk))
        expect(page.locator('.ec-event')).to_have_count(1)
        page.locator('.ec-event').click()
        expect(page.locator('#calendar-detail')).to_contain_text(location.name + ' family')
        expect(page.locator('#calendar-detail')).to_contain_text(re.compile(r'10(?::00)?'))
        page.goto(live_server.url + url(s, 'session_edit', pk=session.pk))
        expect(page.locator('[name=starts_at]')).to_have_value(day + 'T10:00')
        db_call(lambda: party_notifications.capture_for_reservation(item.pk))
        db_call(lambda: messaging.process_batch(s.profile.pk))
        email = mailoutbox[-1]
        assert email.to == [location.name.lower() + '@example.invalid']
        assert '10:00 AM ' + session.starts_at.tzname() in email.body
    assert len(mailoutbox) == 3
    def enable():
        s.profile.notification_preferences.update(party_appointment_reminder=True, workshop_appointment_reminder=True)
        s.profile.save()
    db_call(enable)
    mailoutbox.clear()
    for location, session, item in items:
        with monkeypatch.context() as clock:
            clock.setattr(timezone, 'now', lambda: session.starts_at - timedelta(hours=24))
            db_call(lambda: party_notifications.capture_for_reservation(item.pk))
            db_call(lambda: messaging.process_batch(s.profile.pk))
        assert '10:00 AM ' + session.starts_at.tzname() in mailoutbox[-1].body
        assert mailoutbox[-1].to == [location.name.lower() + '@example.invalid']
    assert len(mailoutbox) == 3
    sign_in(page, live_server, restricted)
    page.goto(calendar)
    options = page.get_by_label('Location', exact=True).locator('option').all_text_contents()
    assert 'Central' not in options and 'East' not in options
    expect(page.locator('.ec-event')).to_have_count(1)
    forbidden = items[-1][2]
    response = page.goto(live_server.url + url(s, 'reservation_detail', public_id=forbidden.public_id))
    assert response.status == 404
    assert 'East family' not in page.locator('body').inner_text()
    page.goto(calendar)
    expect(page.locator('.ec-event')).to_have_count(1)
    page.locator('.ec-event').scroll_into_view_if_needed()
    expect(page.locator('.ec-event')).to_be_visible()
    assert_fits(page)
