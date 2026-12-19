"""The legacy editor cannot switch scheduling. Exercise both states with synthetic fixtures only."""
import os
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.models import School
from scheduling.models import Location, Offering, SchedulingMembership, SchedulingProfile, Session, WorkshopRequest
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


SIZES = [(1280, 900), (390, 844), (768, 1024), (1024, 768)]


@pytest.mark.parametrize("width,height", SIZES)
@pytest.mark.parametrize("enabled", [False, True])
def test_operator_sees_status_not_switch(admin_user, booking_profile, live_server, quiet_browser_page,
                                         width, height, enabled):
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    db_call(lambda: SchedulingProfile.objects.filter(pk=booking_profile.pk).update(enabled=enabled))
    sign_in(page, live_server, admin_user)
    page.goto(live_server.url + reverse("admin:scheduling_schedulingprofile_change", args=[booking_profile.pk]))
    expect(page.locator(".field-enabled .readonly img")).to_have_attribute("alt", str(enabled))
    expect(page.locator("[name=enabled], [name=school], .deletelink")).to_have_count(0)
    assert_fits(page)
    page.screenshot(path=f"test-results/browser/profile-status-{width}-{enabled}.png", full_page=True)
    page.locator("#id_trial_fee_cents").fill("4500")
    with page.expect_navigation():
        page.locator("[name=_save]").tap()
    db_call(booking_profile.refresh_from_db)
    assert booking_profile.trial_fee_cents == 4500
    assert booking_profile.enabled is enabled


@pytest.mark.parametrize("width,height", SIZES)
def test_new_profile_starts_off(admin_user, live_server, quiet_browser_page, width, height):
    school = db_call(lambda: School.objects.create(slug="new-studio", display_name="New Studio"))
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, admin_user)
    url = live_server.url + reverse("admin:scheduling_schedulingprofile_add")
    assert page.goto(url).status == 200
    expect(page.locator("[name=enabled]")).to_have_count(0)
    assert_fits(page)
    page.screenshot(path=f"test-results/browser/profile-add-{width}.png", full_page=True)
    page.locator("[name=school]").fill(str(school.pk))
    with page.expect_navigation():
        page.locator("[name=_save]").tap()
    assert not db_call(lambda: SchedulingProfile.objects.get(school=school).enabled)


@pytest.mark.parametrize("width,height", SIZES)
def test_stale_profile_form(admin_user, booking_profile, live_server, quiet_browser_page, width, height):
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, admin_user)
    url = live_server.url + reverse("admin:scheduling_schedulingprofile_change", args=[booking_profile.pk])
    assert page.goto(url).status == 200
    status = page.locator(".field-enabled .readonly img")
    expect(status).to_have_attribute("alt", "True")
    page.locator("#id_trial_fee_cents").fill("3500")
    db_call(lambda: SchedulingProfile.objects.filter(pk=booking_profile.pk).update(enabled=False))
    with page.expect_navigation():
        page.locator("[name=_save]").tap()
    db_call(booking_profile.refresh_from_db)
    assert booking_profile.trial_fee_cents == 3500
    assert not booking_profile.enabled
    assert page.goto(url).status == 200
    expect(status).to_have_attribute("alt", "False")
    assert_fits(page)


@pytest.mark.parametrize("width,height", SIZES)
def test_scheduling_round_trip(booking_member, live_server, quiet_browser_page, width, height):
    profile = booking_member.profile
    slug = profile.school.slug

    def seed_session():
        location = Location.objects.create(profile=profile, name="Main")
        offering = Offering.objects.create(location=location, name="Weekend workshop",
                                           is_published=True, accepts_requests=True)
        start = timezone.now() + timedelta(days=7)
        return Session.objects.create(offering=offering, starts_at=start, ends_at=start + timedelta(hours=1),
                                      capacity=6, is_published=True)

    session = db_call(seed_session)
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    workspace = live_server.url + reverse("scheduling:workspace", args=[slug])
    request_url = live_server.url + reverse("scheduling:workshop_request", args=[slug, session.pk])

    def fill_request():
        assert page.goto(request_url).status == 200
        assert_fits(page)
        page.locator("[name=purchaser_name]").fill("Synthetic Customer")
        page.locator("[name=purchaser_email]").fill("workshop@example.invalid")
        page.locator("[name=participants-0-name]").fill("Test Participant")

    def switch_fixture(enabled):
        # No production writer until Phase 2d. Change only this test's profile.
        db_call(lambda: SchedulingProfile.objects.filter(pk=profile.pk).update(enabled=enabled))

    sign_in(page, live_server, booking_member.user)
    assert page.goto(workspace).status == 200
    assert_fits(page)
    page.context.clear_cookies()
    fill_request()
    submit = page.get_by_role("button", name="Submit request")
    submit.tap()
    expect(page.get_by_role("heading", name="Request received")).to_be_visible()
    assert_fits(page)
    receipt = page.url
    original = db_call(lambda: WorkshopRequest.objects.values().get(session=session))
    fill_request()
    switch_fixture(False)
    with page.expect_response(lambda response: response.url == request_url and response.request.method == "POST") as post:
        submit.tap()
    assert post.value.status == 404
    for url in (request_url, receipt):
        assert page.goto(url).status == 404
    switch_fixture(True)
    for url in (request_url, receipt):
        assert page.goto(url).status == 200
        assert_fits(page)
    expect(page.get_by_text(str(original["public_id"]))).to_be_visible()
    assert db_call(lambda: WorkshopRequest.objects.values().get(session=session)) == original


@pytest.mark.parametrize("width,height", SIZES)
def test_other_profile_keeps_access(booking_member, live_server, quiet_browser_page, width, height):
    profile = booking_member.profile

    def second_studio():
        school = School.objects.create(slug="studio-two", display_name="Second Studio")
        other = SchedulingProfile.objects.create(school=school, enabled=True)
        SchedulingMembership.objects.create(profile=other, user=booking_member.user, role="owner")
        return school.slug

    other_slug = db_call(second_studio)
    page = quiet_browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, booking_member.user)
    for enabled in (True, False, True):
        db_call(lambda: SchedulingProfile.objects.filter(pk=profile.pk).update(enabled=enabled))
        for slug, status in [(profile.school.slug, 200 if enabled else 404), (other_slug, 200)]:
            assert page.goto(live_server.url + reverse("scheduling:workspace", args=[slug])).status == status
            if status == 200:
                assert_fits(page)
    assert db_call(lambda: SchedulingProfile.objects.get(school__slug=other_slug).enabled)
