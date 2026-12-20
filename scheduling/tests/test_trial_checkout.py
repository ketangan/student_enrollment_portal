from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from core.models import Lead
from core.payments import checkout
from core.payments.models import PaymentAccount, PaymentAttempt, LedgerEntry
from core.services import billing_stripe
from scheduling import appointments as ap, trial_intake as intake, trial_checkout as payment, lessons
from scheduling.appointment_models import LessonBooking, TrialIntake
from scheduling.lesson_models import LessonOccurrence, LessonClosure
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer, prepare, CONTACT
from scheduling.tests.test_checkout import session_for, event_for, post_event

pytestmark = pytest.mark.django_db


@pytest.fixture
def trial(music, offer, settings, monkeypatch):
    settings.PORTAL_DEPLOYMENT_ENV = 'shared'
    settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = 'sk_test_controlled_test'
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = 'acct_controlled_test'
    settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = 'pmc_controlled_test'
    settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = 'whsec_controlled_test'
    config = SimpleNamespace(raw={'scheduling': {
        'navigation': {'layout': 'school', 'simplified': True, 'features': ['lessons']},
        'workflows': {'lesson_self_booking': True, 'demo_trial_checkout': True}}})
    monkeypatch.setattr('scheduling.school_navigation.load_school_config', lambda slug: config)
    school = music['profile'].school
    school.is_demo = True
    school.save(update_fields=['is_demo'])
    offer.fee_cents = 3000
    offer.save()
    account = PaymentAccount.objects.create(school=school, reference='acct_controlled_test',
        scope='platform_demo', enabled=True)
    lead = Lead.objects.create(school=school, name='Taylor Visitor', email=CONTACT['contact_email'])
    session, token = prepare(music, offer)
    contact = {k: v for k, v in CONTACT.items() if k != 'authority'}
    intake.start(school, lead, 'Piano', contact, session)
    return SimpleNamespace(m=music, school=school, offer=offer, account=account, lead=lead,
        session=session, token=token, contact=contact, config=config)


def reserve(t):
    return ap.confirm_booking(t.school.slug, t.session, t.token, t.contact)


def snapshot(attempt, status='complete'):
    result = session_for(attempt, status=status)
    result['metadata']['purpose'] = 'lesson_booking'
    return result


def event(attempt):
    result = event_for(attempt)
    result.pop('account')
    result['data']['object'] = snapshot(attempt)
    return result


def attempt_for(booking):
    return payment.prepare(booking, 'http://localhost:8002/return/')


def test_workspace_hold_keeps_existing_trial_checkout_serviceable(trial):
    from scheduling.features import workspace_hold

    profile = trial.m["profile"]
    assert "trial links" in workspace_hold(profile, {})
    booking = reserve(trial)
    attempt = attempt_for(booking)
    hold = workspace_hold(profile, {})
    assert "unfinished checkouts" in hold and "lessons and rosters" in hold
    assert attempt_for(booking).pk == attempt.pk


def test_trial_checkout_hold_blocks_group_teacher_until_expiry(trial):
    from scheduling.tests.test_group_classes import group
    t = trial
    booking = reserve(t)
    occurrence = booking.series.occurrences.get()
    item = group(t.m)
    item.starts_at, item.ends_at = occurrence.starts_at, occurrence.ends_at
    with pytest.raises(ValidationError, match='Teacher already scheduled'):
        item.full_clean()
    booking.hold_until = timezone.now() - timedelta(seconds=1)
    booking.save(update_fields=['hold_until'])
    item.full_clean()


