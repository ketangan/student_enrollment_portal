import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from scheduling.models import Location, Room
from scheduling.tests.test_inventory import stock, url
from testing.browser import sign_in, db_call, assert_fits, assert_accessible, assert_separate

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


def tap_navigation(page, control):
    # Touch actions do not wait for navigation: the next tap can hit the old
    # page or a link that moves while the replacement styles are loading.
    with page.expect_navigation(wait_until='load'):
        control.tap()


@pytest.mark.parametrize('iteration', [1, 2])
def test_shared_browser_keeps_each_test_context_isolated(browser_page, live_server, iteration):
    page = browser_page
    assert page.url == 'about:blank'
    assert page.context.cookies() == []
    page.context.add_cookies([{'name': 'isolation-check', 'value': str(iteration), 'url': live_server.url}])
    assert page.context.cookies()[0]['value'] == str(iteration)
    # Give Chromium a rendered frame for the fixture's final screenshot.
    # An untouched about:blank page may not have a capture surface in headless CI.
    page.set_content(f'<main>Isolated browser context {iteration}</main>')
    expect(page.get_by_role('main')).to_be_visible()


@pytest.mark.parametrize('width,height', [(1440, 900), (390, 844), (768, 1024), (1024, 768)])
def test_inline_location_and_room_workflow(stock, live_server, browser_page, width, height):
    page = browser_page
    output = Path(os.environ.get('PONTORA_BROWSER_OUTPUT', 'test-results/browser'))
    page.set_viewport_size({'width': width, 'height': height})
    sign_in(page, live_server, stock.user)
    page.goto(live_server.url + url(stock, 'locations'))
    tap_navigation(page, page.get_by_role('link', name='Add location', exact=True))
    expect(page.get_by_role('heading', name='New location', exact=True)).to_be_visible()
    name = page.get_by_label('Location name', exact=False)
    expect(name).to_be_focused()
    zone = page.get_by_label('Time zone', exact=False)
    expect(zone.locator('option')).to_have_count(11)
    expect(zone.locator('option:checked')).to_have_text('Pacific Time (Los Angeles)')
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=str(output / f'new-location-{width}.png'), full_page=True)
    tap_navigation(page, page.get_by_role('button', name='Add location', exact=True).last)
    expect(page.get_by_role('alert')).to_contain_text('Please correct')
    name.fill('Browser studio')
    page.get_by_label('Time zone', exact=False).select_option('America/Los_Angeles')
    tap_navigation(page, page.get_by_role('button', name='Add location', exact=True).last)
    expect(page.get_by_role('heading', name='Browser studio', exact=True)).to_be_visible()
    assert db_call(lambda: Location.objects.filter(profile=stock.profile, name='Browser studio').exists())
    group = page.locator('section[aria-labelledby^="location-"]').filter(has=page.get_by_role('heading', name='West studio', exact=True))
    tap_navigation(page, group.get_by_role('link', name='Edit location', exact=True))
    expect(page.get_by_label('Time zone', exact=False)).to_be_disabled()
    expect(page.get_by_role('cell', name='Room', exact=True)).to_be_visible()
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=str(output / f'edit-location-{width}.png'), full_page=True)
    page.get_by_label('Location name', exact=False).fill('Changed but cancelled')
    tap_navigation(page, page.get_by_role('link', name='Cancel', exact=True))
    expect(page.get_by_role('heading', name='West studio', exact=True)).to_be_visible()
    tap_navigation(page, page.get_by_role('link', name='Edit Room', exact=True))
    room_name = page.get_by_label('Room name', exact=True)
    capacity = page.get_by_label('Room capacity', exact=True)
    expect(room_name).to_be_focused()
    assert_separate(room_name, capacity)
    if width >= 601:
        heading = page.locator('table').filter(has=room_name).get_by_role('columnheader', name='Capacity')
        # Compare the text inset, not the padded table cell's outer edge.
        heading_x = heading.evaluate('(el) => el.getBoundingClientRect().x + parseFloat(getComputedStyle(el).paddingLeft)')
        assert abs(heading_x - capacity.bounding_box()['x']) < 5
    assert_fits(page)
    assert_accessible(page)
    page.screenshot(path=str(output / f'edit-room-{width}.png'), full_page=True)
    for control in (room_name, capacity, page.get_by_role('button', name='Save', exact=True)):
        assert control.bounding_box()['height'] >= 44
    room_name.fill('Updated room')
    capacity.fill('100')
    tap_navigation(page, page.get_by_role('button', name='Save', exact=True))
    expect(page.get_by_role('cell', name='Updated room', exact=True)).to_be_visible()
    assert db_call(lambda: Room.objects.get(pk=stock.room.pk).capacity) == 100
    page.reload()
    expect(page.get_by_role('cell', name='Updated room', exact=True)).to_be_visible()
    assert_fits(page)
    group = page.locator('section[aria-labelledby^="location-"]').filter(has=page.get_by_role('heading', name='West studio', exact=True))
    tap_navigation(page, group.get_by_role('link', name='Add room', exact=True))
    expect(page.get_by_label('Room name', exact=True)).to_be_focused()
    page.get_by_label('Room name', exact=True).fill('Discarded room')
    tap_navigation(page, page.get_by_role('link', name='Cancel', exact=True))
    assert not db_call(lambda: Room.objects.filter(name='Discarded room').exists())
    tap_navigation(page, group.get_by_role('link', name='Add room', exact=True))
    page.screenshot(path=str(output / f'add-room-clean-{width}.png'), full_page=True)
    tap_navigation(page, page.get_by_role('button', name='Save', exact=True))
    expect(page.get_by_role('alert')).to_contain_text('Please correct')
    # Retrying assertion: the error list is parsed before every stylesheet has applied (CI #377
    # read it in that gap and saw the table cell's inherited centring); first paint waits for them.
    expect(page.locator('.room-inline-form .errorlist').first).to_have_css('text-align', 'left')
    page.get_by_label('Room name', exact=True).fill('Added inline')
    page.get_by_label('Room capacity', exact=True).fill('6')
    assert_fits(page)
    assert_accessible(page)
    assert_separate(page.get_by_label('Room name', exact=True), page.get_by_label('Room capacity', exact=True))
    page.screenshot(path=str(output / f'add-room-{width}.png'), full_page=True)
    tap_navigation(page, page.get_by_role('button', name='Save', exact=True))
    expect(page.get_by_role('cell', name='Added inline', exact=True)).to_be_visible()
    assert db_call(lambda: Room.objects.get(name='Added inline').location_id) == stock.location.pk
    page.reload()
    expect(page.get_by_role('cell', name='Added inline', exact=True)).to_be_visible()
