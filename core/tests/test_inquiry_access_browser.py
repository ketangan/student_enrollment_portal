"""The configured Enrollment Request Demo journey, with synthetic records only."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import DraftSubmission, Lead, SchoolProgram
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, UserFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


def set_flags(page, live_server, operator, school, flags):
    sign_in(page, live_server, operator)
    page.goto(live_server.url + reverse("ops_school_access", args=[school.slug]))
    page.get_by_role("link", name="Edit access").click()
    page.locator("#id_reason").select_option("review")
    page.locator("#id_leads_enabled").select_option("off" if "leads_enabled" in flags else "inherit")
    page.get_by_role("button", name="Review changes").click()
    with page.expect_navigation():
        page.get_by_role("button", name="Confirm changes").click()
    assert db_call(lambda: type(school).objects.get(pk=school.pk).feature_flags) == flags
    page.context.clear_cookies()


@pytest.mark.parametrize("width", [1280, 390])
def test_demo_public_form_names(live_server, browser_page, width):
    def seed():
        school = SchoolFactory(slug="enrollment-request-demo", plan="pro",
                               display_name="Enrollment Request Demo", program_field_key="interested_in")
        SchoolProgram.objects.create(school=school, name="Beginner Program", code="beginner")
        return school

    school = db_call(seed)
    page = browser_page
    page.set_viewport_size({"width": width, "height": 844})
    for route in ("apply", "school_lead_form"):
        response = page.goto(live_server.url + reverse(route, args=[school.slug]))
        assert response.status == 200
        assert_fits(page)
        page.screenshot(path=f"test-results/browser/demo-{route}-{width}.png")
        assert page.title().startswith(school.display_name + " ")
        expect(page.get_by_role("img", name=school.display_name, exact=True)).to_be_visible()
        expect(page.get_by_role("option", name="Beginner Program", exact=True)).to_have_count(1)


@pytest.mark.parametrize("width,height,browser_page", [
    (1280, 844, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=["browser_page"])
def test_school_email_stop(live_server, browser_page, mailoutbox, width, height):
    school = db_call(lambda: SchoolFactory(slug="enrollment-request-demo", display_name="Enrollment Request Demo",
                                           website_url="https://school.example.test", plan="pro"))
    operator = db_call(lambda: UserFactory(is_staff=True, is_superuser=True))
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    for enabled in (False, True):
        sign_in(page, live_server, operator)
        page.goto(live_server.url + reverse("ops_school_detail", args=[school.slug]))
        control = page.locator("#school-email")
        action = "Resume delivery" if enabled else "Pause delivery"
        opener = control.locator("[data-pt-dialog-open]")
        expect(opener).to_have_text(action)
        opener.click()
        dialog = page.locator("#confirm-school-email")
        cancel = dialog.get_by_role("button", name="Cancel")
        expect(cancel).to_be_focused()
        expect(dialog).to_contain_text(school.display_name or school.slug)
        if not enabled:
            expect(dialog).to_contain_text("receipts")
        assert_fits(page)
        assert_accessible(page, "#confirm-school-email")
        page.screenshot(path=f"test-results/browser/school-email-{enabled}-{width}.png")
        if width == 1280:
            page.keyboard.press("Escape")
        else:
            cancel.tap()
        expect(dialog).not_to_be_visible()
        assert db_call(lambda: type(school).objects.get(pk=school.pk).allows_email()) != enabled
        opener.click()
        confirm = dialog.get_by_role("button", name=action)
        with page.expect_navigation():
            if width == 1280:
                confirm.press("Enter")
            else:
                confirm.tap()
        expect(opener).to_have_text("Pause delivery" if enabled else "Resume delivery")
        assert db_call(lambda: type(school).objects.get(pk=school.pk).allows_email()) == enabled
        page.context.clear_cookies()
        assert not mailoutbox
        page.goto(live_server.url + reverse("apply", args=[school.slug]))
        page.locator('[name="contact_email"]').fill("draft@example.invalid")
        with page.expect_navigation():
            page.locator('[value="save_draft"]').click()
        notice = "We've emailed you a link" if enabled else "You can continue in this browser"
        expect(page.get_by_text(notice, exact=False)).to_be_visible()
        assert len(mailoutbox) == int(enabled)
        assert db_call(lambda: DraftSubmission.objects.filter(school=school, last_email_sent_at__isnull=False).count()) == int(enabled)
        assert_fits(page)
        page.screenshot(path=f"test-results/browser/draft-email-{enabled}-{width}.png")


@pytest.mark.parametrize("width,branded,browser_page", [
    (1280, True, False), (390, False, True), (768, True, True), (1024, False, True),
], indirect=["browser_page"])
def test_automatic_email_choices(live_server, browser_page, mailoutbox, width, branded):
    def seed():
        school = SchoolFactory(slug="enrollment-request-demo", display_name="Enrollment Request Demo", plan="pro",
            feature_flags={"enable_email_branding": branded}, automatic_email_preferences={"inquiry_reply": True})
        return school, SchoolAdminMembershipFactory(school=school).user
    school, owner = db_call(seed)
    page = browser_page
    page.set_viewport_size({"width": width, "height": 1024 if width == 768 else 768})
    sign_in(page, live_server, owner)
    path = live_server.url + reverse("school_settings", args=[school.slug]) + "?tab=email&email_tab=delivery"
    assert page.goto(path).status == 200
    panel = page.get_by_role("region", name="Automatic emails")
    choice = panel.get_by_role("checkbox", name="Confirm inquiries to families")
    expect(choice).to_be_checked()
    assert_fits(page)
    if os.environ.get("PONTORA_CAPTURE_DIR"):
        panel.screenshot(path=os.path.join(os.environ["PONTORA_CAPTURE_DIR"], f"preferences-{width}.png"))
    for desired in (False, True):
        choice.focus()
        choice.press("Space")
        with page.expect_navigation():
            panel.get_by_role("button", name="Save preferences").click()
        expect(choice).to_be_checked(checked=desired)
        assert db_call(lambda: type(school).objects.get(pk=school.pk).automatic_email_preferences["inquiry_reply"]) is desired
    assert not mailoutbox


@pytest.mark.parametrize("width", [1280, 390])
def test_separate_interest_requests_for_one_family(live_server, browser_page, mailoutbox, width):
    school = db_call(lambda: SchoolFactory(slug="enrollment-request-demo", plan="pro",
                                           feature_flags={"leads_enabled": True}))
    page = browser_page
    page.set_viewport_size({"width": width, "height": 844})
    form = live_server.url + reverse("lead_capture", args=[school.slug])
    receipt = live_server.url + reverse("lead_capture_success", args=[school.slug])
    for name in ("First", "Second"):
        page.goto(form)
        page.locator("[name=name]").fill(name)
        page.locator("[name=email]").fill("family@example.invalid")
        # Observe the button after the form's submit handler, before navigation.
        page.evaluate("""
            sessionStorage.removeItem('submitDisabled');
            document.addEventListener('submit', e => {
                sessionStorage.setItem('submitDisabled', String(e.submitter.disabled));
            });
        """)
        submit = page.locator("button[type=submit]")
        expect(submit).to_be_enabled()
        if width == 390:
            submit.tap()
        else:
            submit.click()
        expect(page).to_have_url(receipt)
        assert page.evaluate("sessionStorage.getItem('submitDisabled')") == "true"
    assert db_call(lambda: list(Lead.objects.filter(school=school).order_by("pk")
                                .values_list("name", flat=True))) == ["First", "Second"]
    assert not mailoutbox


@pytest.mark.parametrize("width", [1280, 390])
def test_restricted_inquiries(live_server, browser_page, width):
    def seed():
        school = SchoolFactory(slug="enrollment-request-demo", plan="pro", feature_flags={
            "email_notifications_enabled": False, "broadcast_enabled": True,
        })
        return school, SchoolAdminMembershipFactory(school=school).user, UserFactory(is_staff=True, is_superuser=True)

    school, user, operator = db_call(seed)
    page = browser_page
    page.set_viewport_size({"width": width, "height": 844})

    def url(route, *args):
        return live_server.url + reverse(route, args=[school.slug, *args])

    sign_in(page, live_server, user)
    assert page.goto(url("school_leads")).status == 200
    set_flags(page, live_server, operator, school, {**school.feature_flags, "leads_enabled": False})
    page.goto(url("school_lead_form") + "?embed=1")
    page.locator("[name=name]").fill("Synthetic Inquiry")
    page.locator("[name=email]").fill("inquiry@example.invalid")
    page.locator("button[type=submit]").click()
    expect(page.get_by_text("Request received!")).to_be_visible()
    lead = db_call(lambda: Lead.objects.get(school=school))
    sign_in(page, live_server, user)
    page.goto(url("school_dashboard"))
    expect(page.get_by_text("Lead Management is off")).to_be_visible()
    expect(page.get_by_text("Review plan")).to_be_visible()
    expect(page.get_by_text(lead.name)).to_have_count(0)
    assert_fits(page)
    page.screenshot(path=f"test-results/browser/restricted-dashboard-{width}.png")
    page.goto(url("school_broadcast"))
    page.get_by_role("button", name="Choose audience").click()
    expect(page.locator("#src-subs")).to_be_visible()
    expect(page.locator("#src-leads")).to_have_count(0)
    assert_fits(page)
    page.screenshot(path=f"test-results/browser/restricted-broadcast-{width}.png")
    detail = url("school_lead_detail", lead.pk)
    assert page.goto(detail).status == 403
    set_flags(page, live_server, operator, school, school.feature_flags)
    sign_in(page, live_server, user)
    assert page.goto(detail).status == 200
    expect(page.get_by_text(lead.name, exact=True).first).to_be_visible()
    assert db_call(lambda: Lead.objects.filter(school=school).count()) == 1
