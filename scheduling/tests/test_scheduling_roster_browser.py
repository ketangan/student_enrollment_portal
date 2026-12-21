"""A studio can keep its class register without an admissions workflow."""
import os
from pathlib import Path

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import SchoolAdminMembership, Submission
from scheduling.lesson_models import LessonHousehold, LessonStudent
from scheduling.models import RequestParticipant, Session
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_scheduling_roster import studio
from scheduling.tests.test_unified_program_catalog import catalog
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_studio_customer_to_class(studio, live_server, browser_page, mailoutbox, width, height):
    s, page = studio, browser_page
    s.policy.update(compact_schedule=True, single_location=True)
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, s.user)
    schedule = live_server.url + url(s, "school_schedule") + "?view=calendar&range=week&date=2030-01-07"
    page.goto(schedule)
    assert_fits(page)
    page.get_by_role("link", name="Students", exact=True).tap()
    page.get_by_role("link", name="Add contact").tap()
    page.locator("main [name=name]").fill("Kim Lee")
    page.locator("main [name=email]").fill("kim@example.invalid")
    page.get_by_role("button", name="Save", exact=True).tap()
    page.get_by_role("link", name="Add student").tap()
    page.locator("main [name=household]").select_option(label="Kim Lee")
    page.locator("main [name=name]").fill("Jo Lee")
    page.get_by_role("button", name="Save", exact=True).tap()
    expect(page.get_by_role("link", name="Edit Jo Lee")).to_be_visible()
    assert_fits(page)
    student = db_call(lambda: LessonStudent.objects.get(household__profile=s.profile, name="Jo Lee"))

    page.goto(schedule)
    page.locator("#calendar-add-session").tap()
    page.locator('a[data-calendar-popup][href*="/sessions/group/new/"]').tap()
    modal = page.get_by_role("dialog")
    expect(modal.get_by_role("heading", name="New group session")).to_be_visible()
    modal.locator("[name=name]").fill("Beginner class")
    modal.locator("[name=capacity]").fill("2")
    modal.locator("#session-student-query").fill("kim@")
    modal.get_by_role("button", name="Jo Lee kim@example.invalid").tap()
    expect(modal.locator("[data-group-count]")).to_contain_text("1 of 2")
    expect(modal.locator("[data-show-students]")).to_have_text("Show students not in this class (1)")
    expect(modal.locator("[data-student-results]")).to_be_hidden()
    modal.locator("#session-student-query").fill("family@")
    modal.locator("[data-student-results] button").tap()
    expect(modal.locator("[data-group-count]")).to_contain_text("2 of 2")
    output = Path(os.environ.get("PONTORA_BROWSER_OUTPUT", "test-results/browser"))
    modal.screenshot(path=output / f"studio-selection-{width}.png")
    modal.locator("[name=first_date]").fill("2030-01-07")
    modal.locator("[name=start_time]").fill("10:00")
    modal.locator("[name=teacher]").select_option(str(s.teacher.pk))
    modal.locator("[name=room]").select_option(str(s.room.pk))
    modal.locator("[name=repeats]").select_option("weekly")
    modal.locator("[name=last_date]").fill("2030-01-21")
    expect(modal.locator("[data-session-count]")).to_contain_text("3 sessions")
    assert_fits(page)
    modal.screenshot(path=output / f"studio-roster-{width}.png")
    modal.locator("[data-save-session]").tap()
    expect(modal).to_be_hidden()
    assert db_call(lambda: RequestParticipant.objects.filter(student=student).count()) == 3
    first, middle, last = db_call(lambda: list(Session.objects.filter(teacher=s.teacher).order_by("starts_at")))
    assert first.series_id and first.series_id == middle.series_id == last.series_id

    def counts():
        return [item.reservations.filter(state="confirmed").count() for item in (first, middle, last)]

    assert db_call(counts) == [2, 2, 2]
    page.goto(schedule.replace("view=calendar", "view=list"))
    page.locator(f'[data-calendar-event-id="session-{first.pk}"] [data-session-editor-url]').first.tap()
    expect(modal.locator("[data-group-roster]")).to_contain_text("Jo Lee")
    modal.get_by_role("button", name="Remove Jo Lee").tap()
    modal.locator("[data-save-session]").tap()
    expect(modal).to_be_hidden()
    page.reload()
    page.locator(f'[data-calendar-event-id="session-{first.pk}"] [data-session-editor-url]').first.tap()
    expect(modal.locator("[data-group-count]")).to_contain_text("1 of 2")
    expect(modal.locator("[data-group-roster]")).not_to_contain_text("Jo Lee")
    assert db_call(counts) == [1, 2, 2]
    assert db_call(lambda: first.reservations.filter(state="canceled").count()) == 1
    assert db_call(lambda: LessonHousehold.objects.filter(profile=s.profile, email="kim@example.invalid").count()) == 1
    assert db_call(lambda: LessonStudent.objects.filter(household_id=student.household_id).count()) == 1
    denied = page.request.get(live_server.url + reverse("school_submissions", args=[s.slug]), max_redirects=0)
    assert denied.status in (403, 404)
    assert not db_call(Submission.objects.exists) and not mailoutbox


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_enrolled_picker_stays_program_filtered(studio, live_server, browser_page, width, height):
    s, page = studio, browser_page
    s.policy.update(compact_schedule=True, single_location=True)
    s.config.raw["scheduling"]["workflows"].pop("group_roster")

    def setup():
        s.user.is_staff = True
        s.user.save()
        SchoolAdminMembership.objects.create(school=s.profile.school, user=s.user, role="editor")
        Submission.objects.create(school=s.profile.school, program=s.service.program, status="Enrolled",
            data={"student_first_name": "Casey", "guardian_email": "casey@example.invalid"})
        Submission.objects.create(school=s.profile.school, status="Enrolled", data={"student_first_name": "Other"})

    db_call(setup)
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + url(s, "school_schedule") + "?view=calendar")
    page.locator("#calendar-add-session").tap()
    page.locator('a[data-calendar-popup][href*="/sessions/group/new/"]').tap()
    modal = page.get_by_role("dialog")
    expect(modal.locator("h3", has_text="Enrolled students")).to_be_visible()
    show = modal.locator("[data-show-students]")
    expect(show).to_contain_text("students not in this class (1)")
    show.tap()
    results = modal.locator("[data-student-results] button")
    expect(results).to_have_count(1)
    expect(results).to_contain_text("Casey")
    assert_fits(page)
    output = Path(os.environ.get("PONTORA_BROWSER_OUTPUT", "test-results/browser"))
    modal.screenshot(path=output / f"enrolled-selection-{width}.png")
