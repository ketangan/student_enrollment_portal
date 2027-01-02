"""Only synthetic CLI responses. Never touch the developer's Stripe profile."""
import json
import subprocess
from urllib.parse import urlencode

import pytest
from django.core.exceptions import ValidationError

from testing.stripe_transport import PROJECT, VERSION, Sandbox


@pytest.fixture
def cli(monkeypatch):
    responses = {"login": "Authorized (1 accounts) Pontora Customer Payments sandbox acct_test",
                 "/v1/account": {"id": "acct_test"}, "/v1/balance": {"livemode": False}}
    calls = []

    def run(argv, **options):
        assert set(options["env"]) <= {"PATH", "HOME", "USER", "TMPDIR"}
        assert "--live" not in argv and PROJECT in argv
        assert not any("sensitive" in arg for arg in argv)
        calls.append(argv)
        route = "login" if "login" in argv else next(arg for arg in argv if arg.startswith("/v1/"))
        value = responses[route]
        return subprocess.CompletedProcess(argv, 0, value if isinstance(value, str) else json.dumps(value))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("STRIPE_API_KEY", "sensitive")
    return responses, calls


@pytest.mark.parametrize("bad", ["profile", "account", "live", "invalid", "ci"])
def test_reject_wrong_environment(cli, monkeypatch, bad):
    responses, _ = cli
    if bad == "profile":
        responses["login"] += " acct_other"
    elif bad == "account":
        responses["/v1/account"] = {"id": "acct_other"}
    elif bad == "live":
        responses["/v1/balance"] = {"livemode": True}
    elif bad == "invalid":
        responses["/v1/balance"] = "unparseable"
    else:
        monkeypatch.setenv("CI", "1")
    with pytest.raises(ValidationError):
        Sandbox("acct_test")


def test_cli_scopes_and_encoding(cli):
    responses, calls = cli
    s = Sandbox("acct_test")
    headers = {"Stripe-Version": VERSION, "Authorization": "sensitive", "Idempotency-Key": "key"}
    url = "https://api.stripe.com/v1/checkout/sessions"
    params = {"mode": "subscription", "metadata[purpose]": "recurring_invoice",
              "payment_method_types[0]": "card", "line_items[0][price_data][product_data][name]": "Piano & Art",
              "success_url": "http://localhost:8765/ok", "cancel_url": "http://localhost:8765/back"}
    for change in ({"success_url": "https://elsewhere.invalid/"}, {"customer": "cus_other"},
                   {"metadata[purpose]": "booking"}, {"payment_method_types[1]": "other"},
                   {"metadata[contact]": "nobody@example.com"}):
        with pytest.raises(ValidationError):
            s("post", url, headers, urlencode({**params, **change}))
    for endpoint in (url.replace("api.stripe.com", "elsewhere.invalid"), url + "/../customers"):
        with pytest.raises(ValidationError):
            s("post", endpoint, headers, urlencode(params))
    with pytest.raises(ValidationError):
        s("post", url, {**headers, "Stripe-Account": "acct_other"}, urlencode(params))
    with pytest.raises(ValidationError):
        s("post", url, headers, urlencode(params) + "&mode=payment")
    responses["/v1/checkout/sessions"] = {"id": "cs_test_first", "object": "checkout.session", "livemode": False}
    s("post", url, headers, urlencode(params))
    assert calls[-1][-2:] == ["-i", "key"]
    assert all(f"{name}={value}" in calls[-1] for name, value in params.items())
    assert calls[-3][-2:] == ["login", "list"]
    assert "/v1/account" in calls[-2]
    assert s.sessions == {"cs_test_first"}
    responses["/v1/checkout/sessions"] = {"error": {"code": "invalid_request", "message": "sensitive"}}
    with pytest.raises(ValidationError, match="invalid_request") as exc:
        s("post", url, headers, urlencode(params))
    assert "sensitive" not in str(exc.value)


def test_no_unrelated_refund_or_cancellation(cli):
    responses, _ = cli
    s = Sandbox("acct_test")
    responses["/v1/invoice_payments"] = {"data": [
        {"invoice": "in_other", "status": "paid", "payment": {"payment_intent": "pi_other"}}]}
    s.read("invoice_payments", invoice="in_other")
    assert not s.payments
    with pytest.raises(ValidationError):
        s.request("post", "refunds", [("payment_intent", "pi_other"), ("amount", "100"),
                                       ("metadata[payment_refund]", "a"), ("metadata[payment_order]", "b")], "key")
    with pytest.raises(ValidationError):
        s.request("delete", "subscriptions/sub_other", [("prorate", "false"), ("invoice_now", "false")])
    responses["/v1/invoices"] = {"data": [{"livemode": True}]}
    with pytest.raises(ValidationError):
        s.read("invoices")
