"""Real application journeys; only Stripe transport and outbound SMTP are controlled."""
import os
import re
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.models import Lead, SchoolAdminMembership
from core.payments.models import PaymentAccount, PaymentAttempt, LedgerEntry
from core.services import billing_stripe
from scheduling.appointment_models import LessonBooking
from scheduling.lesson_models import LessonOccurrence
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer
from scheduling.tests.test_unified_program_catalog import catalog
from scheduling.tests.test_trial_checkout import snapshot, event
from scheduling.tests.test_checkout import post_event
from scheduling.tests.test_trial_notifications import transport
from testing.browser import db_call, sign_in, assert_fits

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.fixture(params=[False, True], ids=['single-reference', 'migrated-references'])
def journey(music, catalog, offer, settings, monkeypatch, request):
    school = music['profile'].school
    # Use the reviewed configuration and production URL routing, not a substitute
    # view/configuration pipeline. All records remain in the disposable test DB.
    school.slug = 'south-bay-music-review'
    school.is_demo = True
    school.save()
    from core.services.email_settings import initial_preferences
    school.automatic_email_preferences = initial_preferences(school)
    school.save(update_fields=["automatic_email_preferences"])
    music['user'].is_staff = True
    music['user'].save()
    SchoolAdminMembership.objects.create(school=school, user=music['user'], role='owner')
    music['profile'].calendar_enabled = True
    music['profile'].save()
    music['teacher'].allows_trial = True
    music['teacher'].save()
    if request.param:
        from scheduling.lesson_models import LessonService
        legacy = LessonService.objects.create(profile=music['profile'], program=catalog,
            name='Legacy piano trial', subject='Piano', duration_minutes=30)
        music['teacher'].services.set([legacy])
    offer.fee_cents = 3000
    offer.duration_minutes = 30
    offer.delete()  # New session journeys must work without legacy offer records.
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = 'sk_test_controlled_test'
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = 'acct_controlled_test'
    settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = 'pmc_controlled_test'
    settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = 'whsec_controlled_test'
    PaymentAccount.objects.create(school=school, reference='acct_controlled_test', scope='platform_demo', enabled=True)
    provider = Mock(side_effect=lambda attempt: snapshot(attempt, 'open'))
    monkeypatch.setattr(billing_stripe, 'create_order_checkout', provider)
    monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', lambda attempt: snapshot(attempt, 'open'))
    return SimpleNamespace(**music, school=school, offer=offer, provider=provider)


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844), (768, 1024), (1024, 768)])
def test_booking_application_entry(booking_profile, live_server, quiet_browser_page, monkeypatch, width, height):
    from core.models import DraftSubmission, Submission
    from core.services.config_loader import SchoolConfig

    school = booking_profile.school
    config = SchoolConfig({"school": {"slug": school.slug, "display_name": school.display_name},
                           "scheduling": {"navigation": {"layout": "school", "simplified": True,
                                                         "features": ["workshops"]}}})
    monkeypatch.setattr("scheduling.school_navigation.load_school_config", lambda slug: config)
    monkeypatch.setattr("core.views_public.load_school_config", lambda slug: config)
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    home = live_server.url + reverse("scheduling:school_public", args=[school.slug])
    apply = live_server.url + reverse("apply", args=[school.slug])
    for state in ("open", "closed", "restored"):
        available = state != "closed"
        config.raw["form"] = {"sections": [{"fields": [
            {"key": "name", "type": "text", "label": "Contact name"}]}]} if available else {}
        assert page.goto(home).status == 200
        start = page.get_by_role("link", name="Start an application")
        expect(start).to_have_count(int(available))
        assert_fits(page)
        page.screenshot(path=f"test-results/browser/entry-{state}-{width}.png", full_page=True)
        page.get_by_role("link", name="See upcoming dates").tap()
        expect(page).to_have_url(live_server.url + reverse("scheduling:school_classes", args=[school.slug]))
        enroll = page.get_by_role("link", name="Enroll", exact=True)
        expect(enroll).to_have_count(int(available))
        assert_fits(page)
        if available:
            enroll.tap()
            expect(page).to_have_url(apply)
            expect(page.locator('[name="name"]')).to_be_visible()
        else:
            assert page.goto(apply).status == 404
    assert not db_call(lambda: DraftSubmission.objects.exists() or Submission.objects.exists())


