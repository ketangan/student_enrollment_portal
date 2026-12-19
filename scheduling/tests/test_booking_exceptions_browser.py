"""Real staff exception workflows with persisted money, stock and access assertions."""
import os
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect

from core.payments.models import LedgerEntry, PaymentAttempt, Refund
from core.payments.service import record_offline, totals
from scheduling import messaging, party_notifications, workshop_selections, booking_update_notifications
from scheduling.message_models import BookingMessage
from scheduling.models import IncomingDelivery, StockAdjustment
from scheduling.tests.test_inventory import stock, url, reserve, confirm
from scheduling.tests.test_staff_workshops import intake, create
from scheduling.tests.test_booking_edits import target
from scheduling.tests.test_staff_booking_journeys_browser import record_cash
from scheduling.tests.test_review_import_choices import imported
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


def paid_family(s):
    item = create(s)
    record_offline(order=item.order, actor=s.user, key=uuid.uuid4(), kind='payment',
        amount_cents=13000, reference='Fixture paid family')
    return item


def edit_path(server, s, item):
    return server.url + url(s, 'staff_booking_edit', public_id=item.public_id)


def save_review(page):
    page.locator('[data-reservation-save]').click()
    expect(page.locator('[data-booking-review]')).to_be_visible()
    page.locator('[data-reservation-save]').click()
    expect(page.locator('[data-reservation-workspace]')).to_be_visible()


@pytest.mark.parametrize('width', [1440, 390])
def test_paid_move_and_participant_removal_keep_money_and_other_family(intake, live_server, browser_page, width):
    s, page = intake, browser_page
    def prepare():
        item = paid_family(s)
        for person in item.workshop_request.participants.all():
            item = workshop_selections.update(s.user, s.school.slug, item.public_id, person.pk,
                {'name': person.name, f'choice_{s.design.pk}': str(s.cat.pk), f'choice_{s.color.pk}': str(s.blue.pk)})
        other = create(s)
        destination = target(s, capacity=2)
        # Keep the destination on the displayed day so the UI selection is explicit.
        destination.starts_at = s.session.starts_at.replace(hour=12, minute=0, second=0, microsecond=0)
        destination.ends_at = destination.starts_at + timedelta(hours=1)
        destination.save()
        return item, other, destination, list(item.workshop_request.participants.values_list('pk', flat=True))
    item, other, destination, people = db_call(prepare)
    original_selections = db_call(lambda: item.workshop_request.participants.get(pk=people[1]).selections)
    original_recipe = item.snapshot['workshop_participant_materials'][str(people[1])]
    original_order = item.order_id
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, s.user)
    page.goto(edit_path(live_server, s, item))
    page.locator(f'[data-session-options] [value="{destination.pk}"]').check()
    page.locator('[name=quantity]').fill('1')
    page.locator(f'[name=remove][value="{people[0]}"]').check()
    page.locator('[name=notify_customer]').check()
    save_review(page)
    db_call(item.refresh_from_db)
    db_call(other.refresh_from_db)
    assert item.session_id == destination.pk and item.quantity == 1 and item.order_id == original_order
    assert other.session_id == s.session.pk and other.quantity == 2
    assert db_call(lambda: list(item.workshop_request.participants.values_list('pk', flat=True))) == people[1:]
    assert db_call(lambda: item.workshop_request.participants.get().selections) == original_selections
    assert item.snapshot['workshop_participant_materials'] == {str(people[1]): original_recipe}
    assert db_call(lambda: item.stock_allocations.get().quantity) == 1
    assert not db_call(lambda: other.stock_allocations.exists())
    assert db_call(lambda: totals(item.order)['net_cents']) == 13000
    assert db_call(lambda: totals(item.order)['total_cents']) == 6500
    assert not db_call(lambda: Refund.objects.exists())
    page.reload()
    expect(page.locator('[data-reservation-workspace]')).to_contain_text('65.00')
    assert db_call(lambda: item.order.entries.count()) == 1
    notice = db_call(lambda: BookingMessage.objects.get(reservation=item, notice_kind='booking_updated'))
    assert notice.recipient == 'phone@example.invalid'
    assert notice.notice_signature == db_call(lambda: booking_update_notifications.signature(item))
    assert not db_call(lambda: BookingMessage.objects.filter(reservation=other, notice_kind='booking_updated').exists())
    assert_fits(page)

