from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.urls import reverse

from core.models import SchoolEmailTemplate, SchoolCustomToken
from core.services.email_branding import enabled
from core.services.feature_flags import ALL_PLANS
from core.services.notifications import admin_message_bodies, send_admin_message
from core.tests.factories import SchoolFactory
from core.tests.test_settings_edge_cases import _owner_client, _editor_client
from scheduling.models import SchedulingProfile

pytestmark = pytest.mark.django_db


def workspace(school, tab='templates'):
    return reverse('school_settings', args=[school.slug]) + '?tab=email&email_tab=' + tab


@pytest.mark.parametrize('plan', ALL_PLANS)
def test_branding_requires_explicit_capability_and_preference(plan):
    school = SchoolFactory(plan=plan, use_email_branding=True)
    assert not enabled(school)
    school = SchoolFactory(plan=plan, use_email_branding=True, feature_flags={'enable_email_branding': 'true'})
    assert not enabled(school)
    school = SchoolFactory(plan=plan, use_email_branding=True, feature_flags={'enable_email_branding': True})
    assert enabled(school)
    school.use_email_branding = False
    assert not enabled(school)


def test_legacy_school_editor_and_output_unchanged(mailoutbox):
    school = SchoolFactory(display_name='Legacy school')
    client, _ = _owner_client(school)
    page = client.get(workspace(school))
    assert page.status_code == 200
    assert 'school_admin/settings.html' in [t.name for t in page.templates]
    assert b'data-brand-mode-form' not in page.content
    create = client.get(reverse('school_email_template_create', args=[school.slug]))
    assert 'school_admin/email_template_form.html' in [t.name for t in create.templates]
    # The legacy editor (not the branding workspace): a flexible form column beside the token list,
    # stacked on narrow screens by Pontora's aside columns.
    assert b'id="body-editor"' in create.content and b'data-brand-mode-form' not in create.content
    assert b'class="pt-columns pt-columns--aside"' in create.content
    assert b'min-width:320px' not in create.content
    assert b'class="pt-back"' in create.content
    text, html = admin_message_bodies(message='<p>Hello</p>', school_name=school.display_name, school=school, is_html=True)
    assert text == '<p>Hello</p>'.replace('<p>', '').replace('</p>', '') + '\n\n\u2014 Legacy school'
    assert html == ('<div style="font-family:sans-serif;max-width:600px;margin:0 auto;padding:24px;">'
        '<div style="font-size:15px;line-height:1.6;"><p>Hello</p></div>'
        '<hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0;">'
        '<p style="font-size:13px;color:#64748b;">Legacy school</p></div>')
    assert send_admin_message(to_email='test@example.invalid', subject='Hello', message='<p>Hello</p>',
        school_name=school.display_name, school=school, is_html=True)
    assert mailoutbox[0].alternatives[0].content == html


@pytest.mark.parametrize('branded', [True, False])
def test_enrollment_opt_in_preview_send_test_and_actual_delivery(branded, mailoutbox):
    cache.clear()
    school = SchoolFactory(feature_flags={'enable_email_branding': True}, use_email_branding=branded,
        email_brand_color='#ff8a92', email_brand_name='Shared studio', email_signoff='See you soon')
    client, _ = _owner_client(school)
    template = SchoolEmailTemplate.objects.create(school=school, name='Welcome', subject='Hi {{first_name}}',
        body='<p><strong>Hello</strong> {{first_name}}</p>')
    SchoolCustomToken.objects.create(school=school, key='teacher', label='Teacher')
    page = client.get(workspace(school))
    assert page.status_code == 200
    assert b'data-token="teacher"' in page.content and b'data-brand-mode-form' in page.content
    assert b'Buttons &amp; links' not in page.content
    assert not SchedulingProfile.objects.filter(school=school).exists()
    url = reverse('school_email_template_edit', args=[school.slug, template.pk])
    data = dict(name='Changed', subject='Hi {{first_name}}', body='<p><strong>Hello</strong> {{first_name}}</p>',
        is_active='on', action='preview')
    preview = client.post(url, data)
    assert preview.status_code == 200, preview.content
    html = preview.json()['html']
    assert ('#ff8a92' in html) is branded
    assert '<strong>Hello</strong> Maya' in html
    template.refresh_from_db()
    assert template.name == 'Welcome'
    sent = client.post(url, {**data, 'action':'send_test', 'test_recipient':'test@example.invalid'})
    assert sent.status_code == 200, sent.content
    assert ('#ff8a92' in mailoutbox[0].alternatives[0].content) is branded
    assert '<strong>Hello</strong> Maya' in mailoutbox[0].alternatives[0].content
    assert send_admin_message(to_email='test@example.invalid', subject='Hi Maya', message='<p><strong>Hello</strong> Maya</p>',
        school_name=school.display_name, school=school, is_html=True)
    assert mailoutbox[1].alternatives[0].content == html
    assert client.post(url, {**data, 'action':'save', 'body':'<p>With {{teacher}}</p>', 'is_active':''}).status_code == 302
    template.refresh_from_db()
    assert template.body == '<p>With {{teacher}}</p>' and not template.is_active
    assert client.get(workspace(school)).context['selected_template'].pk == template.pk