@pytest.mark.parametrize("width", [1440, 390])
def test_mixed_profile_scheduling_access(journey, live_server, quiet_browser_page, width, settings):
    # Hosted dashboards require HTTPS for copyable links. All visits stay on live_server.
    settings.APP_BASE_URL = settings.DEMO_BASE_URL = "https://demo.example.invalid"
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": 844})
    sign_in(page, live_server, journey.user)

    def url(route):
        return live_server.url + reverse(route, args=[journey.school.slug])

    for enabled in (True, False, True):
        journey.profile.enabled = enabled
        db_call(lambda: journey.profile.save(update_fields=["enabled"]))
        assert page.goto(url("school_dashboard")).status == 200
        assert_fits(page)
        schedule = url("scheduling:school_schedule")
        assert page.goto(schedule).status == (200 if enabled else 404)
        if enabled:
            assert_fits(page)
        assert page.goto(url("scheduling:lesson_trials")).status == (200 if enabled else 404)
        if enabled:
            expect(page).to_have_url(url("school_lead_form"))
            assert_fits(page)
    db_call(journey.profile.refresh_from_db)
    assert journey.profile.enabled
    journey.provider.assert_not_called()


def create_open_session(page, live_server, j):
    sign_in(page, live_server, j.user)
    page.goto(live_server.url + reverse('scheduling:school_schedule', args=[j.school.slug]) +
              '?view=calendar&range=week&date=2030-01-07')
    page.get_by_role('button', name='New session', exact=True).click()
    page.get_by_role('link', name='Trial lesson', exact=True).click()
    modal = page.get_by_role('dialog')
    expect(modal.get_by_role('heading', name='New trial session')).to_be_visible()
    modal.locator('[name=first_date]').fill('2030-01-07')
    modal.locator('[name=start_time]').fill('10:00')
    modal.locator('[name=duration_minutes]').fill('30')
    modal.locator('[name=start_time]').press('Tab')
    modal.locator('[name=teacher]').select_option(str(j.teacher.pk))
    modal.locator('[name=room]').select_option(str(j.room.pk))
    assert_fits(page)
    modal.get_by_role('button', name='Create session', exact=True).click()
    expect(modal).to_be_hidden()
    occurrence = db_call(lambda: LessonOccurrence.objects.select_related('series').get(series__profile=j.profile))
    assert occurrence.student_id is None and occurrence.is_trial_session
    page.context.clear_cookies()
    return occurrence


def submit_interest(page, live_server, j, name, email, expected_fee=None, embedded=False):
    url = live_server.url + reverse('school_lead_form', args=[j.school.slug])
    if embedded:
        # Use the other loopback name on this same server for a real cross-site parent.
        server = urlsplit(live_server.url)
        host = '127.0.0.1' if server.hostname == 'localhost' else 'localhost'
        parent = f'http://{host}:{server.port}/healthz/'
        page.route(parent, lambda route: route.continue_(), times=1)
        assert page.goto(parent).ok
        page.set_content(f'<iframe title="Trial inquiry" width="100%" height="700" '
                         f'frameborder="0" src="{url}?embed=1"></iframe>')
        form = page.frame_locator('iframe[title="Trial inquiry"]')
        expect(form.locator('body')).to_have_class(re.compile('lead-form--embedded'))
    else:
        page.goto(url)
        form = page
    if expected_fee and not embedded:
        expect(form.get_by_text(f'({expected_fee})')).to_be_visible()
    form.locator('[name=email]').fill(email)
    form.locator('[name=phone]').fill('3105550100')
    form.locator('[name=student_name]').fill(name)
    form.locator('[name=instrument]').select_option('piano')
    form.get_by_role('button', name='Continue to Scheduling', exact=False).click()
    if embedded:
        expect(page.locator('#open-schedule')).to_be_enabled()
        assert '#' not in page.url
        page.locator('#open-schedule').click()
    expect(page.get_by_role('link', name='Change instrument or details')).to_be_visible()


