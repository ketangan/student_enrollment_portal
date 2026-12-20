"""Synthetic school and workshop profiles. No hosted changes."""
import os

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, UserFactory
from scheduling.models import SchedulingProfile
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844), (768, 1024), (1024, 768)])
def test_prepare_workspace(admin_user, live_server, quiet_browser_page, width, height):
    school = db_call(lambda: SchoolFactory(slug="new-studio", display_name="New Studio", plan="pro"))
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, admin_user)
    target = live_server.url + reverse("ops_school_access", args=[school.slug])
    page.goto(target)
    expect(page.get_by_text("No scheduling profile.", exact=False)).to_be_visible()
    page.get_by_role("link", name="Edit access").tap()
    page.locator("#id_reason").select_option("review")
    page.locator("#id_prepare_scheduling").select_option("prepare")
    page.get_by_role("button", name="Review changes").tap()
    expect(page.get_by_text("Create an inactive workspace.", exact=False)).to_be_visible()
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=f"test-results/browser/prepare-review-{width}.png", full_page=True)
    with page.expect_navigation():
        page.get_by_role("button", name="Confirm changes").tap()
    expect(page.locator('dt:text-is("Workspace") + dd')).to_contain_text("Off.")
    expect(page.locator('dt:text-is("Inventory") + dd')).to_contain_text("Off.")
    expect(page.locator('dt:text-is("Grants") + dd')).to_contain_text("None")
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=f"test-results/browser/prepare-saved-{width}.png", full_page=True)
    assert page.goto(live_server.url + reverse("scheduling:public_schedule", args=[school.slug])).status == 404

    manager = db_call(lambda: SchoolAdminMembershipFactory(
        school=school, user=UserFactory(username="studio-manager")).user)
    workspace = live_server.url + reverse("scheduling:workspace", args=[school.slug])
    grants = live_server.url + reverse("ops_school_workflows", args=[school.slug])

    def add_scoped_member():
        profile = SchedulingProfile.objects.get(school=school)
        member = profile.memberships.create(user=UserFactory(username="studio-viewer"), all_locations=False)
        member.locations.add(profile.locations.create(name="North"))

    for state in ("first", "off", "restore"):
        active = state != "off"
        action = str(manager.pk) if state == "first" else ("on" if active else "off")
        sign_in(page, live_server, admin_user)
        page.goto(target + "?edit=1")
        page.locator("#id_reason").select_option("review")
        page.locator("#id_workspace").select_option(action)
        assert_fits(page)
        page.get_by_role("button", name="Review changes").tap()
        label = "Scheduling owner" if state == "first" else "Scheduling team"
        expect(page.locator(f'dt:text-is("{label}") + dd')).to_contain_text("studio-manager")
        if state != "first":
            expect(page.get_by_text("studio-viewer", exact=False)).to_contain_text("North")
        assert_fits(page)
        assert_accessible(page)
        expect(page.get_by_text("Inventory stays off.", exact=False)).to_be_visible()
        if active:
            wording = "Create the first scheduling membership." if state == "first" else "Restore existing access."
            expect(page.get_by_text(wording, exact=False)).to_be_visible()
        page.screenshot(path=f"test-results/browser/workspace-{state}-{width}.png", full_page=True)
        with page.expect_navigation():
            page.get_by_role("button", name="Confirm changes").press("Enter")
        expect(page.locator('dt:text-is("Workspace") + dd')).to_contain_text("Enabled" if active else "Off")
        link = page.get_by_role("link", name="Manage available features")
        if active:
            expect(link).to_have_attribute("href", reverse("ops_school_workflows", args=[school.slug]))
            assert_fits(page)
            assert_accessible(page)
            link.tap()
            expect(page.get_by_role("button", name="Save available features")).to_be_visible()
            assert_fits(page)
            assert_accessible(page)
            if state == "first":
                db_call(add_scoped_member)
            else:
                page.screenshot(path=f"test-results/browser/grants-{width}.png", full_page=True)
                page.get_by_text("Lessons", exact=True).tap()
                page.get_by_role("button", name="Save available features").tap()
                expect(page.locator('dt:text-is("Grants") + dd')).to_contain_text("Lessons")
                expect(page.locator('dt:text-is("Lessons") + dd')).to_contain_text("Off")
        else:
            expect(link).to_have_count(0)
        sign_in(page, live_server, manager)
        assert page.goto(workspace).status == (200 if active else 404)
        assert page.goto(grants).status == 404
        assert page.goto(live_server.url + reverse("scheduling:public_schedule", args=[school.slug])).status == 404


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844), (768, 1024), (1024, 768)])
def test_invalid_workflow_grant(admin_user, live_server, browser_page, width, height, mailoutbox):
    profile = db_call(lambda: SchedulingProfile.objects.create(school=SchoolFactory(plan="pro"), enabled=True))
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, admin_user)
    url = live_server.url + reverse("ops_school_workflows", args=[profile.school.slug])
    assert page.goto(url).status == 200
    page.get_by_text("Group lessons", exact=True).tap()
    with page.expect_response(lambda r: r.url == url and r.request.method == "POST") as response:
        page.get_by_role("button", name="Save available features").tap()
    assert response.value.status == 400
    expect(page.get_by_text("Group lessons requires", exact=False)).to_be_visible()
    expect(page.get_by_role("checkbox", name="Group lessons")).to_be_checked()
    assert_fits(page)
    assert_accessible(page)
    db_call(profile.refresh_from_db)
    assert not profile.capabilities and not mailoutbox