def test_checkout_holds_then_verified_payment_confirms_once(trial, client, settings, monkeypatch):
    t = trial
    booking = reserve(t)
    assert booking.series.occurrences.get().state == 'held'
    assert not booking.notices.exists()
    assert reserve(t).pk == booking.pk
    attempt = attempt_for(booking)
    assert attempt_for(booking).pk == attempt.pk
    assert attempt.amount_cents == 3000 and attempt.order.account_id == t.account.pk
    provider = Mock(side_effect=lambda a: snapshot(a, 'open'))
    monkeypatch.setattr(billing_stripe, 'create_order_checkout', provider)
    assert checkout.open_checkout(attempt).startswith('https://checkout.stripe.com/')
    checkout.open_checkout(attempt)
    assert provider.call_count == 1
    payload = event(attempt)
    assert post_event(client, settings, payload).status_code == 200
    assert post_event(client, settings, payload).status_code == 200
    assert booking.series.occurrences.get().state == 'scheduled'
    assert LedgerEntry.objects.count() == booking.notices.count() == 1
    t.offer.fee_cents = 5000
    t.offer.save()
    assert booking.order.total_cents == 3000


@pytest.mark.parametrize('field,value', [('amount_total', 1), ('currency', 'eur'), ('livemode', True)])
def test_bad_payment_evidence_cannot_confirm(trial, field, value):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    bad = snapshot(attempt)
    bad[field] = value
    with pytest.raises(ValidationError):
        payment.settle_snapshot(attempt, bad)
    assert booking.series.occurrences.get().state == 'held'
    assert not LedgerEntry.objects.exists() and not booking.notices.exists()


