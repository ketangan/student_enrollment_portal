import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from scheduling.tests.test_inventory import stock, url, reserve
from scheduling.tests.test_inventory_control import switch
from testing.browser import sign_in, db_call, assert_fits, assert_accessible

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")]


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_inventory_mode_repeat_switch(stock, live_server, browser_page, width, height):
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    sign_in(page, live_server, stock.user)
    db_call(lambda: type(stock.location).objects.create(profile=stock.profile,
        name="Manual studio", enforce_inventory=False))
    page.goto(live_server.url + url(stock, "settings") + "?location=")
    expect(page.get_by_role("link", name="Review Manual studio")).to_be_visible()
    expect(page.get_by_role("button", name="Turn off", exact=True)).to_have_count(0)
    assert_fits(page)
    output = Path(os.environ.get("PONTORA_BROWSER_OUTPUT", "test-results/browser"))
    page.screenshot(path=str(output / f"all-stock-{width}.png"), full_page=True)
    page.goto(live_server.url + url(stock, "settings") + f"?location={stock.location.pk}")
    dialog = page.locator("#stock-control-dialog")
    for iteration in range(3):
        page.get_by_role("button", name="Turn off", exact=True).tap()
        expect(dialog).to_be_visible()
        expect(dialog.get_by_role("button", name="Keep stock checks on")).to_be_focused()
        assert_accessible(page)
        if iteration == 0:
            page.screenshot(path=str(output / f"turn-off-{width}.png"), full_page=True)
            dialog.get_by_role("button", name="Keep stock checks on").tap()
            expect(dialog).not_to_be_visible()
            assert db_call(lambda: type(stock.location).objects.get(pk=stock.location.pk).enforce_inventory)
            page.get_by_role("button", name="Turn off", exact=True).tap()
        with page.expect_navigation(wait_until="load"):
            dialog.get_by_role("button", name="Turn off stock checks", exact=True).tap()
        expect(page.get_by_text("Not checked", exact=True)).to_be_visible()
        assert not db_call(lambda: type(stock.location).objects.get(pk=stock.location.pk).enforce_inventory)
        assert_fits(page)
        assert_accessible(page)
        page.screenshot(path=str(output / f"manual-stock-{width}-{iteration}.png"), full_page=True)
        page.get_by_role("button", name="Turn on", exact=True).tap()
        sizes = dialog.locator("#stock-control-form > p, .pt-check > span").evaluate_all(
            "elements => elements.map(el => getComputedStyle(el).fontSize)")
        assert sizes == ["14px", "14px", "14px"]
        submit = dialog.get_by_role("button", name="Turn on stock checks", exact=True)
        expect(submit).to_be_disabled()
        page.screenshot(path=str(output / f"turn-on-{width}.png"), full_page=True)
        dialog.get_by_role("checkbox").check()
        expect(submit).to_be_enabled()
        if iteration == 0:
            dialog.get_by_role("button", name="Cancel", exact=True).tap()
            assert not db_call(lambda: type(stock.location).objects.get(pk=stock.location.pk).enforce_inventory)
            page.get_by_role("button", name="Turn on", exact=True).tap()
        with page.expect_navigation(wait_until="load"):
            submit.tap()
        assert db_call(lambda: type(stock.location).objects.get(pk=stock.location.pk).enforce_inventory)
        expect(page.get_by_text("Not checked", exact=True)).to_have_count(0)
        assert_fits(page)
        assert_accessible(page)
    page.screenshot(path=str(output / f"enforced-stock-{width}.png"), full_page=True)


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_blocked_dialog_reopens_and_retries(stock, live_server, browser_page, width, height):
    from scheduling.models import StockAllocation
    page = browser_page
    page.set_viewport_size({"width": width, "height": height})
    db_call(lambda: switch(stock, False))
    bookings = [db_call(lambda: reserve(stock, 3)) for _ in range(3)]
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, "settings") + f"?location={stock.location.pk}")
    page.get_by_role("button", name="Turn on", exact=True).tap()
    dialog = page.locator("#stock-control-dialog")
    dialog.get_by_role("checkbox").check()
    with page.expect_navigation(wait_until="load"):
        dialog.get_by_role("button", name="Turn on stock checks", exact=True).tap()
    expect(dialog).to_be_visible()
    expect(dialog.get_by_text("2 bookings need attention first", exact=True)).to_be_visible()
    expect(dialog.get_by_role("checkbox")).to_be_checked()
    expect(dialog.get_by_role("link", name="Open booking", exact=False)).to_have_count(2)
    for item in bookings[1:]:
        expect(dialog.get_by_role("link", name=f"Open booking {item.public_id}")).to_have_attribute(
            "href", f"/bookings/{stock.school.slug}/reservations/{item.public_id}/")
    assert db_call(lambda: StockAllocation.objects.count()) == 0
    assert_fits(page)
    assert_accessible(page)
    output = Path(os.environ.get("PONTORA_BROWSER_OUTPUT", "test-results/browser"))
    page.screenshot(path=str(output / f"blocked-stock-{width}.png"), full_page=True)
    def count_stock():
        stock.level.on_hand = 9
        stock.level.save()
    db_call(count_stock)
    with page.expect_navigation(wait_until="load"):
        dialog.get_by_role("button", name="Try again", exact=True).tap()
    expect(page.get_by_role("button", name="Turn off", exact=True)).to_be_visible()
    assert db_call(lambda: StockAllocation.objects.count()) == 3
