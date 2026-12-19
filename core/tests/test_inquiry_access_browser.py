"""The configured Enrollment Request Demo journey, with synthetic records only."""
import json
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import DraftSubmission, Lead
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, UserFactory
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


def set_flags(page, live_server, operator, school, flags):
    sign_in(page, live_server, operator)
    page.goto(live_server.url + reverse("ops_school_detail", args=[school.slug]))
    page.locator("#id_feature_flags").fill(json.dumps(flags))
    with page.expect_navigation():
        page.get_by_role("button", name="Save changes", exact=True).click()
    assert db_call(lambda: type(school).objects.get(pk=school.pk).feature_flags) == flags
    page.context.clear_cookies()


@pytest.mark.parametrize("width", [1280, 390])
def test_school_email_stop(live_server, browser_page, mailoutbox, width):
    school = db_call(lambda: SchoolFactory(slug="enrollment-request-demo", plan="pro"))
    operator = db_call(lambda: UserFactory(is_staff=True, is_superuser=True))
    page = browser_page
    page.set_viewport_size({"width": width, "height": 844})
    for enabled in (False, True):
        set_flags(page, live_server, operator, school, {"email_notifications_enabled": enabled})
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