def select_trial(page, live_server, j, name='Browser Student', email='browser-trial-journey-20261206@example.invalid',
                 expected_fee=None, embedded=False):
    submit_interest(page, live_server, j, name, email, expected_fee, embedded)
    page.get_by_role('link', name='Change instrument or details').click()
    expect(page.locator('[name=student_name]')).to_have_value(name)
    expect(page.locator('[name=email]')).to_have_value(email)
    page.get_by_role('button', name='Continue to Scheduling', exact=False).click()
    page.get_by_role('link', name='Choose a time').click()
    if expected_fee:
        expect(page.get_by_text(expected_fee, exact=True)).to_be_visible()
    page.get_by_role('button', name='January 7, 2030', exact=True).click()
    expect(page.get_by_role('radio', name='10:00 AM', exact=True)).to_be_visible()
    assert_fits(page)
    page.get_by_role('radio', name='10:00 AM', exact=True).check()


def control_checkout_redirect(page):
    # Playwright routes the original request, not each redirect hop. Stop at the
    # application's 302 so test runs never make a real external checkout request.
    redirects = []
    def handle(route):
        if route.request.method != 'POST':
            return route.fallback()
        response = route.fetch(max_redirects=0)
        assert response.status == 302
        target = response.headers['location']
        assert target.startswith('https://checkout.stripe.com/c/pay/')
        redirects.append(target)
        route.fulfill(status=200, content_type='text/html', body='<h1>Controlled Stripe checkout</h1>')
    page.route('**/trials/payment/**', handle)
    return redirects


