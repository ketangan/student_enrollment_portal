"""School admin Reports in a real browser, with a mouse and on touch: every section filled."""
import os
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from core.models import Lead, LEAD_STATUS_NEW, SchoolProgram, SchoolSession, Submission
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory
from testing.browser import assert_accessible, assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]

SMALL_TARGETS = """min => [...document.querySelectorAll('main :is(a.pt-btn, a.pt-segment, button)')]
  .filter(el => el.checkVisibility() && el.getBoundingClientRect().height < min)
  .map(el => el.outerHTML.slice(0, 90))"""


def seed():
    school = SchoolFactory(slug='reports-browser', plan='pro', program_field_key='instrument')
    owner = SchoolAdminMembershipFactory(school=school, role='owner').user
    piano = SchoolProgram.objects.create(school=school, name='Piano', code='piano')
    violin = SchoolProgram.objects.create(school=school, name='Violin', code='violin')
    harp = SchoolProgram.objects.create(school=school, name='Harp', code='harp', is_active=False)
    fall = SchoolSession.objects.create(program=piano, name='Fall Tuesdays', code='fall')
    spring = SchoolSession.objects.create(program=piano, name='Spring Saturdays', code='spring', is_active=False)
    rows = [(piano, fall, 'Enrolled', 2), (piano, fall, 'Waitlisted', 3), (piano, spring, 'New', 4),
            (piano, spring, 'Declined', 5), (violin, None, 'Enrolled', 1), (violin, None, 'New', 9),
            (violin, None, 'Declined', 20), (harp, None, 'Enrolled', 6), (piano, fall, 'Enrolled', 40)]
    for program, session, status, days in rows:
        sub = Submission.objects.create(school=school, program=program, session=session, status=status,
                                        data={'instrument': program.name})
        Submission.objects.filter(pk=sub.pk).update(created_at=timezone.now() - timedelta(days=days))
    for n, source in enumerate(['website', 'website', 'referral', 'event']):
        lead = Lead.objects.create(school=school, name=f'Lead {n}', email=f'lead{n}@example.com',
                                   source=source, status=LEAD_STATUS_NEW)
        if n == 0:
            lead.converted_submission = Submission.objects.filter(school=school).first()
            lead.converted_at = timezone.now()
            lead.save(update_fields=['converted_submission', 'converted_at'])
    return school, owner


@pytest.mark.parametrize('width', [1280, 390])
@pytest.mark.parametrize('browser_page', [False, True], indirect=True, ids=['mouse', 'touch'])
def test_reports_sections_range_and_chart(live_server, browser_page, width):
    school, owner = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, owner)
    minimum = 44 if page.evaluate("matchMedia('(pointer: coarse)').matches") else 36
    url = live_server.url + reverse('school_reports', args=[school.slug])

    page.goto(url)
    expect(page.get_by_role('heading', level=1)).to_have_text('Reports')
    ranges = page.get_by_role('navigation', name='Date range')
    expect(ranges.locator('[aria-current="page"]')).to_have_text('30d')
    expect(page.locator('.pt-stat')).to_have_count(4)  # leads on: four tiles
    for title in ['This Period vs Previous', 'Applications & Enrollments Over Time', 'Enrollment Funnel',
                  'Program Mix', 'Lead Source Effectiveness', 'Program Enrollment Breakdown']:
        expect(page.get_by_role('region', name=title, exact=True)).to_be_visible()
    expect(page.get_by_role('link', name='Export CSV')).to_have_attribute('href', '?range=30&export=1')

    # The chart is drawn at its real width (no stretched text) with one line per series.
    chart = page.locator('#rp-ts-chart')
    expect(chart.locator('polyline')).to_have_count(3)
    box_width = chart.evaluate('svg => Math.round(svg.getBoundingClientRect().width)')
    assert chart.get_attribute('viewBox') == f'0 0 {max(box_width, 240)} 200'
    assert chart.evaluate("svg => getComputedStyle(svg.querySelector('.rp-line--apps')).stroke") != 'none'

    # Program bars: Piano with its two sessions, Violin, then Harp under Past Programs.
    breakdown = page.get_by_role('region', name='Program Enrollment Breakdown', exact=True)
    labels = breakdown.locator('.rp-bar-label').all_inner_texts()
    assert labels[:4] == ['Piano', '↳ Fall Tuesdays', '↳ Spring Saturdays', 'Violin'] and 'Harp' in labels
    expect(breakdown.locator('.rp-bar-row--past')).to_have_count(2)  # the inactive session and Harp
    widths = breakdown.locator('.rp-bar-row').first.locator('.rp-seg').evaluate_all(
        'segs => segs.map(s => s.getBoundingClientRect().width)')
    assert len(widths) == 4 and all(w > 0 for w in widths)  # enrolled, waitlisted, pending, declined
    expect(page.get_by_role('region', name='Program enrollment breakdown', exact=True)).to_be_visible()

    assert_fits(page)
    assert_accessible(page, 'main')
    assert page.evaluate(SMALL_TARGETS, minimum) == []

    ranges.get_by_role('link', name='7d').click()
    expect(page).to_have_url(url + '?range=7')
    expect(ranges.locator('[aria-current="page"]')).to_have_text('7d')
    expect(chart.locator('polyline')).to_have_count(3)
    assert_fits(page)
