"""Operator audit settings, attribution and drill-down on desktop and touch."""
import os
from unittest.mock import Mock, patch

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.models import AdminAuditLog, OpsError, OpsIncident, School
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


def seed(demo):
    operator = User.objects.create_superuser("audit_operator", "", "local-only")
    school = School.objects.create(slug="audit-school", display_name="Audit School", is_demo=demo)
    AdminAuditLog.objects.create(action="change", object_repr="Scheduled check", actor_type="scheduled",
                                 extra={"school_id": school.pk, "name": "square_connection_verified"})
    import uuid
    OpsError.objects.create(fingerprint="browser", environment="demo" if demo else "production",
                            school=school, reference=uuid.uuid4(), summary="Request failed",
                            source="django.request.log_response", severity="Error")
    return operator, school


@pytest.mark.parametrize("width,browser_page", [(1440, False), (390, True)], indirect=["browser_page"])
def test_diagnostics_school_selection(live_server, browser_page, width, settings):
    settings.ANTHROPIC_API_KEY = "synthetic"
    operator, school = db_call(lambda: seed(True))
    db_call(lambda: OpsIncident.objects.create(affected_school=school, title="School incident",
                                              occurred_at=timezone.now()))
    page = browser_page
    page.set_viewport_size({"width": width, "height": 900})
    sign_in(page, live_server, operator)
    page.goto(live_server.url + reverse("ops_diagnostics"))
    submit = page.get_by_role("button", name="Analyze with Claude")
    with patch("anthropic.Anthropic") as fake:
        create = fake.return_value.messages.create
        create.return_value.content = [Mock(text="Synthetic diagnosis")]
        submit.click()
        expect(page.get_by_text("Paste something to analyze first.")).to_be_visible()
        fake.assert_not_called()
        page.locator("#input-text").fill("Example log")
        submit.click()
        expect(page.locator("#analysis-output")).to_have_text("Synthetic diagnosis")
        expect(page.get_by_text("School incident")).to_have_count(0)
        assert create.call_args.kwargs["messages"][0]["content"] == "Example log"
        page.locator("#affected-school").select_option(str(school.pk))
        create.side_effect = RuntimeError("Internal detail")
        submit.click()
        expect(page.get_by_text("Analysis is unavailable. Please try again later.")).to_be_visible()
        expect(page.get_by_text("School incident")).to_be_visible()
        expect(page.locator("#affected-school")).to_have_value(str(school.pk))
        expect(page.locator("body")).not_to_contain_text("Internal detail")
        assert "School incident" in create.call_args.kwargs["messages"][0]["content"]
        assert create.call_count == 2
        assert_fits(page)


@pytest.mark.parametrize("browser_page", [True], indirect=True)
def test_first_tap_with_slow_disclosure_script(live_server, browser_page):
    operator, _ = db_call(lambda: seed(True))
    page = browser_page
    page.set_viewport_size({"width": 390, "height": 844})
    sign_in(page, live_server, operator)
    # Hold only the shared handler. Its controls must not be clickable before it runs.
    pending = []
    script = live_server.url + "/static/pontora/disclosure.js"
    page.route(script, lambda route: pending.append(route))
    with page.expect_request(script):
        page.goto(live_server.url + reverse("ops_errors"), wait_until="commit")
    loader = page.locator('script[src$="/pontora/disclosure.js"]')
    try:
        expect(loader).to_have_count(1)
        assert not loader.evaluate("node => node.defer || node.async")
        expect(page.locator("[data-pt-toggle]")).to_have_count(0)
    finally:
        for route in pending:
            route.continue_()
    details = page.get_by_role("button", name="Details for Request failed")
    details.tap()
    expect(details).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_text("Latest reference")).to_be_visible()
    menu = page.get_by_role("button", name="Open navigation")
    menu.tap()
    expect(menu).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(menu).to_have_attribute("aria-expanded", "false")
    expect(menu).to_be_focused()


@pytest.mark.parametrize("width,height,demo,browser_page", [
    (1440, 900, False, False), (390, 844, True, True),
    (768, 1024, True, True), (1024, 768, False, True),
], indirect=["browser_page"])
def test_operator_audit_level_and_details(live_server, browser_page, width, height, demo):
    operator, school = db_call(lambda: seed(demo))
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, operator)
    page.goto(live_server.url + reverse("ops_school_detail", args=[school.slug]))
    level = page.locator("#audit-level")
    expect(level).to_have_value("standard")
    assert_fits(page)
    assert_accessible(page, '[aria-labelledby="tracking-title"]')
    level.select_option("essential")
    with page.expect_navigation():
        page.get_by_role("button", name="Save level").click()
    page.reload()
    expect(level).to_have_value("essential")
    page.goto(live_server.url + reverse("ops_audit_log"))
    expect(page.locator("#audit-table")).to_contain_text("Scheduled check")
    page.locator("#audit-source").select_option("staff")
    with page.expect_navigation():
        page.get_by_role("button", name="Filter", exact=True).click()
    assert_fits(page)
    table = page.locator("#audit-table")
    expect(table).not_to_contain_text("Scheduled check")
    expect(table.locator("thead")).not_to_contain_text("IP")
    expect(table).to_contain_text(operator.username)
    table.get_by_role("button", name="Details for").first.click()
    expect(table.locator("del").first).to_have_text("standard")
    expect(table.locator("ins").first).to_have_text("essential")
    assert_fits(page)
    assert_accessible(page, "#audit-table")
    page.get_by_role("link", name="Errors", exact=True).click()
    page.get_by_role("button", name="Details for Request failed").click()
    expect(page.get_by_text("Latest reference")).to_be_visible()
    assert_fits(page)
    assert_accessible(page)
    with page.expect_navigation():
        page.get_by_role("button", name="Mark resolved").click()
    expect(page.get_by_text("No matching errors")).to_be_visible()
    page.locator("#state").select_option("resolved")
    with page.expect_navigation():
        page.get_by_role("button", name="Filter", exact=True).click()
    expect(page.locator("table")).to_contain_text("Resolved")