@pytest.mark.parametrize('width,settlement,pipeline,paused,embedded', [
    (1440, 'webhook', True, False, False), (390, 'return', True, False, False),
    (390, 'return', False, False, False), (390, 'webhook', False, True, False),
    (1440, 'webhook', True, False, True), (390, 'return', True, False, True),
])
def test_staff_open_session_to_customer_payment_calendar_and_email(journey, live_server, browser_page,
                                                                  settings, monkeypatch, width, settlement,
                                                                  pipeline, paused, embedded):
    j, page = journey, browser_page
    if not pipeline:
        j.school.feature_flags = {**j.school.feature_flags, 'leads_enabled': False}
        db_call(lambda: j.school.save(update_fields=['feature_flags']))
    page.set_viewport_size({'width': width, 'height': 844})
    occurrence = create_open_session(page, live_server, j)
    j.profile.trial_fee_cents = 4250
    db_call(lambda: j.profile.save(update_fields=['trial_fee_cents']))
    select_trial(page, live_server, j, expected_fee='$42.50', embedded=embedded)
    page.get_by_role('button', name='Continue to payment').click()
    expect(page.get_by_role('button', name='Pay total: $42.50')).to_be_visible()
    # Updating the default must not reprice an existing hold, retry or receipt.
    j.profile.trial_fee_cents = 5000
    db_call(lambda: j.profile.save(update_fields=['trial_fee_cents']))
    booking = db_call(lambda: LessonBooking.objects.get())
    assert db_call(lambda: booking.claim.occurrence_id) == occurrence.pk
    assert db_call(lambda: LessonOccurrence.objects.count()) == 1
    payment_url = page.url
    # Exercise the real checkout redirect without allowing CI to call a provider.
    redirects = control_checkout_redirect(page)
    page.get_by_role('button', name=re.compile('Pay total')).click()
    expect(page.get_by_role('heading', name='Controlled Stripe checkout')).to_be_visible()
    attempt = db_call(lambda: PaymentAttempt.objects.get(order=booking.order))
    assert attempt.amount_cents == 4250
    assert j.provider.call_count == 1
    page.goto(payment_url)  # Cancel/return without payment must not confirm.
    expect(page.get_by_role('heading', name='Trial lesson payment', exact=True)).to_be_visible()
    assert db_call(lambda: LedgerEntry.objects.count()) == 0
    page.get_by_role('button', name=re.compile('Pay total')).click()
    expect(page.get_by_role('heading', name='Controlled Stripe checkout')).to_be_visible()
    assert j.provider.call_count == 1
    assert db_call(lambda: PaymentAttempt.objects.count()) == 1
    assert len(redirects) == 2 and redirects[0] == redirects[1]
    flags = j.school.feature_flags
    if paused:
        j.school.feature_flags = {**flags, 'email_notifications_enabled': False}
        db_call(lambda: j.school.save(update_fields=['feature_flags']))
    settings.DEBUG = False
    if settlement == 'webhook':
        for _ in range(2):
            response = db_call(lambda: post_event(Client(), settings, event(attempt)))
            assert response.status_code == 200
    else:
        monkeypatch.setattr(billing_stripe, 'retrieve_order_checkout', lambda a: snapshot(a))
        # Let the real return endpoint reconcile, without waiting for a webhook.
        later = timezone.now() + timedelta(minutes=6)
        monkeypatch.setattr(timezone, 'now', lambda: later)
    page.goto(payment_url)
    expect(page.get_by_role('heading', name='Trial lesson confirmed', exact=True)).to_be_visible()
    expect(page.get_by_text('Paid in full', exact=True)).to_be_visible()
    expect(page.locator('.trial-receipt-payment')).to_contain_text('$42.50')
    assert_fits(page)
    response = db_call(lambda: post_event(Client(), settings, event(attempt)))
    assert response.status_code == 200
    assert db_call(lambda: LedgerEntry.objects.count()) == 1
    db_call(occurrence.refresh_from_db)
    assert occurrence.student_id == db_call(lambda: booking.booked_student.pk)
    assert occurrence.state == 'scheduled'
    assert db_call(lambda: booking.notices.count()) == 1
    smtp = transport(monkeypatch)
    db_call(lambda: call_command('process_trial_notifications'))
    if paused:
        j.school.feature_flags = flags
        db_call(lambda: j.school.save(update_fields=['feature_flags']))
        assert db_call(lambda: post_event(Client(), settings, event(attempt))).status_code == 200
    db_call(lambda: call_command('process_trial_notifications'))
    recipient = 'browser-trial-journey-20261206@example.invalid'
    if paused:
        smtp.send_messages.assert_not_called()
        assert db_call(lambda: booking.notices.get().delivery.state) == 'suppressed'
    else:
        assert smtp.send_messages.call_count == 1
        email = smtp.send_messages.call_args.args[0][0]
        assert email.to == [recipient]
        assert email.subject == 'Trial lesson confirmed'
        html = email.alternatives[0][0]
        assert 'Browser Student' in html and 'Alex' in html and '10:00' in html
        assert db_call(lambda: booking.notices.get().delivery.state) == 'sent'
    assert db_call(lambda: Lead.objects.filter(school=j.school, email=recipient).exists())
    settings.DEBUG = True
    if embedded:
        page.context.clear_cookies()
        submit_interest(page, live_server, j, 'Another Student', 'another@example.invalid', embedded=True)
        assert page.request.get(payment_url).status == 404
        expect(page.get_by_text('No lessons are available for online booking.', exact=False)).to_be_visible()
        expect(page.get_by_role('link', name='Choose a time')).to_have_count(0)
        assert db_call(lambda: LessonBooking.objects.count()) == 1
        assert db_call(lambda: PaymentAttempt.objects.count()) == 1
        assert db_call(lambda: PaymentAttempt.objects.get().pk) == attempt.pk
        db_call(lambda: call_command('process_trial_notifications'))
        assert smtp.send_messages.call_count == 1
    sign_in(page, live_server, j.user)
    page.goto(live_server.url + reverse('scheduling:school_schedule', args=[j.school.slug]) +
              '?view=calendar&range=week&date=2030-01-07')
    card = page.get_by_role('button', name=re.compile('Trial lesson, Browser Student'))
    expect(card).to_have_count(1)
    card.click()
    expect(page.get_by_role('dialog').get_by_text('Browser Student', exact=True)).to_be_visible()
    change = page.get_by_role('button', name='Change', exact=True)
    assert change.evaluate('el => {const r = document.createRange(); r.selectNodeContents(el); return r.getClientRects().length;}') == 1
    change.click()
    page.get_by_role('button', name='Cancel change', exact=True).click()
    expect(page.get_by_role('dialog').get_by_text('Browser Student', exact=True)).to_be_visible()
    assert_fits(page)


