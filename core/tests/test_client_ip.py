import pytest
from django.core.exceptions import ImproperlyConfigured

from core.services.client_ip import client_ip, ingress_networks, rate_limit_ip


@pytest.mark.parametrize("value", ["invalid", "10.0.0.1/24", "::/0", "0.0.0.0/0", "10.0.0.1,"])
def test_invalid_ingress_configuration_is_rejected(value):
    with pytest.raises(ImproperlyConfigured):
        ingress_networks(value)


@pytest.mark.parametrize("peer,header,expected", [
    ("10.0.0.1", "1.1.1.1", "1.1.1.1"),
    ("10.0.0.2", "::ffff:1.1.1.1", "1.1.1.1"),
    ("::ffff:10.0.0.1", "1.1.1.1", "1.1.1.1"),
    ("fd00::1", "2606:4700:4700::1111", "2606:4700:4700::1111"),
    ("fd00::2", "1.1.1.1", "fd00::2"),
    ("10.0.0.16", "1.1.1.1", "10.0.0.16"),
    ("192.0.2.1", "1.1.1.1", "192.0.2.1"),
    ("", "1.1.1.1", None),
    ("invalid", "1.1.1.1", None),
])
def test_only_designated_ingress_can_supply_an_address(rf, settings, peer, header, expected):
    settings.TRUSTED_INGRESS_NETWORKS = ingress_networks("10.0.0.0/28, fd00::1")
    request = rf.get("/", REMOTE_ADDR=peer, HTTP_CF_CONNECTING_IP=header, HTTP_X_FORWARDED_FOR="8.8.8.8")
    assert client_ip(request) == expected
    assert rate_limit_ip(request) == (expected or "0.0.0.0")
    assert request.META["REMOTE_ADDR"] == peer


@pytest.mark.parametrize("header", [
    "", "bad", "1.1.1.1, 8.8.8.8", "1.1.1.1 8.8.8.8", "1.1.1.1:80", "1.1.1.1/32",
    "127.0.0.1", "10.0.0.5", "169.254.1.1", "100.64.1.1", "224.0.0.1", "240.0.0.1",
    "::ffff:127.0.0.1", "::1", "fd00::1", "ff02::1", "2606:4700:4700::1111%eth0",
])
def test_invalid_client_address_uses_peer_not_another_header(rf, settings, header):
    settings.TRUSTED_INGRESS_NETWORKS = ingress_networks("10.0.0.1")
    request = rf.get("/", REMOTE_ADDR="10.0.0.1", HTTP_CF_CONNECTING_IP=header, HTTP_X_FORWARDED_FOR="1.1.1.1")
    assert client_ip(request) == "10.0.0.1"


def test_no_implicit_proxy_trust_or_alternate_header(rf, settings):
    assert settings.TRUSTED_INGRESS_NETWORKS == ()
    request = rf.get("/", REMOTE_ADDR="10.0.0.1", HTTP_CF_CONNECTING_IP="1.1.1.1", HTTP_X_FORWARDED_FOR="8.8.8.8")
    assert client_ip(request) == "10.0.0.1"
    settings.TRUSTED_INGRESS_NETWORKS = ingress_networks("10.0.0.1")
    del request.META["HTTP_CF_CONNECTING_IP"]
    assert client_ip(request) == "10.0.0.1"
