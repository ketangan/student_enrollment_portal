import io
import json
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from django.core.exceptions import ValidationError

from core.payments import square, square_diagnostics as diagnostics, square_oauth


def configure(settings, monkeypatch, enabled=True):
    settings.PAYMENTS_SQUARE_DIAGNOSTICS_ENABLED = enabled
    settings.PAYMENTS_SQUARE_TEST_APPLICATION_ID = "sandbox-sq0idb-example"
    settings.PAYMENTS_SQUARE_TEST_ACCESS_TOKEN = "secret-access-token"
    settings.PAYMENTS_SQUARE_TEST_LOCATION_ID = "LOCATION"
    monkeypatch.setattr("scheduling.integrations.square_connection.credential", lambda conn: "secret-live-token")


def response(monkeypatch, module, value, status=200):
    reply = Mock(status=status)
    reply.__enter__ = Mock(return_value=reply)
    reply.__exit__ = Mock(return_value=False)
    reply.read.return_value = value if isinstance(value, bytes) else json.dumps(value).encode()
    opener = Mock(open=Mock(return_value=reply))
    monkeypatch.setattr(module, "build_opener", Mock(return_value=opener))
    return opener


def records(caplog):
    return [json.loads(r.getMessage().split("Square diagnostics ", 1)[1]) for r in caplog.records
            if r.name == diagnostics.logger.name]


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("environment", ["test", "live"])
def test_transport_is_opt_in_and_metadata_only(settings, monkeypatch, caplog, enabled, environment):
    configure(settings, monkeypatch, enabled)
    connection = SimpleNamespace(environment=environment, profile_id=42)
    body = {"checkout": {"status": "PENDING", "id": "secret-checkout-id", "note": "private-name"}}
    opener = response(monkeypatch, square, body)
    result = square.request("GET", "/terminals/checkouts/secret-checkout-id?cursor=private-cursor",
                            connection=connection)
    assert result == body and opener.open.call_count == 1
    rows = records(caplog)
    assert len(rows) == int(enabled)
    if enabled:
        assert rows[0]["environment"] == environment
        assert rows[0]["profile_id"] == 42 and rows[0]["http_status"] == 200
        assert rows[0]["endpoint"] == "/terminals/checkouts/:id"
        assert rows[0]["outcome"] == "success" and rows[0]["state"] == "PENDING"
        assert rows[0]["duration_ms"] >= 0 and len(rows[0]["trace_id"]) == 32
    assert "secret-" not in caplog.text and "private-" not in caplog.text


@pytest.mark.parametrize("enabled", [False, True])
def test_http_failure_redacts_errors_and_does_not_retry(settings, monkeypatch, caplog, enabled):
    configure(settings, monkeypatch, enabled)
    error = HTTPError("https://secret-url", 403, "secret-detail", {}, io.BytesIO(json.dumps({
        "errors": [{"code": "INSUFFICIENT_SCOPES", "detail": "secret-token"},
                   {"code": "CUSTOMER_SECRET", "field": "secret-field"}]}).encode()))
    opener = Mock(open=Mock(side_effect=error))
    monkeypatch.setattr(square, "build_opener", Mock(return_value=opener))
    with pytest.raises(ValidationError):
        square.request("POST", "/devices/codes", {"secret": "secret-pairing-code"})
    assert opener.open.call_count == 1
    rows = records(caplog)
    assert len(rows) == int(enabled)
    if enabled:
        assert rows[0]["http_status"] == 403
        assert rows[0]["error_codes"] == ["INSUFFICIENT_SCOPES", "OTHER"]
        assert rows[0]["outcome"] == "rejected_or_failed"
    assert "secret" not in caplog.text and "CUSTOMER_SECRET" not in caplog.text


@pytest.mark.parametrize("mode", ["network", "json", "provider-error", "live-disabled"])
def test_failure_paths_remain_safe(settings, monkeypatch, caplog, mode):
    configure(settings, monkeypatch)
    settings.PAYMENTS_SQUARE_LIVE_ENABLED = False
    opener = response(monkeypatch, square, b"secret-invalid-json" if mode == "json" else
                      {"errors": [{"code": "SECRET", "detail": "secret-body"}]})
    if mode == "network":
        opener.open.side_effect = OSError("secret-network")
    connection = SimpleNamespace(environment="live", profile_id=1) if mode == "live-disabled" else None
    with pytest.raises(ValidationError):
        square.request("POST", "/payments", {"source_id": "secret-card-token"}, connection=connection)
    assert opener.open.call_count == (0 if mode == "live-disabled" else 1)
    assert records(caplog)[0]["outcome"] == "rejected_or_failed"
    assert "secret" not in caplog.text.lower()


@pytest.mark.parametrize("http_error", [False, True])
def test_oauth_uses_same_safe_diagnostics(settings, monkeypatch, caplog, http_error):
    configure(settings, monkeypatch)
    app = square_oauth.Application("live", "sq0idp-example", "secret-client", "https://example.invalid/callback/")
    result = {"access_token": "secret-access", "refresh_token": "secret-refresh"}
    opener = response(monkeypatch, square_oauth, result)
    if http_error:
        opener.open.side_effect = HTTPError("secret-url", 401, "secret-reason", {},
            io.BytesIO(b'{"errors":[{"code":"UNAUTHORIZED","detail":"secret-token"}]}'))
        with pytest.raises(ValidationError):
            app._request("/oauth2/token", {"code": "secret-code"})
    else:
        assert app._request("/oauth2/token", {"code": "secret-code"}) == result
    row = records(caplog)[0]
    assert row["endpoint"] == "/oauth2/token" and row["environment"] == "live"
    assert row["http_status"] == (401 if http_error else 200)
    assert "secret" not in caplog.text and opener.open.call_count == 1


def test_diagnostics_failure_cannot_change_provider_outcome(settings, monkeypatch):
    configure(settings, monkeypatch)
    response(monkeypatch, square, {"ok": True})
    monkeypatch.setattr(diagnostics.logger, "info", Mock(side_effect=OSError("logger unavailable")))
    assert square.request("GET", "/locations") == {"ok": True}


@pytest.mark.parametrize("path,expected", [("/locations/private", "/locations/:id"),
    ("/terminals/checkouts/private/cancel", "/terminals/checkouts/:id/cancel"),
    ("/oauth2/token/status", "/oauth2/token/status"), ("/secret/value/unknown", "other"),
    ("/payments?cursor=secret", "/payments")])
def test_endpoint_allowlist_removes_identifiers_and_queries(path, expected):
    assert diagnostics.endpoint(path) == expected


@pytest.mark.parametrize("value,expected", [([], []), ({"errors": "secret"}, ["OTHER"]),
    ({"errors": [{"code": ["secret"]}, "secret"]}, ["OTHER"])])
def test_malformed_error_payloads_are_safe(value, expected):
    assert diagnostics.error_codes(value) == expected