@pytest.mark.parametrize('width,height', [(1366, 900), (390, 844), (768, 1024), (1024, 768)])
def test_void_cash_from_staff_record(intake, live_server, browser_page, width, height):
    s, page = intake, browser_page
    item = db_call(lambda: create(s))
    sign_in(page, live_server, s.user)
    page.set_viewport_size({'width': width, 'height': height})
    page.goto(live_server.url + url(s, 'reservation_detail', public_id=item.public_id))
    record_cash(page, '50')
    page.get_by_text('Correct a recorded payment', exact=True).click()
    page.get_by_role('link', name='Correct payment of $50.00', exact=True).click()
    page.get_by_text('Void recorded payment of $50.00', exact=True).click()
    form = page.locator('form').filter(has=page.locator('input[value=void_terminal]'))
    expect(form.get_by_label('Reason for correction (optional)')).to_have_value('')
    submit = form.get_by_role('button', name='Void payment')
    submit.click()
    expect(form.locator('[name=confirm]')).not_to_be_checked()
    assert db_call(lambda: totals(item.order)['net_cents']) == 5000
    form.locator('[name=confirm]').check()
    assert_fits(page)
    page.screenshot(path=Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser')) / f'void-{width}.png')
    submit.click()
    expect(page.get_by_text('Incorrect entry voided. No money was refunded.', exact=True)).to_be_visible()
    assert db_call(lambda: totals(item.order)['net_cents']) == 0
    assert db_call(lambda: item.order.entries.filter(kind='void').count()) == 1
    reversal = db_call(lambda: item.order.entries.select_related('reverses').get(kind='void'))
    assert reversal.actor_id == reversal.reverses.actor_id == s.user.pk
    assert reversal.reverses.kind == 'payment' and reversal.reverses.channel == 'cash'
    assert reversal.amount_cents == reversal.reverses.amount_cents == 5000
    page.reload()
    expect(page.get_by_role('link', name='Correct payment of $50.00')).to_have_count(0)
    assert db_call(lambda: item.order.entries.filter(reverses=reversal.reverses).count()) == 1
    assert not db_call(lambda: PaymentAttempt.objects.exists() or Refund.objects.exists())


def test_two_open_editors_reject_stale_changes_then_allow_fresh_retry(intake, live_server, browser_page):
    s, page = intake, browser_page
    item = db_call(lambda: paid_family(s))
    sign_in(page, live_server, s.user)
    path = edit_path(live_server, s, item)
    page.goto(path)
    page.locator('[name=quantity]').fill('3')
    page.locator('[data-reservation-save]').click()
    expect(page.locator('[data-booking-review]')).to_be_visible()
    other = page.context.new_page()
    try:
        other.goto(path)
        other.locator('[name=purchaser_name]').fill('Current family name')
        other.locator('[data-reservation-save]').click()
        expect(other.locator('[data-reservation-workspace]')).to_be_visible()
        page.locator('[data-reservation-save]').click()
        expect(page.locator('.errorlist')).to_contain_text('changed')
        db_call(item.refresh_from_db)
        assert item.quantity == 2 and item.snapshot['name'] == 'Current family name'
        assert db_call(lambda: totals(item.order)['total_cents']) == 13000
        page.goto(path)
        expect(page.locator('[name=purchaser_name]')).to_have_value('Current family name')
        page.locator('[name=quantity]').fill('3')
        save_review(page)
        db_call(item.refresh_from_db)
        assert item.quantity == 3 and item.snapshot['name'] == 'Current family name'
        assert db_call(lambda: totals(item.order)['net_cents']) == 13000
        assert db_call(lambda: totals(item.order)['outstanding_cents']) == 6500
    finally:
        other.close()


@pytest.mark.parametrize('browser_page,width,height', [
    (False, 1440, 900), (True, 390, 844), (True, 768, 1024), (True, 1024, 768),
], indirect=['browser_page'])
def test_cash_correction_extras_and_downloaded_receipt(intake, live_server, browser_page, width, height):
    s, page = intake, browser_page
    page.set_viewport_size({'width': width, 'height': height})
    item = db_call(lambda: create(s))
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + url(s, 'reservation_detail', public_id=item.public_id))
    record_cash(page, '50')
    original = db_call(lambda: item.order.entries.get(kind='payment'))
    page.locator('#payment-corrections summary').click()
    page.get_by_role('link', name='Correct payment of $50.00', exact=True).click()
    page.locator('[form=payment-correction-form][name=amount]').fill('40')
    page.get_by_role('button', name='Save payment correction', exact=True).click()
    expect(page.locator('#payment-correction-form')).to_have_count(0)
    db_call(original.refresh_from_db)
    assert original.amount_cents == 5000
    assert db_call(lambda: item.order.entries.filter(kind='void', reverses=original).count()) == 1
    assert db_call(lambda: totals(item.order)['net_cents']) == 4000
    record_cash(page, '100')
    page.reload()
    assert db_call(lambda: totals(item.order)['net_cents']) == 14000
    assert db_call(lambda: totals(item.order)['total_cents']) == 14000
    assert not db_call(lambda: PaymentAttempt.objects.exists() or Refund.objects.exists())
    receipt = page.get_by_role('link', name='Receipt', exact=True).get_attribute('href')
    page.goto(live_server.url + receipt)
    expect(page.locator('.document-totals')).to_contain_text('$140.00')
    expect(page.locator('.document-totals')).to_contain_text('Additional purchases')
    history = page.get_by_role('table', name='Payment history')
    expect(history).to_contain_text('$40.00')
    expect(history).to_contain_text('$100.00')
    expect(history).not_to_contain_text('$50.00')
    expect(history.get_by_role('columnheader')).to_have_text(['Date', 'Transaction', 'Method', 'Amount'])

    def check_history_alignment():
        assert history.evaluate("""table => {
            const totals = document.querySelector('.document-totals').getBoundingClientRect();
            return [...table.rows].every(row => {
                const first = row.cells[0], last = row.cells[3];
                const left = first.getBoundingClientRect().left + parseFloat(getComputedStyle(first).paddingLeft);
                const right = last.getBoundingClientRect().right - parseFloat(getComputedStyle(last).paddingRight);
                return Math.abs(left - totals.left) < 1 && Math.abs(right - totals.right) < 1
                    && getComputedStyle(last).textAlign === 'right'
                    && [...row.cells].every(cell => cell.scrollWidth <= cell.clientWidth);
            });
        }""")

    check_history_alignment()
    page.evaluate('window.print = () => { window.printRequested = true; }')
    page.get_by_role('button', name='Print', exact=True).click()
    assert page.evaluate('window.printRequested')
    page.emulate_media(media='print')
    expect(page.locator('.document-actions')).to_be_hidden()
    expect(history).to_be_visible()
    check_history_alignment()
    expect(page.locator('.document-totals')).to_contain_text('$140.00')
    page.emulate_media(media='screen')
    with page.expect_download() as pending:
        page.get_by_role('link', name='Download PDF').click()
    download = pending.value
    assert download.failure() is None and download.suggested_filename.endswith('.pdf')
    saved = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser')) / f'cash-corrected-receipt-{width}.pdf'
    saved.parent.mkdir(parents=True, exist_ok=True)
    download.save_as(str(saved))
    assert saved.read_bytes().startswith(b'%PDF')
    assert_fits(page)
    page.get_by_role('link', name='Back to reservation').click()
    expect(page.locator('[data-reservation-workspace]')).to_be_visible()