@pytest.mark.parametrize("width,height,browser_page,workshop", [
    (1280, 900, False, False), (390, 844, True, False), (1280, 900, False, True),
    (390, 844, True, True), (768, 1024, True, True), (1024, 768, True, True),
], indirect=["browser_page"])
def test_access_review(live_server, browser_page, width, height, workshop, mailoutbox):
    def seed():
        school = SchoolFactory(slug="workshop-test" if workshop else "enrollment-request-demo",
                               display_name="Workshop Test" if workshop else "Enrollment Request Demo",
                               plan="pro", feature_flags={"reports_enabled": False, "opaque": {"private": 123}})
        if workshop:
            SchedulingProfile.objects.create(school=school, enabled=True, calendar_enabled=True,
                                             capabilities=["workshops", "reservations"])
        return UserFactory(is_superuser=True, is_staff=True), school

    operator, school = db_call(seed)
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, operator)
    page.goto(live_server.url + reverse("ops_school_detail", args=[school.slug]))
    page.get_by_role("link", name="School access", exact=True).click()
    expect(page.get_by_role("heading", name="School access")).to_be_visible()
    expect(page.get_by_role("row", name="Reports & Analytics")).to_contain_text("Off")
    expect(page.locator("main")).not_to_contain_text("opaque")
    if workshop:
        expect(page.get_by_text("Workshop calendar", exact=True)).to_be_visible()
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=f"test-results/browser/access-{school.slug}-{width}.png", full_page=True)
    assert page.locator(".pt-table-scroll").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.get_by_role("link", name="Edit access").click()
    assert_fits(page)
    assert_accessible(page)
    page.locator("#id_reason").select_option("review")
    page.locator("#id_reports_enabled").select_option("inherit")
    page.screenshot(path=f"test-results/browser/edit-access-{school.slug}-{width}.png", full_page=True)
    page.get_by_role("button", name="Review changes").click()
    expect(page.get_by_role("heading", name="Review changes")).to_be_visible()
    expect(page.locator("main")).to_contain_text("Off to On")
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=f"test-results/browser/preview-access-{school.slug}-{width}.png", full_page=True)

    def current():
        return type(school).objects.get(pk=school.pk).feature_flags

    assert db_call(current) == school.feature_flags
    if workshop:
        page.get_by_role("link", name="Cancel").click()
        assert db_call(current) == school.feature_flags
    else:
        stale = page.context.new_page()
        stale.goto(live_server.url + reverse("ops_school_access", args=[school.slug]) + "?edit=1")
        stale.locator("#id_reason").select_option("review")
        stale.locator("#id_status_enabled").select_option("off")
        stale.get_by_role("button", name="Review changes").click()
        expect(stale.get_by_role("button", name="Confirm changes")).to_be_visible()
        with page.expect_navigation():
            page.get_by_role("button", name="Confirm changes").press("Enter")
        stale.get_by_role("button", name="Confirm changes").click()
        expect(stale.get_by_text("School access changed.", exact=False)).to_be_visible()
        stale.close()
        assert db_call(current) == {"opaque": {"private": 123}}
    assert not mailoutbox
