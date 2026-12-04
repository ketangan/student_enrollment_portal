import pytest
from django.core.exceptions import ValidationError
from django.core.mail.backends.smtp import EmailBackend
from django.core.mail.backends.locmem import EmailBackend as LocalBackend

from core.services.hosted_email import validate_connection
from core.services.notifications import get_school_email_connection
from core.services.url_builder import demo_url


@pytest.mark.parametrize('host', ['localhost', 'LOCALHOST.', 'mail.localhost', '127.0.0.1', '127.1.2.3', '::1', '0.0.0.0', '::ffff:127.0.0.1', ''])
def test_loopback_smtp_rejected(host):
    connection = EmailBackend(host='smtp.example.com')
    connection.host = host
    with pytest.raises(ValidationError): validate_connection(connection)


def test_external_smtp_allowed_and_simulated_rejected():
    validate_connection(EmailBackend(host='smtp.example.com'))
    with pytest.raises(ValidationError): validate_connection(LocalBackend())


def test_guard_is_hosted_demo_only(settings):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.PORTAL_DEPLOYMENT_ENV = 'shared'
    assert isinstance(get_school_email_connection(), LocalBackend)
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    with pytest.raises(ValidationError): get_school_email_connection()


@pytest.mark.parametrize('base', ['http://localhost:8002', 'https://127.0.0.1', 'https://localhost', 'http://demo.example.com', ''])
def test_demo_links_never_fall_back_to_localhost(settings, base):
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    settings.DEMO_BASE_URL = base
    settings.BASE_URL = 'http://localhost:8000'
    with pytest.raises(ValidationError): demo_url('/test/')
    settings.DEMO_BASE_URL = 'https://demo.example.com'
    assert demo_url('/test/') == 'https://demo.example.com/test/'