@pytest.mark.parametrize('viewport', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
@pytest.mark.parametrize('production_import', [False, True])
def test_imported_booking_choices_and_edits_keep_outbound_actions_disabled(stock, live_server, browser_page, settings, mailoutbox, viewport, production_import):
    s, page = stock, browser_page
    def prepare():
        item = imported(s, settings)
        if production_import:
            settings.PORTAL_DEPLOYMENT_ENV = 'shared'
            item.order.review_only = True
            item.order.import_source = 'wix'
            item.order.import_reference = 'synthetic-browser-booking'
            item.order.environment = 'live'
            item.order.save()
            s.school.is_demo = False
            s.school.save()
            item.workshop_request.purchaser_email = 'synthetic-customer@example.com'
            item.workshop_request.save()
        settings.DEBUG = True
        settings.BOOKINGS_MESSAGE_PREVIEW = True
        settings.EMAIL_BACKEND = messaging.LOCAL_BACKEND
        s.profile.message_preview_enabled = True
        s.profile.notification_preferences.update(party_confirmation=True, party_reminder=True)
        s.profile.notification_preferences.update(workshop_confirmation=True)
        s.profile.notification_preferences.update(party_appointment_reminder=True, workshop_appointment_reminder=True)
        s.profile.save()
        return item
    item = db_call(prepare)
    person = db_call(lambda: item.workshop_request.participants.first())
    page.set_viewport_size({'width': viewport[0], 'height': viewport[1]})
    sign_in(page, live_server, s.user)
    detail = live_server.url + url(s, 'reservation_detail', public_id=item.public_id)
    page.goto(detail)
    expect(page.get_by_text('Payment amounts unavailable', exact=False).first).to_be_visible()
    expect(page.locator('[data-payment-dialog]')).to_have_count(0)
    expect(page.locator('[data-email-open]')).to_have_count(0)
    page.get_by_role('link', name='Edit selections for ' + person.name, exact=True).click()
    page.locator(f'[name=choice_{s.design.pk}]').select_option(str(s.cat.pk))
    page.locator(f'[name=choice_{s.color.pk}]').select_option(str(s.blue.pk))
    page.get_by_role('button', name='Save selections for ' + person.name, exact=True).click()
    page.reload()
    db_call(person.refresh_from_db)
    assert not person.selections_deferred
    page.goto(edit_path(live_server, s, item))
    page.locator('[name=purchaser_name]').fill('Updated imported family')
    page.locator('[data-reservation-save]').click()
    expect(page.locator('[data-reservation-workspace]')).to_be_visible()
    db_call(item.refresh_from_db)
    assert item.snapshot['name'] == 'Updated imported family'
    assert db_call(lambda: item.order.import_restricted) and db_call(lambda: item.order.total_cents) == 0
    assert db_call(lambda: item.order.review_only)
    assert bool(db_call(lambda: item.order.import_source)) is production_import
    db_call(lambda: party_notifications.capture_for_reservation(item.pk))
    db_call(lambda: messaging.process_batch(s.profile.pk))
    assert not db_call(lambda: BookingMessage.objects.exists() or PaymentAttempt.objects.exists() or LedgerEntry.objects.exists())
    assert not mailoutbox
    assert_fits(page)


def test_partial_delivery_blocks_completion_until_remaining_stock_arrives(stock, live_server, browser_page):
    from scheduling.inventory import StockForecast
    s, page = stock, browser_page
    def prepare():
        s.level.on_hand = 0
        s.level.save()
        delivery = IncomingDelivery.objects.create(level=s.level, quantity=2,
            arrives_on=StockForecast.today(s.level))
        item = reserve(s, 2)
        confirm(s, item)
        return item, delivery
    item, delivery = db_call(prepare)
    sign_in(page, live_server, s.user)
    stock_path = live_server.url + url(s, 'inventory_stock', pk=s.level.pk)
    page.goto(stock_path)
    page.get_by_role('link', name='Partial receipt', exact=True).click()
    dialog = page.locator('dialog[data-setup-dialog]')
    dialog.locator('[name=amount]').fill('1')
    dialog.get_by_role('button', name='Record received stock').click()
    db_call(delivery.refresh_from_db)
    db_call(s.level.refresh_from_db)
    assert delivery.received == 1 and s.level.on_hand == 1
    detail = live_server.url + url(s, 'reservation_detail', public_id=item.public_id)
    page.goto(detail)
    page.locator('.reservation-action-menu summary').click()
    page.get_by_role('link', name='Mark workshop completed', exact=True).first.click()
    page.get_by_role('button', name='Workshop completed', exact=True).click()
    expect(page.get_by_text('Blue cat fabric panels no longer has enough stock at West studio.', exact=True)).to_be_visible()
    db_call(item.refresh_from_db)
    assert item.state == 'confirmed'
    assert not db_call(lambda: StockAdjustment.objects.filter(level=s.level, delta__lt=0).exists())
    page.goto(stock_path)
    page.get_by_role('button', name='Mark received', exact=True).click()
    db_call(delivery.refresh_from_db)
    db_call(s.level.refresh_from_db)
    assert delivery.received == 2 and s.level.on_hand == 2
    page.goto(detail)
    page.locator('.reservation-action-menu summary').click()
    page.get_by_role('link', name='Mark workshop completed', exact=True).first.click()
    page.get_by_role('button', name='Workshop completed', exact=True).click()
    page.reload()
    db_call(item.refresh_from_db)
    db_call(s.level.refresh_from_db)
    assert item.state == 'completed' and s.level.on_hand == 0
    assert db_call(lambda: StockAdjustment.objects.filter(level=s.level, delta=-2).count()) == 1
    assert_fits(page)
