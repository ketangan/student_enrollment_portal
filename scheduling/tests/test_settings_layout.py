import pytest
from django.test.html import parse_html
from django.urls import reverse

from scheduling.tests.test_inventory import stock
from scheduling.tests.test_guest_lists import booking
from scheduling.tests.test_booking_email_templates import activate
from scheduling import messaging

pytestmark = pytest.mark.django_db


def elements(node):
    yield node
    for child in node.children:
        if not isinstance(child, str):
            yield from elements(child)


@pytest.mark.parametrize('hours', ['36', '0', ''])
def test_reminder_settings_have_no_timing_control_and_ignore_stale_posts(stock, hours):
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    response = stock.client.post(path, {'action': 'notifications',
        'appointment_reminders_enabled': 'on', 'appointment_reminder_hours': hours}, follow=True)
    assert response.status_code == 200
    nodes = list(elements(parse_html(response.content.decode())))
    assert not any(dict(node.attributes).get('name') == 'appointment_reminder_hours' for node in nodes)
    assert b'24 hours before a workshop' in response.content and b'24 hours before a party' in response.content
    stock.profile.refresh_from_db()
    assert stock.profile.appointment_reminders_enabled
    assert not hasattr(stock.profile, 'appointment_reminder_hours')


@pytest.mark.parametrize('uploads_enabled', [True, False])
def test_guide_file_and_action_stay_grouped_when_uploads_are_available(stock, settings, uploads_enabled):
    settings.DEBUG = False
    settings.BOOKINGS_GUIDE_STORAGE_READY = uploads_enabled
    response = stock.client.get(reverse('scheduling:guest_communication', args=[stock.school.slug]))
    assert response.status_code == 200
    nodes = list(elements(parse_html(response.content.decode())))
    if not uploads_enabled:
        assert not any(node.name == 'input' and dict(node.attributes).get('type') == 'file' for node in nodes)
        assert b'Upload storage needs to be enabled by Pontora.' in response.content
        return
    upload_row = next(node for node in nodes
        if 'settings-file-action' in dict(node.attributes).get('class', '').split())
    assert any(node.name == 'input' and dict(node.attributes).get('type') == 'file' for node in elements(upload_row))
    assert any(node.name == 'button' and dict(node.attributes).get('type') == 'submit' for node in elements(upload_row))


def assert_layout(response):
    assert response.status_code == 200
    templates = {template.name for template in response.templates}
    assert {'shared/settings_base.html', 'scheduling/base.html'} <= templates
    assert 'school_admin/base.html' not in templates
    content = response.content.decode()
    assert content.count('data-settings-layout') == 1
    assert content.count('class="pt-page-header settings-heading"') == 1
    assert content.count('aria-label="Settings sections"') == 1
    assert content.count('admin/settings.css') == 1


@pytest.mark.parametrize('page', ['locations', 'access', 'integrations'])
def test_remaining_booking_settings_use_the_shared_shell(stock, page):
    assert_layout(stock.client.get(reverse('scheduling:' + page, args=[stock.school.slug])))


def test_room_creation_prefills_only_an_accessible_location(stock):
    from core.models import School
    from scheduling.models import Location, SchedulingProfile
    path = reverse('scheduling:room_new', args=[stock.school.slug])
    before_filter = stock.client.session.get(f'booking_location:{stock.profile.pk}')
    response = stock.client.get(path, {'room_location': stock.location.pk})
    assert response.status_code == 200
    assert response.context['form']['location'].value() == stock.location.pk
    assert stock.client.session.get(f'booking_location:{stock.profile.pk}') == before_filter
    other = SchedulingProfile.objects.create(school=School.objects.create(slug='other-location'))
    foreign = Location.objects.create(profile=other, name='Foreign')
    for value in ('invalid', '', -1, 2**65, foreign.pk):
        assert stock.client.get(path, {'room_location': value}).status_code == 404
    listing = stock.client.get(reverse('scheduling:locations', args=[stock.school.slug]))
    assert listing.context['room_count'] == 1
    assert f'href="?new_room={stock.location.pk}"'.encode() in listing.content
    inline = stock.client.get(reverse('scheduling:locations', args=[stock.school.slug]),
                              {'new_room': stock.location.pk})
    assert inline.status_code == 200
    assert inline.context['new_room_location'] == stock.location.pk
    assert b'id="new-room"' in inline.content


def test_template_preview_is_accessible_and_stays_in_its_existing_form(stock):
    activate(stock)
    response = stock.client.get(reverse('scheduling:email_settings', args=[stock.school.slug]))
    nodes = list(elements(parse_html(response.content.decode())))
    toggle = next(node for node in nodes if 'data-preview-toggle' in dict(node.attributes))
    attrs = dict(toggle.attributes)
    assert attrs['type'] == 'button' and attrs['aria-expanded'] == 'true'
    panel = next(node for node in nodes if dict(node.attributes).get('id') == attrs['aria-controls'])
    assert 'hidden' not in dict(panel.attributes)
    frame = next(node for node in elements(panel) if node.name == 'iframe')
    assert dict(frame.attributes)['sandbox'] == ''
    assert any(dict(node.attributes).get('value') == 'send_test' for node in elements(panel))