def test_unknown_payment_keeps_capacity_until_provider_verifies_expiry(trial, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    monkeypatch.setattr(billing_stripe, 'create_order_checkout', Mock(side_effect=TimeoutError))
    with pytest.raises(ValidationError):
        checkout.open_checkout(attempt)
    later = timezone.now() + timedelta(hours=1)
    monkeypatch.setattr(timezone, 'now', lambda: later)
    assert lessons.capacity_lessons().filter(series=booking.series).exists()
    payment.settle_snapshot(attempt, snapshot(attempt, 'expired'))
    assert booking.series.occurrences.get().state == 'expired'
    assert not lessons.capacity_lessons().filter(series=booking.series).exists()
    intake.start(trial.school, trial.lead, 'Piano', trial.contact, trial.session)
    assert intake.current(trial.school, trial.session).pk != booking.intake_id


def test_late_payment_conflict_retains_money_for_review(trial):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    item = booking.series.occurrences.get()
    LessonClosure.objects.create(location=trial.m['location'],
        first_date=item.starts_at.date(), last_date=item.starts_at.date(), reason='Closed')
    payment.settle_snapshot(attempt, snapshot(attempt))
    assert booking.series.occurrences.get().state == 'review'
    assert LedgerEntry.objects.count() == 1
    assert booking.notices.get().event_key == 'payment_review'


def test_recovery_uses_same_payment_evidence(trial, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', lambda a: snapshot(a))
    assert payment.recover_attempt(attempt, force=True)
    assert booking.series.occurrences.get().state == 'scheduled'
    assert LedgerEntry.objects.count() == 1


@pytest.mark.parametrize('field,value', [('purpose', 'reservation'), ('environment', 'live'), ('account', None)])
def test_trial_order_rejects_non_sandbox_contract(trial, field, value):
    booking = reserve(trial)
    setattr(booking.order, field, value)
    with pytest.raises(ValidationError, match='isolated sandbox'):
        payment.validate_order(booking.order)
    assert not PaymentAttempt.objects.exists() and not LedgerEntry.objects.exists()


@pytest.mark.parametrize('flag', ['enabled', 'lessons_enabled'])
def test_disabled_schedule_cannot_start_trial_payment(trial, flag):
    booking = reserve(trial)
    setattr(trial.m['profile'], flag, False)
    trial.m['profile'].save(update_fields=[flag])
    with pytest.raises(ValidationError, match='unavailable'):
        attempt_for(booking)
    assert not PaymentAttempt.objects.exists()
    assert booking.series.occurrences.get().state == 'held'


def test_checkout_cutoff_rejects_even_an_active_attempt(trial, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    cutoff = booking.series.occurrences.get().starts_at - timedelta(minutes=39)
    monkeypatch.setattr(timezone, 'now', lambda: cutoff)
    with pytest.raises(ValidationError, match='40 minutes'):
        attempt_for(booking)
    assert PaymentAttempt.objects.get().pk == attempt.pk
    assert not LedgerEntry.objects.exists()


def test_payment_after_lesson_start_preserves_money_and_requires_review(trial, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    late = booking.series.occurrences.get().starts_at + timedelta(minutes=1)
    monkeypatch.setattr(timezone, 'now', lambda: late)
    payment.settle_snapshot(attempt, snapshot(attempt))
    payment.settle_snapshot(attempt, snapshot(attempt))
    assert booking.series.occurrences.get().state == 'review'
    assert booking.notices.get().event_key == 'payment_review'
    assert LedgerEntry.objects.get().amount_cents == booking.order.total_cents


def test_unrelated_provider_event_does_not_change_trial(trial):
    booking = reserve(trial)
    payment.settle_event({'type': 'customer.updated'})
    assert booking.series.occurrences.get().state == 'held'
    assert not LedgerEntry.objects.exists() and not booking.notices.exists()


@pytest.mark.parametrize('reason', ['close_requested', 'expired'])
def test_recovery_closes_open_checkout_before_releasing_capacity(trial, monkeypatch, reason):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    if reason == 'close_requested':
        attempt.close_requested = True
        attempt.save(update_fields=['close_requested'])
    else:
        later = attempt.expires_at + timedelta(seconds=1)
        monkeypatch.setattr(timezone, 'now', lambda: later)
    retrieve = Mock(side_effect=lambda a: snapshot(a, 'open'))
    expire = Mock(side_effect=lambda a, session_id: snapshot(a, 'expired'))
    monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', retrieve)
    monkeypatch.setattr(billing_stripe, 'expire_order_checkout', expire)
    assert lessons.capacity_lessons().filter(series=booking.series).exists()
    assert payment.recover_attempt(attempt, force=True)
    attempt.refresh_from_db()
    assert attempt.state == 'expired'
    expire.assert_called_once()
    assert expire.call_args.args[1] == attempt.provider_session
    assert booking.series.occurrences.get().state == 'expired'
    assert not lessons.capacity_lessons().filter(series=booking.series).exists()
    assert not LedgerEntry.objects.exists()
    assert not payment.recover_attempt(attempt, force=True)
    retrieve.assert_called_once()


def test_recovery_does_not_retrieve_settled_payment(trial, monkeypatch):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    provider = Mock(side_effect=AssertionError('Settled payments must not be queried again'))
    monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', provider)
    assert payment.recover_attempt(attempt, force=True)
    provider.assert_not_called()
    assert LedgerEntry.objects.count() == booking.notices.count() == 1
    assert booking.series.occurrences.get().state == 'scheduled'


def test_recovery_account_mismatch_keeps_capacity_and_money_unchanged(trial, monkeypatch):
    from core.tests.factories import SchoolFactory
    booking = reserve(trial)
    attempt = attempt_for(booking)
    other = PaymentAccount.objects.create(school=SchoolFactory(is_demo=True), reference='acct_other',
        scope='platform_demo', enabled=True)
    PaymentAttempt.objects.filter(pk=attempt.pk).update(account=other)
    provider = Mock(side_effect=AssertionError('Mismatched accounts must not reach the provider'))
    monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', provider)
    assert not payment.recover_attempt(attempt, force=True)
    provider.assert_not_called()
    attempt.refresh_from_db()
    assert attempt.recovery_failures == 1 and attempt.attention
    assert booking.series.occurrences.get().state == 'held'
    assert not LedgerEntry.objects.exists() and not booking.notices.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_payment_events_settle_and_notify_once(trial):
    from core.payments.models import ProviderEventReceipt
    booking = reserve(trial)
    attempt = attempt_for(booking)
    payload = event(attempt)

    def settle(_):
        close_old_connections()
        try:
            payment.settle_event(payload)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(settle, range(2)))
    assert LedgerEntry.objects.count() == ProviderEventReceipt.objects.count() == booking.notices.count() == 1
    assert booking.series.occurrences.get().state == 'scheduled'


def test_unattempted_hold_expiry_allows_fresh_intake(trial, monkeypatch):
    booking = reserve(trial)
    later = timezone.now() + timedelta(minutes=16)
    monkeypatch.setattr(timezone, 'now', lambda: later)
    assert not lessons.capacity_lessons().filter(series=booking.series).exists()
    with pytest.raises(ValidationError): attempt_for(booking)
    intake.start(trial.school, trial.lead, 'Piano', trial.contact, trial.session)
    assert intake.current(trial.school, trial.session).pk != booking.intake_id


def test_closure_before_payment_does_not_start_charge(trial):
    booking = reserve(trial)
    item = booking.series.occurrences.get()
    LessonClosure.objects.create(location=trial.m['location'], first_date=item.starts_at.date(),
        last_date=item.starts_at.date(), reason='Closed')
    with pytest.raises(ValidationError): attempt_for(booking)
    assert not PaymentAttempt.objects.exists()


@pytest.mark.parametrize('mode', ['no-key', 'live-key', 'no-methods', 'disabled-account', 'wrong-account'])
def test_missing_or_unsafe_checkout_does_not_create_booking(trial, settings, mode):
    if mode == 'no-key': settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = ''
    if mode == 'live-key': settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = 'sk_live_never_use'
    if mode == 'no-methods': settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = ''
    if mode == 'disabled-account': trial.account.enabled = False
    if mode == 'wrong-account': trial.account.reference = 'acct_other'
    trial.account.save()
    with pytest.raises(ValidationError): reserve(trial)
    assert not LessonBooking.objects.exists() and not LessonOccurrence.objects.exists()


def test_environment_and_feature_gates(trial, settings):
    settings.DEBUG = False
    assert not intake.enabled(trial.school)
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    assert intake.enabled(trial.school)
    assert ap.booking_profile(trial.school.slug).pk == trial.m['profile'].pk
    settings.PORTAL_DEPLOYMENT_ENV = 'production'
    assert not intake.enabled(trial.school)
    settings.PORTAL_DEPLOYMENT_ENV = 'shared'
    settings.DEBUG = True
    trial.school.is_demo = False
    assert not intake.enabled(trial.school)
    trial.school.is_demo = True
    trial.config.raw['scheduling']['workflows']['demo_trial_checkout'] = False
    assert not intake.enabled(trial.school)


def test_embedded_token_one_browser_no_personal_data_in_url(trial):
    target = intake.start(trial.school, trial.lead, 'Piano', trial.contact, SessionStore(), embed=True)
    assert trial.lead.email not in target and 'Visitor' not in target
    token = target.split('#')[1]
    browser = SessionStore()
    redeemed = intake.redeem(trial.school, token, browser)
    assert redeemed.token_hash != token
    assert intake.current(trial.school, browser).pk == redeemed.pk
    assert intake.redeem(trial.school, token, browser).pk == redeemed.pk
    with pytest.raises(ValidationError): intake.redeem(trial.school, token, SessionStore())
    with pytest.raises(Http404): intake.current(trial.school, SessionStore())
    TrialIntake.objects.filter(pk=redeemed.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
    with pytest.raises(ValidationError): intake.redeem(trial.school, token, browser)


def test_instrument_contact_and_quote_scope(trial):
    trial.offer.service.subject = 'Violin'
    trial.offer.service.save()
    with pytest.raises(ValidationError): reserve(trial)
    trial.offer.service.subject = 'Piano'
    trial.offer.service.save()
    with pytest.raises(ValidationError):
        ap.confirm_booking(trial.school.slug, trial.session, trial.token, {**CONTACT, 'contact_email':'other@example.invalid'})
    assert not LessonBooking.objects.exists()


def test_payment_page_no_forged_success_and_other_browser_denied(trial, client, monkeypatch):
    booking = reserve(trial)
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    url = reverse('scheduling:trial_payment', args=[trial.school.slug, booking.public_id])
    response = client.get(url+'?success=true&paid=true')
    assert response.status_code == 200
    assert response['Content-Security-Policy'] == (
        "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self' https://checkout.stripe.com")
    assert b'Pay total: $30.00' in response.content and b'Test payment only' in response.content
    assert b'aria-labelledby="trial-payment-heading"' in response.content
    assert b'class="trial-receipt-summary"' in response.content
    assert b'<dt>Student</dt>' in response.content
    assert b'Trial lesson confirmed' not in response.content
    assert b'Complete payment to confirm your trial lesson.' in response.content
    assert b'held until' not in response.content
    assert booking.series.occurrences.get().state == 'held'
    monkeypatch.setattr(billing_stripe, 'create_order_checkout', lambda a: snapshot(a, 'open'))
    response = client.post(url, {'amount':1, 'mode':'live', 'account':'acct_other'})
    assert response.status_code == 302
    assert PaymentAttempt.objects.get().amount_cents == 3000
    assert response['Location'].startswith('https://checkout.stripe.com/')
    assert response['Content-Security-Policy'].endswith("form-action 'self' https://checkout.stripe.com")
    client.cookies.clear()
    denied = client.get(url)
    assert denied.status_code == 404
    assert denied['Content-Security-Policy'].endswith("form-action 'self'")


@pytest.mark.parametrize('state', ['scheduled', 'review', 'expired'])
def test_trial_receipt_states_keep_booking_and_payment_status_separate(trial, client, monkeypatch, state):
    booking = reserve(trial)
    attempt = attempt_for(booking)
    if state == 'review':
        item = booking.series.occurrences.get()
        LessonClosure.objects.create(location=trial.m['location'],
            first_date=item.starts_at.date(), last_date=item.starts_at.date(), reason='Closed')
    payment.settle_snapshot(attempt, snapshot(attempt, 'expired' if state == 'expired' else 'complete'))
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    provider = Mock(side_effect=AssertionError('Settled payment must not delay the receipt with a provider call'))
    monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', provider)
    response = client.get(reverse('scheduling:trial_payment', args=[trial.school.slug, booking.public_id]))
    assert response.status_code == 200
    html = response.content.decode()
    assert ('Trial lesson confirmed' in html) is (state == 'scheduled')
    assert ('Paid in full' in html) is (state != 'expired')
    assert ('<dt>Balance</dt>' in html) is (state == 'expired')
    assert 'trial-receipt-date' in html
    assert 'emailed' not in html and 'Add to calendar' not in html
    if state == 'review':
        assert 'this time could not be confirmed' in html
    if state == 'expired':
        assert 'This time is no longer held.' in html
    provider.assert_not_called()


def test_confirmed_receipt_does_not_claim_full_payment_after_refund(trial, client):
    import uuid
    booking = reserve(trial)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    LedgerEntry.objects.create(order=booking.order, school=trial.school, environment='test',
        key=uuid.uuid4(), kind='refund', amount_cents=1000, channel='stripe', reference='controlled refund')
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    response = client.get(reverse('scheduling:trial_payment', args=[trial.school.slug, booking.public_id]))
    assert response.status_code == 200
    assert b'Paid in full' not in response.content
    assert b'$20.00' in response.content and b'$10.00' in response.content


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('same', [True, False])
def test_concurrent_trial_bookings_share_capacity_and_retry_protection(trial, same):
    t = trial
    second, token = prepare(t.m, t.offer)
    intake.start(t.school, t.lead, 'Piano', t.contact, second)
    def run(args):
        close_old_connections()
        try:
            return ap.confirm_booking(t.school.slug, args[0], args[1], CONTACT).pk
        except ValidationError:
            return None
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [(t.session, t.token), (t.session, t.token) if same else (second, token)]))
    assert LessonBooking.objects.count() == 1
    assert sum(value is not None for value in results) == (2 if same else 1)