def test_brand_mode_access_and_school_isolation():
    school = SchoolFactory(feature_flags={'enable_email_branding': True})
    owner, _ = _owner_client(school)
    editor, _ = _editor_client(school)
    data = {'action':'save_brand_mode', 'branded_booking_email':'true'}
    assert editor.post(workspace(school), data).status_code == 404
    assert b'data-brand-mode-form' not in editor.get(workspace(school)).content
    assert owner.post(workspace(school), data).status_code == 200
    school.refresh_from_db()
    assert enabled(school)
    other = SchoolFactory()
    private = SchoolEmailTemplate.objects.create(school=other, name='Private', subject='Private', body='Private')
    assert owner.get(reverse('school_email_template_edit', args=[school.slug, private.pk])).status_code == 404
    other.refresh_from_db()
    assert not enabled(other)


def test_brand_fields_preview_and_save_do_not_change_mode():
    school = SchoolFactory(feature_flags={'enable_email_branding': True}, use_email_branding=True)
    client, _ = _owner_client(school)
    data = dict(action='preview_brand', email_brand_color='#ff8a92', email_brand_name='Preview only', email_signoff='Bye')
    assert '#ff8a92' in client.post(workspace(school, 'branding'), data).json()['html']
    school.refresh_from_db()
    assert school.email_brand_name != 'Preview only'
    assert client.post(workspace(school, 'branding'), {**data, 'action':'save_brand'}).status_code == 302
    school.refresh_from_db()
    assert school.email_brand_color == '#ff8a92' and school.use_email_branding
    assert client.post(workspace(school), {**data, 'email_brand_color':'red'}).status_code == 400


def test_delivery_and_notification_recipients_remain_accessible():
    school = SchoolFactory(feature_flags={'enable_email_branding': True}, smtp_password='keep-secret')
    client, _ = _owner_client(school)
    page = client.get(workspace(school, 'delivery'))
    assert page.status_code == 200
    assert b'data-email-delivery' in page.content and b'notification_bcc_emails' in page.content
    assert b'keep-secret' not in page.content
    data = dict(action='save_delivery', delivery_mode='custom', smtp_host='smtp.example.invalid',
        smtp_port='587', smtp_from_email='sender@example.invalid', smtp_password='', smtp_use_tls='on')
    assert client.post(workspace(school, 'delivery'), data).status_code == 302
    school.refresh_from_db()
    assert school.smtp_password == 'keep-secret' and school.smtp_use_tls
    assert client.post(workspace(school, 'delivery'), {**data, 'smtp_port':'70000'}).status_code == 400
    assert client.post(workspace(school, 'delivery'), {**data, 'delivery_mode':'pontora', 'smtp_port':'bad'}).status_code == 302
    school.refresh_from_db()
    assert not school.smtp_host and not school.smtp_password


def test_test_delivery_validates_tls_and_does_not_save():
    school = SchoolFactory(smtp_password='keep-secret')
    client, membership = _owner_client(school)
    membership.user.email = 'owner@example.invalid'
    membership.user.save()
    url = reverse('school_smtp_test', args=[school.slug])
    invalid = client.post(url, {'delivery_mode': 'invalid'})
    assert 'Choose an email service.' in invalid.json()['message']
    assert client.post(workspace(school), {'action': 'update_smtp', 'delivery_mode': 'invalid'}).status_code == 302
    with patch('django.core.mail.backends.smtp.EmailBackend') as backend, patch('django.core.mail.EmailMessage.send', return_value=1):
        result = client.post(url, dict(smtp_host='smtp.example.invalid', smtp_port='587', smtp_use_tls='on'))
        assert result.json()['success']
        assert backend.call_args.kwargs['use_tls'] is True
        assert backend.call_args.kwargs['password'] == 'keep-secret'
    school.refresh_from_db()
    assert not school.smtp_host
    assert not client.post(url, dict(smtp_host='smtp.example.invalid', smtp_port='99999')).json()['success']


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_branding_migration_preserves_booking_settings_and_legacy_defaults():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from core.models import School
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [('core', '0073_booking_template_links_and_details'),
           ('scheduling', '0062_bookingmessage_email_layout_and_more')]
    try:
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        OldSchool = apps.get_model('core', 'School')
        Profile = apps.get_model('scheduling', 'SchedulingProfile')
        legacy = OldSchool.objects.create(slug='legacy-branding', feature_flags={'reports_enabled': True})
        booked = OldSchool.objects.create(slug='booking-branding')
        Profile.objects.create(school=booked, branded_booking_email=True, email_brand_name='Studio',
            email_brand_color='#ff8a92', email_signoff='Thanks')
        plain = OldSchool.objects.create(slug='plain-booking-branding')
        Profile.objects.create(school=plain, branded_booking_email=False, email_brand_color='#112233')
        apps.get_model('core', 'SchoolEmailTemplate').objects.create(school=plain, name='Confirmed',
            purpose='bookings', booking_event='party_confirmation', subject='Hello', body='Saved wording')
        MigrationExecutor(connection).migrate(latest)
        saved = School.objects.get(pk=booked.pk)
        assert enabled(saved) and saved.email_brand_color == '#ff8a92' and saved.email_signoff == 'Thanks'
        assert School.objects.get(pk=legacy.pk).feature_flags == {'reports_enabled': True}
        assert not enabled(School.objects.get(pk=legacy.pk))
        assert School.objects.get(pk=plain.pk).features.enable_email_branding
        assert not enabled(School.objects.get(pk=plain.pk))
        assert SchoolEmailTemplate.objects.get(school_id=plain.pk).body == 'Saved wording'
        MigrationExecutor(connection).migrate(old)
        restored = Profile.objects.get(school_id=booked.pk)
        assert restored.branded_booking_email and restored.email_brand_name == 'Studio'
        assert restored.email_brand_color == '#ff8a92'
    finally:
        MigrationExecutor(connection).migrate(latest)
