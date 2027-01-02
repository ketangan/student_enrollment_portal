"""Explicit, local-only Stripe CLI transport. No credential loading in Django."""
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qsl, urlsplit

from django.core.exceptions import ValidationError

from core.payments.accounts import isolated_payments

PROJECT = "pontora-customer-payments"
VERSION = "2026-01-28.clover"
ROUTES = {
    "get": r"account|balance|payment_method_configurations|checkout/sessions(?:/cs_test_\w+)?|"
           r"subscriptions/sub_\w+|customers/cus_\w+|invoices(?:/in_\w+)?|invoice_payments|"
           r"payment_intents/pi_\w+|events|refunds(?:/re_\w+)?",
    "post": r"checkout/sessions|checkout/sessions/cs_test_\w+/expire|refunds|subscriptions/sub_\w+",
    "delete": r"subscriptions/sub_\w+",
}


def require(condition):
    if not condition:
        raise ValidationError("Unverified Stripe sandbox request or response.")


class Sandbox:
    def __init__(self, account):
        require(isolated_payments() and not os.environ.get("CI") and re.fullmatch(r"acct_[A-Za-z0-9]+", account))
        self.account = account
        self.sessions = set()
        self.subscriptions = set()
        self.invoices = set()
        self.payments = set()
        self.verify()
        require(self.read("balance").get("livemode") is False)

    def _run(self, *args):
        env = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR", "USER") if k in os.environ}
        profile = Path.home() / ".config" / "stripe" / (PROJECT + ".toml")
        try:
            result = subprocess.run(
                ["stripe", "--config", str(profile), "--project-name", PROJECT, "--color", "off", *args],
                capture_output=True, text=True, env=env, timeout=30, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            raise ValidationError("Stripe CLI unavailable or request timed out.") from None
        require(result.returncode == 0)
        return result.stdout

    def verify(self):
        listing = self._run("login", "list")
        require("Authorized (1 accounts)" in listing and "Pontora Customer Payments" in listing
                and "sandbox" in listing and re.findall(r"acct_[A-Za-z0-9]+", listing) == [self.account])
        require(self.read("account").get("id") == self.account)

    def read(self, path, **query):
        return self.request("get", path, list(query.items()))

    def request(self, method, path, fields, key=None):
        require(isolated_payments() and not os.environ.get("CI")
                and re.fullmatch(ROUTES.get(method, r"(?!)"), path))
        params = dict(fields)
        require(len(params) == len(fields))
        if method != "get":
            self.verify()
            if path.startswith("subscriptions/"):
                require(path.split("/")[1] in self.subscriptions)
                require(params == ({"invoice_now": "false", "prorate": "false"} if method == "delete"
                                   else {"cancel_at_period_end": "true"}))
            elif path.endswith("/expire"):
                require(not params and path.split("/")[2] in self.sessions)
            elif path == "refunds":
                require(key and params.get("payment_intent") in self.payments and
                        set(params) == {"payment_intent", "amount", "metadata[payment_refund]", "metadata[payment_order]"})
            else:
                require(key and params.get("payment_method_types[0]") == "card"
                        and (params.get("mode"), params.get("metadata[purpose]")) in
                        {("payment", "payment_request"), ("subscription", "recurring_invoice")}
                        and all((k in {"mode", "client_reference_id", "payment_method_types[0]", "expires_at",
                                      "success_url", "cancel_url", "consent_collection[terms_of_service]",
                                      "custom_text[terms_of_service_acceptance][message]"}
                                 or k.startswith(("line_items[0][", "metadata[", "payment_intent_data[metadata][",
                                                  "subscription_data[metadata]["))) and "@" not in v for k, v in fields))
                for field in ("success_url", "cancel_url"):
                    target = urlsplit(params.get(field, ""))
                    require(target.scheme == "http" and target.hostname in ("127.0.0.1", "localhost", "::1"))
        args = [method, "/v1/" + path, "--confirm", "-v", VERSION]
        for name, value in fields:
            args.extend(["-d", f"{name}={value}"])
        if key:
            args.extend(["-i", key])
        output = self._run(*args)
        try:
            obj = json.loads(output[output.index("{"):output.rindex("}") + 1])
        except ValueError:
            raise ValidationError("No JSON from Stripe CLI.") from None
        require(not re.search(r'"livemode":\s*true', json.dumps(obj)))
        if "error" in obj:
            error = obj["error"]
            code = error.get("code") or error.get("type", "unknown")
            raise ValidationError("Stripe rejected " + method + " " + path.split("/")[0] + ": " + code)
        if path == "account":
            require(obj.get("id") == self.account)
        if path == "checkout/sessions" and method == "post":
            require(obj.get("livemode") is False and obj["id"].startswith("cs_test_"))
            self.sessions.add(obj["id"])
        if obj.get("object") == "checkout.session" and obj.get("id") in self.sessions:
            if obj.get("subscription"):
                self.subscriptions.add(obj["subscription"])
            if obj.get("payment_intent"):
                self.payments.add(obj["payment_intent"])
        if path == "invoices" and params.get("subscription") in self.subscriptions:
            for row in obj["data"]:
                details = (row.get("parent") or {}).get("subscription_details") or {}
                if details.get("subscription") == params["subscription"]:
                    self.invoices.add(row["id"])
        if path == "invoice_payments" and params.get("invoice") in self.invoices:
            for row in obj["data"]:
                if (row.get("invoice") == params["invoice"] and row.get("status") == "paid"
                        and row["payment"].get("payment_intent")):
                    self.payments.add(row["payment"]["payment_intent"])
        return obj

    def __call__(self, method, url, headers, post_data):
        target = urlsplit(url)
        require(target.scheme == "https" and target.netloc == "api.stripe.com"
                and target.path.startswith("/v1/") and headers["Stripe-Version"] == VERSION
                and "Stripe-Account" not in headers and "Stripe-Context" not in headers)
        fields = parse_qsl(target.query or post_data or "", keep_blank_values=True)
        obj = self.request(method, target.path[4:], fields, headers.get("Idempotency-Key"))
        return json.dumps(obj), 200, {}
