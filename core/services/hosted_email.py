"""Reject simulated mail and loopback destinations on the hosted demo."""
from ipaddress import ip_address

from django.core.exceptions import ValidationError


def local_host(host):
    host = str(host or '').strip().lower().rstrip('.').strip('[]')
    if host == 'localhost' or host.endswith('.localhost'):
        return True
    try:
        address = ip_address(host)
        return address.is_loopback or address.is_unspecified or bool(
            getattr(address, 'ipv4_mapped', None) and address.ipv4_mapped.is_loopback)
    except ValueError:
        return False


def validate_connection(connection):
    from django.core.mail.backends.smtp import EmailBackend
    simulated = {'django.core.mail.backends.' + name for name in ('console', 'locmem', 'dummy', 'filebased')}
    if any(cls.__module__ in simulated for cls in type(connection).__mro__):
        raise ValidationError('Hosted demo email requires an external mail backend, not simulated delivery.')
    if isinstance(connection, EmailBackend) and (not connection.host or local_host(connection.host)):
        raise ValidationError('Hosted demo SMTP must use a remote mail server, not localhost.')
