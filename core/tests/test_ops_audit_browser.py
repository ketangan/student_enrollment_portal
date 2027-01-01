"""Operator audit settings, attribution and drill-down on desktop and touch."""
import os
from unittest.mock import Mock, patch

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.models import AdminAuditLog, OpsError, OpsIncident, School, SchoolAdminMembership, Submission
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


@pytest.mark.parametrize("width,height,browser_page", [
    (1440, 900, False), (390, 844, True), (768, 1024, True), (1024, 768, True),
], indirect=["browser_page"])
def test_routine_views_and_login_history(live_server, browser_page, width, height):
    from core.services.demo_access import generate_demo_link

    def prepare():
        operator, school = seed(True)
        school.activity_tracking_enabled = True
        school.save()
        staff = User.objects.create_user("fixture-admin", password="local-only", is_staff=True)
        SchoolAdminMembership.objects.create(user=staff, school=school, role="owner")
        old = generate_demo_link(school, operator)
        current = generate_demo_link(school, operator)
        return operator, school, staff, old, current

    operator, school, staff, old, current = db_call(prepare)
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    page.goto(live_server.url + reverse("demo_access", args=[old.token]))
    assert page.goto(live_server.url + reverse("demo_access", args=[current.token])).status == 200
    url = live_server.url + reverse("school_submissions", args=[school.slug])
    requests = []
    page.on("request", lambda req: requests.append(req.url) if req.url.split("?")[0] == url else None)
    assert page.goto(url, wait_until="networkidle").status == 200
    assert requests == [url]
    page.locator("#submission-search").fill("Fictional")
    with page.expect_navigation():
        page.locator("#submission-search").press("Enter")
    page.reload(wait_until="networkidle")
    assert len(requests) == 3
    assert db_call(lambda: AdminAuditLog.objects.filter(extra__page="submissions_list").count()) == 3
    # Include a missing address on the newest request as well as different peers.
    def vary_addresses():
        visits = AdminAuditLog.objects.filter(extra__page="submissions_list").order_by("-created_at", "-pk")
        for visit, address in zip(visits, (None, "2001:db8::42")):
            visit.ip_address = address
            visit.save(update_fields=["ip_address"])

    db_call(vary_addresses)

    sign_in(page, live_server, operator)
    page.goto(live_server.url + reverse("ops_user_detail", args=[staff.pk]))
    history = page.get_by_role("region", name="Login history").first
    expect(history).to_contain_text("Expired or revoked")
    expect(history).to_contain_text("Signed in")
    expect(history).to_contain_text("One-click")
    assert_fits(page)
    assert_accessible(page, '[aria-labelledby="logins-title"]')
    page.goto(live_server.url + reverse("ops_audit_log"))
    table = page.locator("#audit-table")
    expect(page.get_by_role("link", name="Clear filters")).to_have_count(0)
    expect(table).to_contain_text("One-click login failed")
    row = table.get_by_role("row").filter(has_text="Viewed submissions list")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("\u00d73")
    details = row.get_by_role("button")
    if width == 1440:
        details.press("Enter")
    else:
        details.tap()
    expect(details).to_have_attribute("aria-expanded", "true")
    expect(table.locator("time:visible")).to_have_count(3)
    expect(table.get_by_text("View times and recorded IPs", exact=True)).to_be_visible()
    expect(table.get_by_text("Not recorded", exact=True)).to_be_visible()
    expect(table.get_by_text("2001:db8::42", exact=True)).to_be_visible()
    assert_fits(page)
    assert_accessible(page, "#audit-table")
    page.get_by_role("link", name="Hide routine views").click()
    expect(table).not_to_contain_text("Viewed submissions list")
    page.get_by_role("button", name="Filter", exact=True).click()
    expect(table).not_to_contain_text("Viewed submissions list")
    page.get_by_role("link", name="Show routine views").click()
    expect(row).to_contain_text("\u00d73")
    page.get_by_role("link", name="Page views only").click()
    expect(table).to_contain_text("Viewed submissions list")
    expect(table).not_to_contain_text("One-click login")
    page.get_by_role("link", name="Hide routine views").click()
    expect(table).not_to_contain_text("Viewed submissions list")
    expect(table).to_contain_text("One-click login failed")
    page.get_by_role("link", name="Clear filters").click()
    expect(row).to_contain_text("\u00d73")

    def add_detail():
        item = Submission.objects.create(school=school, school_submission_number=61)
        AdminAuditLog.objects.create(actor=staff, action="action", model_label="core.school",
            object_id=str(school.pk), extra={"name": "page_view", "page": "submission_detail",
                                            "student": "Private Student", "submission_id": item.pk})
        return item.pk, item.public_id

    item_id, application_id = db_call(add_detail)
    page.locator("#audit-school").select_option(school.slug)
    with page.expect_navigation():
        page.get_by_role("button", name="Filter", exact=True).click()
    page.get_by_role("link", name="Page views only").click()
    expect(page.locator("#audit-school")).to_have_value(school.slug)
    expect(table).not_to_contain_text("One-click login")
    expect(table.get_by_text("Private Student", exact=True)).not_to_be_visible()
    link = table.get_by_role("link", name="Submission #61", exact=True)
    expect(link).to_have_attribute("href", reverse("school_submission_detail", args=[school.slug, item_id]))
    detail = table.get_by_role("row").filter(has=page.get_by_role("link", name="Submission #61", exact=True))
    expect(detail).to_contain_text("Viewed details")
    expect(detail).to_contain_text(school.display_name)
    region = page.get_by_role("region", name="Audit entries")
    assert region.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    detail.get_by_role("button").click()
    expect(table.get_by_text(application_id, exact=True)).to_be_visible()
    assert region.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert_fits(page)
    if width == 1440:
        link.press("Enter")
    else:
        link.tap()
    expect(page).to_have_url(live_server.url + reverse("school_submission_detail", args=[school.slug, item_id]))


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
