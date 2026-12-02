import pytest

from core.models import School, AdminAuditLog
from scheduling.models import Location, Room, SchedulingProfile, SchedulingMembership, StockLevel
from scheduling.tests.test_inventory import stock, url

pytestmark = pytest.mark.django_db


def data_for(response, **changes):
    form = response.context['inline_form']
    return {**{field.name: field.value() for field in form if field.value() is not None}, **changes}


def test_location_create_and_validation_use_existing_writer(stock):
    path = url(stock, 'locations') + '?new_location=1'
    page = stock.client.get(path)
    assert page.status_code == 200
    assert b'New location' in page.content
    data = data_for(page, name='', timezone_name='America/Los_Angeles', default_tax_rate='8.25')
    invalid = stock.client.post(path, data)
    assert invalid.status_code == 400 and invalid.context['inline_form'].errors['name']
    saved = stock.client.post(path, {**data, 'name': 'New studio'})
    assert saved.status_code == 302
    location = Location.objects.get(profile=stock.profile, name='New studio')
    assert StockLevel.objects.filter(location=location, material=stock.material).exists()
    assert AdminAuditLog.objects.filter(model_label='scheduling.location', object_id=str(location.pk), action='add').exists()


def test_location_edit_preserves_locked_timezone_and_detects_stale_form(stock):
    path = url(stock, 'locations') + f'?edit_location={stock.location.pk}'
    page = stock.client.get(path)
    assert page.context['inline_form'].fields['timezone_name'].disabled
    old_zone = stock.location.timezone_name
    data = data_for(page, name='Renamed studio', timezone_name='Asia/Tokyo')
    assert stock.client.post(path, data).status_code == 302
    stock.location.refresh_from_db()
    assert stock.location.timezone_name == old_zone
    stale = stock.client.post(path, {**data, 'name': 'Stale write'})
    assert stale.status_code == 400
    stock.location.refresh_from_db()
    assert stock.location.name == 'Renamed studio'


def test_room_edit_preserves_location_and_validates_capacity(stock):
    path = url(stock, 'locations') + f'?edit_room={stock.room.pk}'
    data = data_for(stock.client.get(path), name='Updated room', capacity='0')
    assert stock.client.post(path, data).status_code == 400
    assert stock.client.post(path, {**data, 'capacity': '1'}).status_code == 400
    assert stock.client.post(path, {**data, 'capacity': '100', 'location': '999999'}).status_code == 302
    stock.room.refresh_from_db()
    assert (stock.room.name, stock.room.capacity, stock.room.location_id) == ('Updated room', 100, stock.location.pk)


@pytest.mark.parametrize('query', ['edit_room=bad', 'edit_location=-1', 'edit_location=999999', 'edit_room=999999', 'new_room=bad', 'new_room=999999'])
def test_invalid_inline_targets_are_rejected(stock, query):
    assert stock.client.get(url(stock, 'locations') + '?' + query).status_code == 404


def test_inline_cross_school_and_role_scope(stock):
    other = SchedulingProfile.objects.create(school=School.objects.create(slug='other-inline'), enabled=True)
    location = Location.objects.create(profile=other, name='Private')
    room = Room.objects.create(location=location, name='Private', capacity=3)
    for query in (f'edit_location={location.pk}', f'edit_room={room.pk}', f'new_room={location.pk}'):
        assert stock.client.get(url(stock, 'locations') + '?' + query).status_code == 404
        assert stock.client.post(url(stock, 'locations') + '?' + query, {}).status_code == 404
    SchedulingMembership.objects.filter(user=stock.user).update(role='viewer')
    assert stock.client.get(url(stock, 'locations') + '?new_location=1').status_code in (403, 404)
    assert stock.client.post(url(stock, 'locations') + f'?new_room={stock.location.pk}', {}).status_code in (403, 404)


def test_inline_room_creation_validation_and_audit(stock):
    target = url(stock, 'locations') + f'?new_room={stock.location.pk}'
    page = stock.client.get(target)
    assert page.status_code == 200 and b'room-inline-form' in page.content
    data = data_for(page, name='New room', capacity='0')
    invalid = stock.client.post(target, data)
    assert invalid.status_code == 400 and invalid.context['inline_form'].errors['capacity']
    assert not Room.objects.filter(name='New room').exists()
    other = Location.objects.create(profile=stock.profile, name='Other location')
    saved = stock.client.post(target, {**data, 'capacity': '8', 'location': str(other.pk)})
    assert saved.status_code == 302
    room = Room.objects.get(name='New room')
    assert (room.location_id, room.capacity) == (stock.location.pk, 8)
    assert saved.url.endswith(f'#location-{stock.location.pk}')
    assert AdminAuditLog.objects.filter(model_label='scheduling.room', object_id=str(room.pk), action='add').exists()
    duplicate = stock.client.post(target, {**data, 'capacity': '8'})
    assert duplicate.status_code == 400
    assert Room.objects.filter(name='New room').count() == 1


def test_ambiguous_or_missing_editor_cannot_write(stock):
    path = url(stock, 'locations')
    assert stock.client.post(path, {}).status_code == 400
    assert stock.client.get(path + '?new_location=1&edit_room=1').status_code == 400
