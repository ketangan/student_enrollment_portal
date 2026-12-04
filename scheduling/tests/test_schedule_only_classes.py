from types import SimpleNamespace

import pytest
from django.http import QueryDict
from django.urls import reverse

from scheduling import setup, staff_workshops
from scheduling.booking_edits import BookingEditForm, price_for
from scheduling.calendar import calendar_detail
from scheduling.lesson_models import LessonStudent
from scheduling.models import Offering, Session
from scheduling.tests.test_lessons import music

pytestmark = pytest.mark.django_db


@pytest.fixture
def schedule_only(music, monkeypatch):
    monkeypatch.setattr('scheduling.school_navigation.load_school_config', lambda slug: SimpleNamespace(raw={
        'scheduling': {'navigation': {'layout': 'school', 'simplified': True,
            'features': ['lessons', 'workshops', 'reservations']},
            'workflows': {'class_setup': 'schedule', 'optional_features': ['recurring_lessons']}}}))
    music['profile'].native_reservations_enabled = music['profile'].calendar_enabled = True
    music['profile'].save()
    return music


def class_data(m, **overrides):
    return {'name': 'Piano ensemble', 'location': str(m['location'].pk),
        'mode': 'once', 'starts_at': '2030-01-07T10:00', 'duration_minutes': '30',
        'capacity': '4', 'visibility': 'published', 'teacher': str(m['teacher'].pk),
        'lesson_service': str(m['service'].pk), **overrides}


def route(m, name, **kwargs):
    return reverse('scheduling:' + name, kwargs={'school_slug': m['slug'], **kwargs})


