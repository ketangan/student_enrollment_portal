import os

import pytest
from playwright.sync_api import expect

from scheduling.models import WorkshopRequest, Reservation
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, session, url
from testing.browser import db_call, sign_in, assert_fits

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser release stage')]


@pytest.mark.parametrize('width', [1440, 390])
def test_class_request_to_staff_reservation(school_workspace, live_server, browser_page, width):
    s, page = school_workspace, browser_page
    def prepare():
        s.profile.native_reservations_enabled = True
        s.profile.save()
        return session(s)
    group = db_call(prepare)
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(live_server.url + url(s, 'workshop_request', pk=group.pk))
    page.locator('[name=purchaser_name]').fill('Class Parent')
    page.locator('[name=purchaser_email]').fill('class-browser@example.invalid')
    page.locator('[name=participants-0-name]').fill('Class Student')
    assert_fits(page)
    page.get_by_role('button', name='Submit request', exact=True).click()
    expect(page.get_by_role('heading', name='Request received', exact=True)).to_be_visible()
    source = db_call(lambda: WorkshopRequest.objects.get(session=group))
    assert source.purchaser_email == 'class-browser@example.invalid'
    assert not db_call(lambda: Reservation.objects.filter(workshop_request=source).exists())
    sign_in(page, live_server, s.user)
    page.goto(live_server.url + url(s, 'request_detail', public_id=source.public_id))
    page.get_by_role('link', name='Create reservation', exact=True).click()
    page.locator('[name=total]').fill('0')
    page.locator('[name=deposit]').fill('0')
    page.locator('[name=confirm]').check()
    page.get_by_role('button', name='Create reservation', exact=True).click()
    expect(page.locator('main')).to_contain_text('Class Parent')
    reservation = db_call(lambda: Reservation.objects.get(workshop_request=source))
    assert reservation.quantity == 1 and reservation.state == 'confirmed'
    assert_fits(page)
