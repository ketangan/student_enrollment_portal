"""Terminal recovery and partial refunds through staff controls; provider IO is simulated."""
import os
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.payments import square
from core.payments.models import PaymentAttempt, Refund
from core.payments.service import totals
from scheduling.tests.test_terminal_collection import item, terminal, sandbox_terminal, inventory, square_account
from scheduling.tests.test_square_terminal import result_for, payment
from scheduling.tests.test_booking_refunds import result
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.mark.parametrize('scenario', ['pending', 'lost-response', 'cancel'])
@pytest.mark.parametrize('width,height,browser_page', [
    (1440, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=['browser_page'])
def test_terminal_recovery_then_partial_refund_keeps_one_payment(
        item, terminal, booking_member, live_server, browser_page, monkeypatch, scenario, width, height):
    page = browser_page
    state, creates = {'status': 'PENDING'}, []
    def provider(method, path, payload=None):
        attempt = PaymentAttempt.objects.select_related('account', 'order').filter(order=item.order).latest('pk')
        if path == '/terminals/checkouts':
            creates.append(payload['idempotency_key'])
            if scenario == 'lost-response':
                raise ValidationError('Response was lost')
        if path.startswith('/payments/'):
            return {'payment': payment(attempt)}
        value = result_for(attempt, state['status'])
        return {'checkouts': [value]} if path.endswith('/search') else {'checkout': value}
    monkeypatch.setattr(square, 'request', provider)
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, booking_member.user)
    detail = live_server.url + reverse('scheduling:reservation_detail', kwargs={
        'school_slug': booking_member.profile.school.slug, 'public_id': item.public_id})
    page.goto(detail)
    page.locator('[data-payment-dialog="terminal-collection-dialog"]').click()
    dialog = page.locator('#terminal-collection-dialog')
    dialog.locator('[name=amount]').fill('100')
    dialog.get_by_role('button', name='Collect payment', exact=True).click()
    if scenario == 'lost-response':
        expect(dialog).to_contain_text('Response was lost')
        page.reload()
    expect(page.locator('[data-terminal-poll]')).to_be_visible()
    assert db_call(lambda: item.order.entries.count()) == 0
    attempt = db_call(lambda: item.order.attempts.get())
    assert len(creates) == 1 and attempt.state == 'unknown'
    if scenario == 'cancel':
        state['status'] = 'CANCELED'
        db_call(lambda: PaymentAttempt.objects.filter(pk=attempt.pk).update(checked_at=timezone.now()-timedelta(minutes=10)))
        with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/terminal/')) as canceled:
            page.get_by_role('button', name='Cancel payment', exact=True).click()
        assert canceled.value.json()['state'] == 'expired'
        expect(page.locator('[data-terminal-poll]')).to_have_count(0)
        db_call(attempt.refresh_from_db)
        assert attempt.state == 'expired' and db_call(lambda: item.order.entries.count()) == 0
        state['status'] = 'PENDING'
        page.locator('[data-payment-dialog="terminal-collection-dialog"]').click()
        dialog.locator('[name=amount]').fill('100')
        dialog.get_by_role('button', name='Collect payment', exact=True).click()
        expect(page.locator('[data-terminal-poll]')).to_be_visible()
        attempt = db_call(lambda: item.order.attempts.exclude(pk=attempt.pk).get())
        assert len(set(creates)) == 2
    # A refresh resolves the existing checkout, never creates another charge.
    state['status'] = 'COMPLETED'
    db_call(lambda: PaymentAttempt.objects.filter(pk=attempt.pk).update(checked_at=timezone.now()-timedelta(minutes=10)))
    with page.expect_response(lambda response: response.request.method == 'POST' and response.url.endswith('/terminal/')) as refreshed:
        page.get_by_role('button', name='Refresh status', exact=True).click()
    assert refreshed.value.json()['state'] == 'paid'
    expect(page.locator('[data-terminal-poll]')).to_have_count(0)
    page.reload()
    assert len(creates) == (2 if scenario == 'cancel' else 1)
    assert db_call(lambda: item.order.entries.count()) == 1
    assert db_call(lambda: totals(item.order)['net_cents']) == 10000
    refunds = []
    def refund_provider(refund):
        refunds.append(refund.pk)
        return result(refund)
    monkeypatch.setattr(square, 'create_order_refund', refund_provider)
    page.locator('[data-payment-dialog="booking-refund-dialog"]').click()
    refund_dialog = page.locator('#booking-refund-dialog')
    refund_dialog.locator('[name=refund-amount]').fill('20')
    refund_dialog.locator('[name=refund-description]').fill('One participant could not attend')
    refund_dialog.get_by_role('button', name='Refund', exact=True).click()
    expect(refund_dialog).not_to_be_visible()
    page.reload()
    assert len(refunds) == 1 and db_call(lambda: Refund.objects.count()) == 1
    assert db_call(lambda: item.order.entries.filter(kind='payment').count()) == 1
    assert db_call(lambda: item.order.entries.filter(kind='refund').count()) == 1
    amounts = db_call(lambda: totals(item.order))
    assert amounts['net_cents'] == amounts['total_cents'] == 8000
    assert amounts['outstanding_cents'] == 0
    db_call(item.refresh_from_db)
    assert item.state == 'confirmed'
    expect(page.locator('.payment-history-entry').filter(has_text='One participant could not attend')).to_be_visible()
    assert_fits(page)