def test_two_customers_cannot_claim_the_same_open_session(journey, live_server, browser_page):
    j, page = journey, browser_page
    occurrence = create_open_session(page, live_server, j)
    select_trial(page, live_server, j, 'First Browser Student', 'first@example.invalid')
    first_cookies = page.context.cookies()
    page.context.clear_cookies()
    second = page.context.new_page()
    select_trial(second, live_server, j, 'Second Browser Student', 'second@example.invalid')
    second.get_by_role('button', name='Continue to payment').click()
    expect(second.get_by_role('heading', name='Trial lesson payment', exact=True)).to_be_visible()
    page.context.clear_cookies()
    page.context.add_cookies(first_cookies)
    page.get_by_role('button', name='Continue to payment').click()
    expect(page.get_by_role('alert')).to_be_visible()
    assert '/trials/payment/' not in page.url
    assert db_call(lambda: LessonBooking.objects.count()) == 1
    assert db_call(lambda: LessonBooking.objects.get().booked_student.name) == 'Second Browser Student'
    assert db_call(lambda: LessonBooking.objects.get().claim.occurrence_id) == occurrence.pk
    assert db_call(lambda: LedgerEntry.objects.count()) == 0
    second.close()


def test_expired_checkout_reopens_same_slot_and_late_payment_cannot_steal_it(
        journey, live_server, browser_page, settings):
    j, page = journey, browser_page
    occurrence = create_open_session(page, live_server, j)
    select_trial(page, live_server, j, 'Expired Browser Student', 'expired@example.invalid')
    page.get_by_role('button', name='Continue to payment').click()
    payment_url = page.url
    control_checkout_redirect(page)
    page.get_by_role('button', name=re.compile('Pay total')).click()
    expect(page.get_by_role('heading', name='Controlled Stripe checkout')).to_be_visible()
    first = db_call(lambda: LessonBooking.objects.get())
    attempt = db_call(lambda: PaymentAttempt.objects.get())
    expired = db_call(lambda: event(attempt))
    expired['id'] += '_expired'
    expired['type'] = 'checkout.session.expired'
    expired['data']['object'] = db_call(lambda: snapshot(attempt, 'expired'))
    assert db_call(lambda: post_event(Client(), settings, expired)).status_code == 200
    page.goto(payment_url)
    expect(page.get_by_text('This time is no longer held.', exact=True)).to_be_visible()
    page.context.clear_cookies()
    select_trial(page, live_server, j, 'Replacement Browser Student', 'replacement@example.invalid')
    page.get_by_role('button', name='Continue to payment').click()
    expect(page.get_by_role('heading', name='Trial lesson payment', exact=True)).to_be_visible()
    replacement = db_call(lambda: LessonBooking.objects.exclude(pk=first.pk).get())
    assert db_call(lambda: replacement.claim.occurrence_id) == occurrence.pk
    assert db_call(lambda: LessonOccurrence.objects.count()) == 1
    # Delayed provider evidence must retain the money for review, never take the
    # occurrence away from the family who legitimately claimed the reopened slot.
    assert db_call(lambda: post_event(Client(), settings, event(attempt))).status_code == 200
    assert db_call(lambda: first.booking_state) == 'review'
    assert db_call(lambda: replacement.booking_state) == 'held'
    assert db_call(lambda: replacement.booked_student.name) == 'Replacement Browser Student'
    assert db_call(lambda: LedgerEntry.objects.count()) == 1
