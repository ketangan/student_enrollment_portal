"""Resolve request addresses without changing the socket peer used by access checks."""
from ipaddress import ip_address, ip_network

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def ingress_networks(value):
    """Only configure networks dedicated to ingress that validates CF-Connecting-IP."""
    if not value.strip():
        return ()
    try:
        networks = tuple(ip_network(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise ImproperlyConfigured("Invalid TRUSTED_INGRESS_NETWORKS address or CIDR") from exc
    if any(network.prefixlen == 0 for network in networks):
        raise ImproperlyConfigured("TRUSTED_INGRESS_NETWORKS cannot trust every address")
    return networks


def _address(value):
    if not value or "%" in value:
        return None
    try:
        address = ip_address(value)
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def client_ip(request):
    peer = _address(request.META.get("REMOTE_ADDR"))
    if peer is None:
        return None
    if any(peer in network for network in settings.TRUSTED_INGRESS_NETWORKS):
        client = _address(request.META.get("HTTP_CF_CONNECTING_IP"))
        if client and client.is_global and not client.is_multicast and not client.is_reserved:
            return str(client)
    return str(peer)


def rate_limit_ip(request):
    # The limiter needs a valid address. Share one bucket for missing peers,
    # without recording a made-up address in audit or waiver evidence.
    return client_ip(request) or "0.0.0.0"
