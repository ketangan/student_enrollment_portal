from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from scheduling.forms import LocationForm
from scheduling.models import Location
from scheduling.timezones import US_TIMEZONE_CHOICES
from scheduling.tests.test_inventory import stock, url

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('zone,label', US_TIMEZONE_CHOICES)
def test_us_location_choices_save_valid_iana_zones(stock, zone, label):
    form = LocationForm({'name': 'US studio', 'timezone_name': zone}, profile=stock.profile)
    assert form.is_valid(), form.errors
    assert form.save().timezone_name == zone
    assert ZoneInfo(zone)
    assert label


@pytest.mark.parametrize('zone', ['Asia/Tokyo', 'America/Guayaquil', 'UTC', 'not/a-zone'])
def test_new_location_rejects_non_us_or_invalid_zone(stock, zone):
    form = LocationForm({'name': 'New', 'timezone_name': zone}, profile=stock.profile)
    assert not form.is_valid()
    assert 'timezone_name' in form.errors


@pytest.mark.parametrize('zone', ['Asia/Tokyo', 'UTC', 'US/Pacific'])
def test_existing_zone_is_preserved_without_leaking_into_other_forms(stock, zone):
    location = Location.objects.create(profile=stock.profile, name='Existing', timezone_name=zone)
    form = LocationForm({'name': 'Renamed', 'timezone_name': zone}, instance=location, profile=stock.profile)
    assert form.is_valid(), form.errors
    assert form.save().timezone_name == zone
    assert zone not in dict(LocationForm(profile=stock.profile).fields['timezone_name'].choices)


def test_location_page_uses_shared_shortlist(stock):
    page = stock.client.get(url(stock, 'locations') + '?new_location=1')
    assert list(page.context['inline_form'].fields['timezone_name'].choices) == list(US_TIMEZONE_CHOICES)
    assert b'Pacific Time (Los Angeles)' in page.content
    assert b'America/Guayaquil' not in page.content


def test_arizona_and_mountain_remain_distinct_in_summer():
    winter = datetime(2026, 1, 15, 12)
    summer = datetime(2026, 7, 15, 12)
    phoenix, denver = ZoneInfo('America/Phoenix'), ZoneInfo('America/Denver')
    assert winter.replace(tzinfo=phoenix).utcoffset() == winter.replace(tzinfo=denver).utcoffset()
    assert summer.replace(tzinfo=phoenix).utcoffset() != summer.replace(tzinfo=denver).utcoffset()
