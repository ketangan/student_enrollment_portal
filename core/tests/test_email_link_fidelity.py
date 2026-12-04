import pytest
from django.core.cache import cache
from django.urls import reverse

from core.models import SchoolEmailTemplate
from core.services.email_content import clean_html, preview_html, unresolved_fields
from core.services.notifications import admin_message_bodies
from core.tests.factories import SchoolFactory
from core.tests.test_settings_edge_cases import _owner_client
from core.views_email_workspace import preview


@pytest.mark.parametrize('url', ['https://example.com/register?a=1&b=2',
    'http://example.com', 'mailto:studio@example.com', 'tel:(424)%20399-5816'])
def test_preview_keeps_safe_link_appearance_without_navigation(url):
    from html import escape
    body = f'<p><a href="{escape(url, quote=True)}"><strong>Contact us</strong></a></p>'
    clean = clean_html(body)
    assert 'href=' in clean
    shown = preview_html(body)
    assert 'href=' not in shown
    assert 'color:#0000ee;text-decoration:underline' in shown
    assert f'title="{escape(url, quote=True)}"' in shown
    assert '<strong>Contact us</strong>' in shown


@pytest.mark.parametrize('url', ['javascript:alert(1)', 'data:text/html,test',
    '//example.com', '/relative', 'java&#115;cript:alert(1)'])
def test_email_links_reject_unsafe_or_ambiguous_destinations(url):
    body = f'<a href="{url}" onclick="alert(1)" style="color:red">Go</a><script>alert(1)</script>'
    for result in (clean_html(body), preview_html(body)):
        assert 'href=' not in result
        assert 'onclick' not in result and '<script' not in result
        assert 'color:red' not in result


def test_preview_retains_button_and_html_entities():
    body = '<p>A &amp; B<br>2 &lt; 3</p><a class="booking-email-action" href="https://example.com">Pay</a>'
    result = preview_html(body)
    assert '<p>A &amp; B<br>2 &lt; 3</p>' in result
    assert 'background:#2563eb;color:#ffffff' in result
    assert 'href=' not in result


def test_unresolved_fields_do_not_guess_meaning_or_flag_supported_tokens():
    assert unresolved_fields('Hi {Name}, [Student Name] {{missing}} {{first_name}} {{teacher}} {Name}',
        {'first_name', 'teacher'}) == ['{{missing}}', '{Name}', '[Student Name]']
    assert unresolved_fields('A plain message [no changes]', {}) == []


@pytest.mark.django_db
@pytest.mark.parametrize('branded', [True, False])
def test_preview_test_and_delivery_preserve_template_links_without_rewriting(branded, mailoutbox):
    cache.clear()
    school = SchoolFactory(feature_flags={'enable_email_branding': True}, use_email_branding=branded)
    client, _ = _owner_client(school)
    body = '<p>Hi {Name}, {{first_name}}</p><a href="https://example.com/register">Register</a><a href="tel:+14243995816">Call</a>'
    template = SchoolEmailTemplate.objects.create(school=school, name='Follow up', subject='Hello', body=body)
    shown = preview(school, template)
    assert 'Unrecognized fields: {Name}' in shown['warning']
    assert 'Hi {Name}, Maya' in shown['html']
    assert 'color:#0000ee;text-decoration:underline' in shown['html']
    assert 'href="tel:' not in shown['html']
    url = reverse('school_email_template_edit', args=[school.slug, template.pk])
    response = client.post(url, {'action': 'send_test', 'name': template.name, 'subject': template.subject,
        'body': body, 'is_active': 'on', 'test_recipient': 'review@example.invalid'})
    assert response.status_code == 200
    sent = mailoutbox[0].alternatives[0].content
    assert 'href="https://example.com/register"' in sent
    assert 'href="tel:+14243995816"' in sent
    assert 'Links are inactive' not in sent
    actual = admin_message_bodies(message=body.replace('{{first_name}}', 'Maya'),
        school_name=school.display_name, school=school, is_html=True)[1]
    assert 'href="tel:+14243995816"' in actual
    template.refresh_from_db()
    assert template.body == body
    response = client.post(url, {'action': 'preview', 'body': '<p>Hi {{first_name}}</p>', 'subject': 'Hello'})
    assert response.json()['warning'] == ''
