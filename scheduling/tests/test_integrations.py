"""Retired configuration routes stay closed; Square retains credential isolation."""
import json
import uuid

from cryptography.fernet import Fernet
import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from scheduling.integrations import vault
from scheduling.models import IntegrationConnection

pytestmark = pytest.mark.django_db


def test_retired_integrations_are_not_read_written_or_advertised(booking_member, client):
    saved = IntegrationConnection.objects.create(profile=booking_member.profile, provider="wix",
        environment="test", label="Archived preparation", credential_ciphertext="archived-secret")
    client.force_login(booking_member.user)
    base = f"/bookings/{booking_member.profile.school.slug}/integrations/"
    for suffix in ("new/wix/", "new/notion/", f"{saved.pk}/", f"{saved.pk}/preview/"):
        assert client.get(base + suffix).status_code == 404
        assert client.post(base + suffix, {"label": "Changed"}).status_code == 404
    page = client.get(reverse("scheduling:integrations", args=[booking_member.profile.school.slug]))
    assert page.status_code == 200
    assert b"Square accounts" in page.content
    for text in (b"Other integrations", b"Archived preparation", b"archived-secret", b"Notion", b"Wix"):
        assert text not in page.content
    saved.refresh_from_db()
    assert saved.label == "Archived preparation"


def test_credential_binding_and_rotation_remain_intact(booking_member, settings):
    old, new = Fernet.generate_key(), Fernet.generate_key()
    settings.BOOKINGS_INTEGRATION_KEYS = [old]
    saved = IntegrationConnection(profile=booking_member.profile, provider="square", environment="test")
    saved.credential_ciphertext = vault.seal(saved, "private-test-value")
    assert "private-test-value" not in saved.credential_ciphertext
    settings.BOOKINGS_INTEGRATION_KEYS = [new, old]
    assert vault.unseal(saved) == "private-test-value"
    for field, value in (("profile_id", saved.profile_id + 1), ("id", uuid.uuid4()),
                         ("provider", "other"), ("environment", "live")):
        original = getattr(saved, field)
        setattr(saved, field, value)
        with pytest.raises(ValidationError):
            vault.unseal(saved)
        setattr(saved, field, original)
    saved.credential_ciphertext = vault.seal(saved, "rotated")
    settings.BOOKINGS_INTEGRATION_KEYS = [new]
    assert vault.unseal(saved) == "rotated"
    for payload in ("invalid-json", "[]", "{}", json.dumps({"binding": vault.binding(saved), "credential": 42})):
        saved.credential_ciphertext = vault.cipher().encrypt(payload.encode()).decode()
        with pytest.raises(ValidationError):
            vault.unseal(saved)


@pytest.mark.parametrize("keys", [[], "bad", ["invalid"], [None]])
def test_credential_storage_fails_closed(settings, keys):
    settings.BOOKINGS_INTEGRATION_KEYS = keys
    with pytest.raises(ValidationError):
        vault.cipher()