def test_calendar_class_popup_reuses_session_fields_and_saves_without_charges(schedule_only, client):
    m = schedule_only
    client.force_login(m['user'])
    endpoint = route(m, 'workshop_new')
    response = client.get(endpoint, headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 200
    assert 'scheduling/new_session_fields.html' in [t.name for t in response.templates]
    assert b'data-calendar-editor' in response.content and b'data-new-session' in response.content
    assert b'Booking payments' not in response.content
    assert b'name="price_per_participant"' not in response.content
    assert b'data-split-start' in response.content
    assert b'Class details' in response.content and b'Max students' in response.content
    assert b'data-session-plural="classes"' in response.content
    assert b'type="hidden" name="starts_at"' in response.content
    assert b'class="class-details-grid"' in response.content
    assert b'<details class="class-description">' in response.content
    for field in ('name', 'description', 'lesson_service', 'teacher'):
        assert response.content.count(f'name="{field}"'.encode()) == 1
    assert b'type="hidden" name="location"' in response.content
    result = client.post(endpoint, class_data(m, price_per_participant='999', deposit_per_participant='50'),
        headers={'X-Calendar-Editor': '1'})
    assert result.status_code == 200, result.content
    assert result.json()['saved']
    item = Offering.objects.get(name='Piano ensemble')
    assert item.is_published and item.price_per_participant == 0 and item.deposit_per_participant == 0
    session = item.sessions.get()
    assert session.capacity == 4 and session.teacher == m['teacher']
    from core.payments.models import PaymentOrder
    assert not PaymentOrder.objects.exists()


@pytest.mark.parametrize('description', ['', 'Learn ensemble skills together.'])
def test_class_description_is_retained_after_validation(schedule_only, client, description):
    m = schedule_only
    client.force_login(m['user'])
    response = client.post(route(m, 'workshop_new'),
        class_data(m, name='', description=description), headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 400
    disclosure = b'<details class="class-description"' + (b' open>' if description else b'>')
    assert disclosure in response.content
    assert response.context['form']['description'].value() == description
    assert not Offering.objects.exists()


def test_class_description_edit_and_error_remain_visible(schedule_only, client, monkeypatch):
    from django.core.exceptions import ValidationError
    m = schedule_only
    client.force_login(m['user'])
    offering = Offering.objects.create(location=m['location'],
                        name='Ensemble', description='Existing class description')
    endpoint = route(m, 'workshop_edit', pk=offering.pk)
    response = client.get(endpoint, headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 200
    html = response.content.decode()
    assert '<details class="class-description" open>' in html
    assert 'Existing class description' in html
    assert html.count('name="name"') == html.count('name="description"') == 1

    def reject_description(self):
        raise ValidationError('Please check this description.')

    monkeypatch.setattr(setup.FORMS['workshops'], 'clean_description', reject_description, raising=False)
    response = client.post(endpoint, class_data(m, description=''), headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 400
    html = response.content.decode()
    assert '<details class="class-description" open>' in html
    assert 'Please check this description.' in html
    offering.refresh_from_db()
    assert offering.description == 'Existing class description'


@pytest.mark.parametrize('mode,count', [('once', 1), ('repeat', 3)])
def test_class_split_date_and_time_reuse_existing_schedule_writer(schedule_only, client, mode, count):
    m = schedule_only
    client.force_login(m['user'])
    data = class_data(m, starts_at='', repeat_date='2030-01-07', shared_start_time='10:00',
                      duration_minutes='60', mode=mode, last_date='2030-01-21', weekdays=['0'], interval='1')
    response = client.post(route(m, 'workshop_new'), data, headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 200, response.content
    assert response.json()['saved'] and Session.objects.count() == count
    assert all((row.ends_at-row.starts_at).total_seconds() == 3600 for row in Session.objects.all())


@pytest.mark.parametrize('field', ['repeat_date', 'shared_start_time'])
def test_class_split_start_requires_both_parts_and_keeps_errors_visible(schedule_only, client, field):
    m = schedule_only
    client.force_login(m['user'])
    data = class_data(m, starts_at='', repeat_date='2030-01-07', shared_start_time='10:00')
    data[field] = ''
    response = client.post(route(m, 'workshop_new'), data, headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 400
    assert field in response.context['form'].schedule_form.errors
    assert not Offering.objects.exists() and not Session.objects.exists()


def test_repeating_class_validation_rolls_back_everything(schedule_only, client):
    m = schedule_only
    client.force_login(m['user'])
    endpoint = route(m, 'workshop_new')
    bad = class_data(m, teacher='99999', mode='repeat', repeat_date='2030-01-07',
        last_date='2030-01-21', weekdays=['0'], interval='1', shared_start_time='10:00')
    response = client.post(endpoint, bad, headers={'X-Calendar-Editor': '1'})
    assert response.status_code == 400
    assert not Offering.objects.exists() and not Session.objects.exists()
    bad['teacher'] = str(m['teacher'].pk)
    response = client.post(endpoint, bad, headers={'X-Calendar-Editor': '1'})
    assert response.json()['saved']
    assert Session.objects.count() == 3


def test_scheduling_bookings_are_free_retry_safe_and_keep_their_agreed_price(schedule_only, monkeypatch):
    m = schedule_only
    form = setup.save_setup(m['user'], m['slug'], 'workshops', class_data(m))
    assert form.is_valid(), form.errors
    offering = form.instance
    # Existing prices are preserved, but scheduling-only intake cannot charge them.
    offering.price_per_participant = 30
    offering.deposit_per_participant = 5
    offering.save()
    session = offering.sessions.get()
    def no_payment_account(*args):
        raise AssertionError('Scheduling must not request a payment connection')
    monkeypatch.setattr('scheduling.reservations.booking_account', no_payment_account)
    data = QueryDict(mutable=True)
    data.update(request_token=staff_workshops.token_for(m['user'], m['profile'], offering, session=session.pk),
        session=str(session.pk), quantity='2', purchaser_name='Alex Chen', purchaser_email='alex@example.invalid')
    item, form = staff_workshops.create(m['user'], m['slug'], offering.pk, data)
    assert not form.errors
    assert item.state == 'confirmed' and item.order.total_cents == item.order.deposit_cents == 0
    assert item.snapshot['scheduling_only']
    repeated, _ = staff_workshops.create(m['user'], m['slug'], offering.pk, data)
    assert repeated.pk == item.pk
    assert price_for(item, 3)[:2] == (0, 0)
    edit = BookingEditForm(item=item, user=m['user'])
    assert 'price_adjustment' not in edit.fields and 'adjustment_note' not in edit.fields
    assert calendar_detail(m['profile'], 'session', session.pk)['show_payments'] is False
    offering.refresh_from_db()
    assert offering.price_per_participant == 30 and offering.deposit_per_participant == 5


def test_student_management_routes_are_disabled_without_deleting_students(schedule_only, client):
    m = schedule_only
    client.force_login(m['user'])
    before = list(LessonStudent.objects.values_list('pk', 'name'))
    assert client.get(route(m, 'lesson_setup') + '?section=students').status_code == 404
    for name, kwargs in [('lesson_setup_new', {'kind': 'students'}),
                         ('lesson_setup_edit', {'kind': 'students', 'pk': m['student'].pk})]:
        assert client.get(route(m, name, **kwargs)).status_code == 404
        assert client.post(route(m, name, **kwargs), {'name': 'Changed'}).status_code == 404
    assert list(LessonStudent.objects.values_list('pk', 'name')) == before
    response = client.get(route(m, 'school_schedule'))
    assert b'?section=students' not in response.content
    assert b'data-calendar-popup' in response.content
    assert client.get(route(m, 'lesson_series_new')).status_code == 200
