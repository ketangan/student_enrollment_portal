"""Browser checks using actual client configuration, not a generic demo form."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import Lead, Submission
from core.tests.factories import SchoolFactory, SchoolAdminMembershipFactory, SubmissionFactory
from core.tests.test_sbmc_workflow import _sbmc_school, _sbmc_programs, _owner, _enrollment_post_data
from testing.browser import db_call, sign_in, assert_fits

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


def fill_fields(page, values):
    for name, value in values.items():
        control = page.locator(f'[name="{name}"]')
        expect(control.first).to_be_attached()
        kind = control.first.get_attribute('type')
        if kind == 'hidden' or control.first.get_attribute('readonly') is not None:
            continue
        if kind in ('radio', 'checkbox'):
            target = control.filter(visible=True) if kind == 'checkbox' else page.locator(f'[name="{name}"][value="{value}"]')
            target.first.check()
        elif control.first.evaluate('el => el.tagName') == 'SELECT':
            control.select_option(value)
        else:
            control.fill(value)


@pytest.mark.parametrize('width', [1440, 390])
def test_sbmc_enrollment_persists_exact_family_and_settings_stay_isolated(live_server, browser_page, width):
    page = browser_page
    def setup():
        school = _sbmc_school()
        _sbmc_programs(school)
        return school, _owner(school)
    school, owner = db_call(setup)
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(live_server.url + reverse('apply', args=[school.slug]))
    fill_fields(page, {**_enrollment_post_data(), 'instrument': 'program:piano'})
    assert_fits(page)
    page.locator('button.btn-primary[type=submit]').click()
    expect(page).to_have_url(live_server.url + f'/schools/{school.slug}/apply/success/')
    saved = db_call(lambda: Submission.objects.get(school=school))
    assert saved.data['guardian_email'] == 'jessica.chen@example.com'
    assert saved.data['student_first_name'] == 'Liam' and saved.data['instrument'] == 'program:piano'
    assert saved.status == 'New'
    sign_in(page, live_server, owner)
    page.goto(live_server.url + reverse('school_settings', args=[school.slug]) + '?tab=email')
    expect(page.get_by_text('Pontora email', exact=True)).to_be_visible()
    expect(page.locator('[name=branded_booking_email]')).to_have_count(0)
    expect(page.locator('[name=appointment_reminders_enabled]')).to_have_count(0)
    assert_fits(page)


@pytest.mark.parametrize("width,branded", [(1440, False), (390, True)])
def test_inquiry_alert_uses_staff_saved_route(live_server, browser_page, mailoutbox, monkeypatch, width, branded):
    from threading import Event
    from core import views_public

    # Let the actual post-commit worker finish before examining the in-memory mailbox.
    finished = Event()
    send = views_public._send_lead_notifications_async

    def observe(*args):
        try:
            send(*args)
        finally:
            finished.set()

    monkeypatch.setattr(views_public, "_send_lead_notifications_async", observe)
    school = db_call(lambda: SchoolFactory(slug="kidworks-childrens-center", plan="pro",
        feature_flags={"enable_email_branding": branded, "email_notifications_enabled": True, "leads_enabled": True},
        automatic_email_preferences={"inquiry_alert": True, "inquiry_reply": False}))
    owner = db_call(lambda: SchoolAdminMembershipFactory(school=school, role="owner").user)
    page = browser_page
    page.set_viewport_size({"width": width, "height": 900})
    sign_in(page, live_server, owner)
    settings = live_server.url + reverse("school_settings", args=[school.slug]) + "?tab=email&email_tab=delivery"
    page.goto(settings)
    page.locator("#notif-to").fill("applications@example.invalid")
    page.locator("#notif-leads-to").fill("tours@example.invalid")
    with page.expect_navigation():
        page.get_by_role("button", name="Save Recipients").click()
    page.goto(settings)
    expect(page.locator("#notif-leads-to")).to_have_value("tours@example.invalid")
    page.goto(live_server.url + reverse("school_lead_form", args=[school.slug]))
    fill_fields(page, {"name": "Example Parent", "email": "guest@example.invalid",
                       "phone": "3105550123", "tour_slot": "2026-10-06T09:30:00-07:00"})
    page.get_by_role("button", name="Schedule Tour", exact=True).click()
    expect(page.get_by_text("Your demo tour is scheduled", exact=False)).to_be_visible()
    assert finished.wait(5)
    assert [msg.recipients() for msg in mailoutbox] == [["tours@example.invalid"]]
    assert db_call(lambda: Lead.objects.filter(school=school, email="guest@example.invalid").exists())


@pytest.mark.parametrize('width', [1440, 390])
def test_kidworks_tour_request_then_staff_reads_same_family(live_server, browser_page, width, monkeypatch):
    # Background delivery is covered separately; this journey verifies the actual form and staff screen.
    monkeypatch.setattr('core.views_public._send_lead_notifications_async', lambda *a, **kw: None)
    page = browser_page
    school = db_call(lambda: SchoolFactory(slug='kidworks-childrens-center', plan='pro'))
    owner = db_call(lambda: SchoolAdminMembershipFactory(school=school, role='owner').user)
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(live_server.url + reverse('school_lead_form', args=[school.slug]))
    fill_fields(page, {'name': 'Browser Parent', 'email': 'browser-parent@example.invalid',
        'phone': '3105550123', 'tour_slot': '2026-10-06T09:30:00-07:00'})
    assert_fits(page)
    page.get_by_role('button', name='Schedule Tour', exact=True).click()
    expect(page.get_by_text('Your demo tour is scheduled', exact=False)).to_be_visible()
    lead = db_call(lambda: Lead.objects.get(school=school, email='browser-parent@example.invalid'))
    assert lead.status == 'trial_scheduled'
    assert lead.data['form_fields']['tour_slot'] == '2026-10-06T09:30:00-07:00'
    sign_in(page, live_server, owner)
    page.goto(live_server.url + reverse('school_lead_detail', args=[school.slug, lead.pk]))
    expect(page.locator('main')).to_contain_text('Browser Parent')
    expect(page.locator('main')).to_contain_text('Oct 6')
    assert_fits(page)


@pytest.mark.parametrize("width", [1440, 390])
def test_trial_summary_override_round_trip(live_server, browser_page, width):
    page = browser_page
    school = db_call(lambda: SchoolFactory(slug="enrollment-request-demo", plan="trial"))
    user = db_call(lambda: SchoolAdminMembershipFactory(school=school).user)
    sub = db_call(lambda: SubmissionFactory(school=school, ai_summary={"summary": "Saved synthetic summary"}))
    page.set_viewport_size({"width": width, "height": 900})
    sign_in(page, live_server, user)
    detail = reverse("school_submission_detail", args=[school.slug, sub.pk])
    admin = reverse("admin:core_submission_change", args=[sub.pk])
    for flags in ({}, {"ai_summary_enabled": True}, {}):
        school.feature_flags = flags
        db_call(lambda: school.save(update_fields=["feature_flags"]))
        for path, control in [(admin, "#ai-summary-btn"), (detail, 'main form[action$="/generate-summary/"]')]:
            assert page.goto(live_server.url + path).status == 200
            expect(page.get_by_text("Saved synthetic summary", exact=True)).to_have_count(int(bool(flags)))
            if flags:
                expect(page.locator(control).first).to_be_visible()
            else:
                expect(page.locator(control)).to_have_count(0)
    assert db_call(lambda: Submission.objects.get(pk=sub.pk).ai_summary) == sub.ai_summary


@pytest.mark.parametrize("width", [1440, 390])
def test_manual_confirmation_without_auto_reply(live_server, browser_page, mailoutbox, width):
    school = db_call(lambda: SchoolFactory(slug="enrollment-request-demo", plan="trial",
                                         automatic_email_preferences={}))
    user = db_call(lambda: SchoolAdminMembershipFactory(school=school, role="editor").user)
    sub = db_call(lambda: SubmissionFactory(school=school, data={"contact_email": "guest@example.invalid"}))
    page = browser_page
    page.set_viewport_size({"width": width, "height": 900})
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse("school_submission_detail", args=[school.slug, sub.pk]))
    button = page.get_by_role("button", name="Send Confirmation", exact=True)
    expect(button).to_be_visible()
    button.scroll_into_view_if_needed()
    assert_fits(page)
    if os.environ.get("PONTORA_CAPTURE_DIR"):
        page.screenshot(path=os.path.join(os.environ["PONTORA_CAPTURE_DIR"], f"manual-confirmation-{width}.png"))
    button.click()
    expect(page.get_by_text("Confirmation email sent.", exact=True)).to_be_visible()
    assert [message.to for message in mailoutbox] == [["guest@example.invalid"]]
    school.feature_flags = {"email_notifications_enabled": False}
    db_call(lambda: school.save(update_fields=["feature_flags"]))
    page.reload()
    expect(button).to_have_count(0)


def test_actual_member_cannot_access_disabled_reports(live_server, browser_page):
    page = browser_page
    school = db_call(lambda: SchoolFactory(slug='enrollment-request-demo', plan='trial',
                                         feature_flags={'reports_enabled': False}))
    user = db_call(lambda: SchoolAdminMembershipFactory(school=school, role='owner').user)
    sign_in(page, live_server, user)
    response = page.goto(live_server.url + reverse('school_reports', args=[school.slug]))
    assert response.status == 403
    expect(page.locator('a[href*="export=1"]')).to_have_count(0)
