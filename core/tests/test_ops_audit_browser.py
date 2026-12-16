"""Operator audit settings, attribution and drill-down on desktop and touch."""
import os

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from playwright.sync_api import expect

from core.models import AdminAuditLog, OpsError, School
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
    # The disclosure listener is deferred; visible markup alone isn't ready for clicks.
    page.wait_for_url(live_server.url + reverse("ops_errors"), wait_until="load")
    details = page.get_by_role("button", name="Details for Request failed")
    details.click()
    expect(details).to_have_attribute("aria-expanded", "true")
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