@pytest.mark.parametrize('tab', ['templates', 'branding', 'delivery'])
def test_booking_email_tabs_share_layout_and_do_not_activate_preferences(stock, tab):
    activate(stock)
    stock.profile.school.use_email_branding = False
    stock.profile.school.save(update_fields=['use_email_branding'])
    response = stock.client.get(reverse('scheduling:email_settings', args=[stock.school.slug]), {'tab': tab})
    assert_layout(response)
    stock.school.refresh_from_db()
    assert not stock.school.use_email_branding
    assert 'shared/settings/switch.html' in {template.name for template in response.templates}


def test_guest_controls_reuse_shared_fields_and_message_preview(stock, booking, settings):
    settings.BOOKINGS_GUIDE_STORAGE_READY = True
    response = stock.client.get(reverse('scheduling:guest_communication', args=[stock.school.slug]))
    assert_layout(response)
    templates = {template.name for template in response.templates}
    assert {'shared/settings/field.html', 'shared/settings/switch_row.html'} <= templates
    message = messaging.capture(stock.profile, event_key='layout-test', group_key='layout-test',
        recipient='customer@example.invalid', subject='Reservation', body='Saved wording')
    message.reservation = booking
    message.save(update_fields=['reservation'])
    detail = stock.client.get(reverse('scheduling:message_detail', args=[stock.school.slug, message.public_id]))
    assert_layout(detail)
    assert 'scheduling/email_preview.html' in {template.name for template in detail.templates}


def test_recent_emails_are_collapsed_and_load_the_existing_protected_view(stock, booking):
    from scheduling.message_models import BookingMessage
    message = BookingMessage.objects.create(profile=stock.profile, reservation=booking,
        event_key='inline-history', group_key='inline-history', recipient='customer@example.invalid',
        subject='Reservation update', body='Private saved message', state='sent')
    response = stock.client.get(reverse('scheduling:guest_communication', args=[stock.school.slug]))
    nodes = list(elements(parse_html(response.content.decode())))
    history = next(node for node in nodes if node.name == 'section'
        and 'communication-history' in dict(node.attributes).get('class', '').split())
    disclosure = next(node for node in elements(history) if 'data-message-url' in dict(node.attributes))
    attrs = dict(disclosure.attributes)
    assert disclosure.name == 'details' and 'open' not in attrs
    path = reverse('scheduling:message_detail', args=[stock.school.slug, message.public_id])
    assert attrs['data-message-url'] == path + '?history=1'
    assert attrs['data-message-id'] == str(message.public_id)
    assert not any(node.name == 'iframe' for node in elements(history))
    assert b'Private saved message' not in response.content
    assert b'email-history.js' in response.content
    detail = stock.client.get(attrs['data-message-url'])
    assert detail.status_code == 200
    assert f'data-message-id="{message.public_id}"'.encode() in detail.content
    assert b'data-message-content' in detail.content
    assert b'Private saved message' in detail.content
    assert b'Suppress message' not in detail.content
    assert b'Delivery details' not in detail.content


def test_recent_email_summary_queries_stay_constant_and_scoped(stock, booking):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from core.models import School
    from scheduling.message_models import BookingMessage
    from scheduling.models import SchedulingProfile
    path = reverse('scheduling:guest_communication', args=[stock.school.slug])
    with CaptureQueriesContext(connection) as empty_queries:
        stock.client.get(path)
    BookingMessage.objects.bulk_create([BookingMessage(profile=stock.profile, reservation=booking,
        event_key=f'inline-{n}', group_key=f'inline-{n}', recipient='customer@example.invalid',
        subject=f'Reservation {n}', body='Deferred body', email_layout={'brand':'Deferred brand'}) for n in range(21)])
    other = SchedulingProfile.objects.create(school=School.objects.create(slug='other-history-school'))
    BookingMessage.objects.create(profile=other, reservation=booking, event_key='other', group_key='other',
        recipient='hidden@example.invalid', subject='Other school message', body='Other body')
    with CaptureQueriesContext(connection) as populated_queries:
        response = stock.client.get(path)
    assert len(populated_queries) == len(empty_queries)
    assert len(response.context['recent_messages']) == 20
    assert all(item.get_deferred_fields() >= {'body', 'email_layout', 'document_snapshot'}
        for item in response.context['recent_messages'])
    assert b'Other school message' not in response.content
    assert b'Deferred body' not in response.content
