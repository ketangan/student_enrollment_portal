# core/services/billing_stripe.py
"""
Stripe integration service — thin wrapper around the Stripe SDK.

All Stripe API calls live here so views stay thin and testable.
Never import stripe directly in views; always go through this module.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from django.conf import settings
from django.db import transaction
from core.services import feature_flags as ff

logger = logging.getLogger(__name__)

HOSTED_CUSTOMER_TEST = object()


def customer_test_key():
    from core.payments.accounts import customer_merchant
    from core.services.portal_environment import deployment_environment

    key = settings.CUSTOMER_PAYMENTS_TEST_SECRET_KEY
    if (deployment_environment() == "demo" and customer_merchant()
            and key.startswith(("sk_test_", "rk_test_"))
            and key not in (settings.PAYMENTS_STRIPE_TEST_SECRET_KEY, settings.STRIPE_SECRET_KEY)):
        return key


def customer_signing_secret():
    from core.payments.accounts import customer_merchant
    from core.services.portal_environment import deployment_environment

    secret = settings.CUSTOMER_PAYMENTS_TEST_WEBHOOK_SECRET
    if (deployment_environment() == "demo" and customer_merchant() and secret.startswith("whsec_")
            and secret not in (settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET, settings.STRIPE_WEBHOOK_SECRET,
                               *settings.APP_FEE_WEBHOOK_SECRETS.values())):
        return secret


def customer_transport():
    from core.services.portal_environment import deployment_environment
    if deployment_environment() == "demo":
        return HOSTED_CUSTOMER_TEST
    return sandbox_transport()


def _customer_client(reference):
    import stripe
    from django.core.exceptions import ValidationError
    from core.payments.accounts import customer_merchant

    key = customer_test_key()
    if not key or reference != customer_merchant() or not transaction.get_autocommit():
        raise ValidationError("Dedicated test merchant is unavailable.")
    client = stripe.StripeClient(key, stripe_version="2026-01-28.clover", max_network_retries=0,
                                 http_client=stripe.RequestsClient(timeout=10))
    account = _stripe_object_to_dict(client.v1.accounts.retrieve_current())
    if account.get("object") != "account" or account.get("id") != reference:
        raise ValidationError("Incorrect customer payment merchant.")
    return client


def _merchant_test_client(account_reference, *, scope="connected"):
    """Separate credentials and explicit account scope; cannot fall back to platform live billing."""
    from django.core.exceptions import ValidationError
    import stripe

    if scope == "customer_demo":
        return _customer_client(account_reference)
    key = getattr(settings, "PAYMENTS_STRIPE_TEST_SECRET_KEY", "")
    if (not key.startswith("sk_test_") or not account_reference.startswith("acct_")
            or scope not in {"connected", "platform_demo"}):
        raise ValidationError("Stripe sandbox checkout is not configured for this business.")
    options = {"stripe_account": account_reference}
    if scope == "platform_demo":
        if account_reference != settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID:
            raise ValidationError("Stripe sandbox account does not match its configuration.")
        if sandbox_transport():
            return _transport_client(sandbox_transport())
        options = {}
    return stripe.StripeClient(key, **options, max_network_retries=0,
        http_client=stripe.RequestsClient(timeout=10))


def merchant_test_checkout_ready():
    return getattr(settings, "PAYMENTS_STRIPE_TEST_SECRET_KEY", "").startswith("sk_test_")


def sandbox_transport():
    """An explicit local test fixture, never a deployment or environment switch."""
    from core.payments.accounts import isolated_payments
    if isolated_payments():
        return getattr(settings, "PAYMENTS_SANDBOX_TRANSPORT", None)


def _transport_client(respond):
    """Use the SDK serializer without handing any application credentials to tests."""
    import stripe
    from django.core.exceptions import PermissionDenied
    from core.payments.accounts import isolated_payments

    if not isolated_payments() or not callable(respond):
        raise PermissionDenied

    class LocalTransport(stripe.HTTPClient):
        name = "local"

        def request(self, method, url, headers, post_data=None):
            return respond(method, url, headers, post_data)

    return stripe.StripeClient("sk_test_local_fixture", stripe_version="2026-01-28.clover",
                               max_network_retries=0, http_client=LocalTransport())


def simulated_recurring_api(respond):
    return _transport_client(respond).v1


def recurring_api(respond):
    if respond is HOSTED_CUSTOMER_TEST:
        return _customer_client(settings.CUSTOMER_PAYMENTS_TEST_ACCOUNT_ID).v1
    return simulated_recurring_api(respond)


def create_order_checkout(attempt):
    """Shared one-time checkout transport; caller owns durable attempts and domain transitions."""
    from core.payments.models import PaymentRequest
    order = attempt.order
    client = _merchant_test_client(order.merchant_reference, scope=order.account.scope)
    metadata = {"payment_order": str(order.public_id), "payment_attempt": str(attempt.public_id),
                "purpose": order.purpose}
    method_options = {}
    if order.purpose == PaymentRequest.PURPOSE:
        # Standalone requests only settle cards. Never inherit booking methods.
        method_options["payment_method_types"] = ["card"]
    elif order.account.scope == "platform_demo":
        from django.core.exceptions import ValidationError
        configuration = settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG
        if not configuration.startswith("pmc_"):
            raise ValidationError("The booking sandbox payment methods are not configured.")
        method_options["payment_method_configuration"] = configuration
    result = client.v1.checkout.sessions.create(params={
        "mode": "payment", **method_options,
        "line_items": [{"price_data": {"currency": order.currency, "unit_amount": attempt.amount_cents,
            "product_data": {"name": order.description}}, "quantity": 1}],
        "metadata": metadata, "payment_intent_data": {"metadata": metadata},
        "client_reference_id": str(order.public_id),
        "success_url": attempt.success_url, "cancel_url": attempt.cancel_url,
        "expires_at": int(attempt.expires_at.timestamp()),
    }, options={"idempotency_key": f"payment-attempt:{attempt.public_id}"})
    return _stripe_object_to_dict(result)


def _find_payment_resource(resource, params, metadata_key, public_id):
    """Bounded lookup after an uncertain create. Absence is never proof money cannot move."""
    from django.core.exceptions import ValidationError

    matches = []
    for _ in range(3):
        page = _stripe_object_to_dict(resource.list(params={**params, "limit": 100}))
        matches.extend(row for row in page["data"] if row.get("metadata", {}).get(metadata_key) == str(public_id))
        if not page.get("has_more"):
            if len(matches) != 1:
                raise ValidationError("Provider lookup needs operator investigation; no unique match found.")
            return matches[0]
        params = {**params, "starting_after": page["data"][-1]["id"]}
    raise ValidationError("Provider lookup limit reached. Operator investigation is required.")


def retrieve_order_checkout(attempt):
    resource = _merchant_test_client(attempt.order.merchant_reference, scope=attempt.account.scope).v1.checkout.sessions
    if attempt.provider_session:
        return _stripe_object_to_dict(resource.retrieve(attempt.provider_session))
    return _find_payment_resource(resource, {"created": {"gte": int(attempt.created_at.timestamp()) - 60,
        "lte": int(attempt.expires_at.timestamp()) + 60}}, "payment_attempt", attempt.public_id)


def expire_order_checkout(attempt, session_id):
    resource = _merchant_test_client(attempt.order.merchant_reference, scope=attempt.account.scope).v1.checkout.sessions
    try:
        return _stripe_object_to_dict(resource.expire(session_id))
    except Exception:
        # Payment can win the expiry race, or the expiry response can be lost.
        return _stripe_object_to_dict(resource.retrieve(session_id))


def create_order_refund(refund):
    attempt = refund.attempt
    resource = _merchant_test_client(attempt.order.merchant_reference, scope=attempt.account.scope).v1.refunds
    return submit_order_refund(resource, refund)


def submit_order_refund(resource, refund):
    attempt = refund.attempt
    result = resource.create(params={
        "payment_intent": attempt.provider_intent, "amount": refund.amount_cents,
        "metadata": {"payment_refund": str(refund.public_id), "payment_order": str(attempt.order.public_id)},
    }, options={"idempotency_key": f"payment-refund:{refund.public_id}"})
    return _stripe_object_to_dict(result)


def retrieve_order_refund(refund):
    resource = _merchant_test_client(refund.attempt.order.merchant_reference, scope=refund.attempt.account.scope).v1.refunds
    return lookup_order_refund(resource, refund)


def lookup_order_refund(resource, refund):
    if refund.provider_refund:
        return _stripe_object_to_dict(resource.retrieve(refund.provider_refund))
    return _find_payment_resource(resource, {"payment_intent": refund.attempt.provider_intent},
        "payment_refund", refund.public_id)


def construct_merchant_test_event(payload, signature):
    """Dedicated booking test webhook. No platform-subscription event dispatch."""
    return _test_event(payload, signature, getattr(settings, "PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET", ""))


def construct_recurring_test_event(payload, signature):
    """Isolated recurring delivery, never authenticated by a booking destination."""
    from core.payments.accounts import isolated_payments
    from django.core.exceptions import ValidationError

    if not isolated_payments():
        return _test_event(payload, signature, customer_signing_secret() or "")
    secret = getattr(settings, "RECURRING_STRIPE_TEST_WEBHOOK_SECRET", "")
    if not isolated_payments() or not secret or secret in (
        getattr(settings, "PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET", ""),
        getattr(settings, "STRIPE_WEBHOOK_SECRET", ""),
        *getattr(settings, "APP_FEE_WEBHOOK_SECRETS", {}).values(),
    ):
        raise ValidationError("Separate recurring test verification is required.")
    return _test_event(payload, signature, secret)


def _test_event(payload, signature, secret):
    import stripe
    from django.core.exceptions import ValidationError

    if not secret.startswith("whsec_"):
        raise ValidationError("Sandbox webhook is not configured.")
    try:
        return _stripe_object_to_dict(stripe.Webhook.construct_event(payload, signature, secret))
    except (stripe.SignatureVerificationError, ValueError) as exc:
        raise ValidationError("Invalid webhook signature or payload.") from exc


# ---------------------------------------------------------------------------
# Stripe SDK — no module-level cache; reads settings on each call so that
# override_settings() in tests and STRIPE_MODE changes take effect immediately.
# ---------------------------------------------------------------------------

def _get_stripe():
    """Return the SDK when platform billing is configured; never mutate its global key."""
    secret = getattr(settings, "STRIPE_SECRET_KEY", "").strip()
    if not secret:
        logger.warning("STRIPE_SECRET_KEY not set — Stripe features disabled")
        return None

    try:
        import stripe

        return stripe
    except ImportError:
        logger.error("stripe package not installed — pip install stripe")
        return None


def is_stripe_configured() -> bool:
    """Return True if Stripe keys are present and SDK is available."""
    return _get_stripe() is not None and bool(
        getattr(settings, "STRIPE_PUBLISHABLE_KEY", "").strip()
    )


# ---------------------------------------------------------------------------
# Price helpers — lazy: read from Django settings at call time so that
# override_settings() works correctly in tests and STRIPE_MODE is respected.
# ---------------------------------------------------------------------------

_PRICE_SETTINGS = [
    ("STRIPE_PRICE_STARTER_MONTHLY", "starter_monthly", "Starter Monthly", "$49.99 / month", "starter", "month", False),
    ("STRIPE_PRICE_STARTER_ANNUAL",  "starter_annual",  "Starter Annual",  "$499 / year",   "starter", "year",  False),
    ("STRIPE_PRICE_PRO_MONTHLY",     "pro_monthly",     "Pro Monthly",     "$99 / month",   "pro",     "month", False),
    ("STRIPE_PRICE_PRO_ANNUAL",      "pro_annual",      "Pro Annual",      "$990 / year",   "pro",     "year",  False),
    ("STRIPE_PRICE_GROWTH_MONTHLY",  "growth_monthly",  "Growth Monthly",  "$199 / month",  "growth",  "month", False),
    ("STRIPE_PRICE_GROWTH_ANNUAL",   "growth_annual",   "Growth Annual",   "$1,990 / year", "growth",  "year",  False),
    ("STRIPE_PRICE_CUSTOM_MONTHLY",  "custom_monthly",  "Founder Monthly", "$24.99 / month", "custom", "month", True),
    ("STRIPE_PRICE_CUSTOM_ANNUAL",   "custom_annual",   "Founder Annual",  "$299 / year",   "custom",  "year",  True),
]

FOUNDER_PRICING_FLAG = "founder_pricing_enabled"


def _price(setting_name: str) -> str:
    return getattr(settings, setting_name, "").strip()


def is_founder_pricing_enabled(school) -> bool:
    """Return True when a school is explicitly allowed to see founder checkout."""
    flags = getattr(school, "feature_flags", None) or {}
    return bool(flags.get(FOUNDER_PRICING_FLAG))


def get_pricing_options(*, include_private: bool = False) -> list[dict]:
    """Return configured Stripe prices.

    Private prices are hidden from the normal plan picker unless a caller opts
    in explicitly after checking school-level eligibility.
    """
    options = []
    for setting_name, option_id, name, amount, plan, interval, is_private in _PRICE_SETTINGS:
        if is_private and not include_private:
            continue
        price_id = _price(setting_name)
        if price_id:
            options.append({
                "id": option_id,
                "price_id": price_id,
                "name": name,
                "amount": amount,
                "plan": plan,
                "interval": interval,
                "is_private": is_private,
            })
    return options


def get_founder_pricing_options() -> list[dict]:
    """Return private founder/custom checkout prices only."""
    return [
        opt for opt in get_pricing_options(include_private=True)
        if opt["plan"] == "custom"
    ]


def get_founder_pricing_option(interval: str) -> dict | None:
    """Return one founder price by billing interval: month/monthly/year/annual."""
    normalized = {
        "monthly": "month",
        "month": "month",
        "annual": "year",
        "year": "year",
    }.get((interval or "").strip().lower())
    if not normalized:
        return None
    for option in get_founder_pricing_options():
        if option["interval"] == normalized:
            return option
    return None


# ---------------------------------------------------------------------------
# Map Stripe price → plan name
# ---------------------------------------------------------------------------
def price_to_plan(price_id: str) -> str | None:
    """Map a Stripe Price ID to an internal plan name, or None if unknown."""
    plan_map = {"starter": ["STRIPE_PRICE_STARTER_MONTHLY", "STRIPE_PRICE_STARTER_ANNUAL"],
                "pro":     ["STRIPE_PRICE_PRO_MONTHLY",     "STRIPE_PRICE_PRO_ANNUAL"],
                "growth":  ["STRIPE_PRICE_GROWTH_MONTHLY",  "STRIPE_PRICE_GROWTH_ANNUAL"],
                "custom":  ["STRIPE_PRICE_CUSTOM_MONTHLY",  "STRIPE_PRICE_CUSTOM_ANNUAL"]}
    for plan, setting_names in plan_map.items():
        for sname in setting_names:
            pid = _price(sname)
            if pid and pid == price_id:
                return plan
    return None


def _stripe_object_to_dict(value) -> dict:
    """Return a plain dict for Stripe SDK resources and test dictionaries."""
    # An SDK ListObject with zero rows is falsy but still has data and has_more.
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    if hasattr(value, "to_dict_recursive"):
        return value.to_dict_recursive()
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return {}


# ---------------------------------------------------------------------------
# Checkout Session
# ---------------------------------------------------------------------------
def create_checkout_session(
    *,
    school,
    price_id: str,
    success_url: str,
    cancel_url: str,
    customer_email: str | None = None,
) -> str | None:
    """Create a Stripe Checkout Session. Returns the session URL or None on error."""
    if school.subscription_checkout_paused:
        return None
    from core.services.school_pricing import uses_school_pricing
    if uses_school_pricing(school):
        # Negotiated schools must use their validated offer, never the legacy price picker.
        return None
    stripe = _get_stripe()
    if not stripe:
        return None

    params: dict = {
        "mode": "subscription",
        "line_items": [{"price": price_id, "quantity": 1}],
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": str(school.id),  # For Stripe Dashboard lookup
        "metadata": {"school_slug": school.slug, "school_id": str(school.id)},
        "subscription_data": {
            "metadata": {"school_slug": school.slug, "school_id": str(school.id)},
        },
    }

    # CRITICAL: In subscription mode, never send both customer AND customer_email.
    # Only reuse an existing Stripe customer for a reconciled active subscription.
    # Trial rows can contain stale customer IDs after failed webhooks or Stripe mode
    # switches; sending those IDs makes live Checkout fail before the user can pay.
    if school.has_active_stripe_subscription:
        params["customer"] = school.stripe_customer_id
    elif customer_email:
        params["customer_email"] = customer_email

    try:
        session = stripe.checkout.Session.create(**params, api_key=settings.STRIPE_SECRET_KEY.strip())
        return session.url
    except Exception:
        logger.exception("Failed to create Stripe Checkout session for %s", school.slug)
        return None


# ---------------------------------------------------------------------------
# Customer Portal
# ---------------------------------------------------------------------------
def create_portal_session(*, school, return_url: str) -> str | None:
    """Create a Stripe Billing Portal session. Returns the URL or None."""
    if school.subscription_checkout_paused:
        return None
    stripe = _get_stripe()
    if not stripe or not school.stripe_customer_id:
        return None

    try:
        from core.services.school_pricing import portal_configuration, uses_school_pricing
        extra = {"configuration": portal_configuration(school)} if uses_school_pricing(school) else {}
        session = stripe.billing_portal.Session.create(
            customer=school.stripe_customer_id,
            return_url=return_url,
            api_key=settings.STRIPE_SECRET_KEY.strip(),
            **extra,
        )
        return session.url
    except Exception:
        logger.exception("Failed to create Stripe portal session for %s", school.slug)
        return None


# ---------------------------------------------------------------------------
# Webhook verification
# ---------------------------------------------------------------------------
def construct_webhook_event(payload: bytes, sig_header: str) -> dict | None:
    """Verify + construct a Stripe webhook event. Returns event or None."""
    stripe = _get_stripe()
    if not stripe:
        return None

    secret = getattr(settings, "STRIPE_WEBHOOK_SECRET", "").strip()
    if not secret:
        logger.error("STRIPE_WEBHOOK_SECRET not set — cannot verify webhook")
        return None

    try:
        return _stripe_object_to_dict(stripe.Webhook.construct_event(payload, sig_header, secret))
    except (stripe.error.SignatureVerificationError, ValueError):
        logger.warning("Stripe webhook signature or payload invalid")
        return None


def is_platform_event(event):
    """A valid Stripe signature alone does not establish account or environment."""
    mode = settings.STRIPE_MODE
    live = event.get("livemode")
    obj = event.get("data", {}).get("object", {})
    return (
        mode in ("live", "test")
        and live is (mode == "live")
        and obj.get("livemode", live) is live
        and not event.get("account")
    )


# ---------------------------------------------------------------------------
# Webhook handlers — keep idempotent
# ---------------------------------------------------------------------------
def retrieve_billing_invoice(invoice_id):
    stripe = _get_stripe()
    if stripe is None:
        raise RuntimeError("Stripe billing is not configured")
    return _stripe_object_to_dict(stripe.Invoice.retrieve(invoice_id, api_key=settings.STRIPE_SECRET_KEY))


def retrieve_billing_subscription(subscription_id):
    stripe = _get_stripe()
    if stripe is None:
        raise RuntimeError("Stripe billing is not configured")
    return _stripe_object_to_dict(stripe.Subscription.retrieve(subscription_id, api_key=settings.STRIPE_SECRET_KEY.strip()))


def construct_application_fee_event(school, payload, signature):
    from django.core.exceptions import ValidationError
    import stripe
    secret = settings.APP_FEE_WEBHOOK_SECRETS.get(school.slug)
    if not secret:
        raise ValidationError("School payment webhook is not configured")
    try:
        return _stripe_object_to_dict(stripe.Webhook.construct_event(payload, signature, secret))
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise ValidationError("Payment webhook signature is invalid") from exc


def _sync_subscription_dates(school, subscription):
    def as_datetime(value):
        if not value:
            return None
        try:
            return datetime.fromtimestamp(int(value), tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return None

    items = subscription.get("items", {}).get("data", [])
    period_end = items[0].get("current_period_end") if items else None
    school.stripe_cancel_at = as_datetime(subscription.get("cancel_at"))
    school.stripe_cancel_at_period_end = bool(subscription.get("cancel_at_period_end"))
    school.stripe_current_period_end = as_datetime(period_end or subscription.get("current_period_end"))


@transaction.atomic
def handle_checkout_completed(session_data: dict) -> None:
    """Handle checkout.session.completed — link Stripe customer + subscription to school."""
    from core.models import School

    session_data = _stripe_object_to_dict(session_data)
    metadata = session_data.get("metadata") or {}
    school_slug = metadata.get("school_slug")
    if not school_slug:
        logger.warning(
            "Stripe webhook checkout.session.completed: missing school_slug in metadata"
        )
        return

    customer_id = session_data.get("customer", "")
    subscription_id = session_data.get("subscription", "")

    try:
        school = School.objects.select_for_update().get(slug=school_slug)
    except School.DoesNotExist:
        logger.warning(
            "Stripe webhook checkout.session.completed: school %s not found",
            school_slug
        )
        return

    from core.services.school_pricing import reconcile_checkout, uses_school_pricing
    if uses_school_pricing(school):
        reconcile_checkout(school, session_data)
        return

    if not subscription_id or not customer_id:
        return
    same_subscription = subscription_id == school.stripe_subscription_id
    replacing = bool(school.stripe_subscription_id and not same_subscription)
    if replacing and (school.has_active_stripe_subscription or school.is_payment_overdue):
        logger.warning("Ignoring checkout for a different subscription on school %s", school.slug)
        return

    if same_subscription and school.stripe_subscription_status == "canceled":
        return
    if metadata.get("school_id") not in (None, str(school.pk)):
        raise ValueError("Could not verify checkout school")

    # Even a checkout with inline prices can arrive after cancellation.
    sub = retrieve_billing_subscription(subscription_id)
    owner = sub.get("metadata") or {}
    if (
        not sub.get("status")
        or sub.get("id") != subscription_id
        or sub.get("customer") != customer_id
        or owner.get("school_id") not in (None, str(school.pk))
        or owner.get("school_slug") not in (None, school.slug)
        or (replacing and not owner.get("school_slug"))
    ):
        raise ValueError("Could not verify checkout subscription")
    subscription_status = sub["status"]
    if subscription_status == "incomplete":
        # Checkout may finish before the first payment. Bind the verified IDs
        # so the later subscription update can finish activation on its own.
        school.stripe_customer_id = customer_id
        school.stripe_subscription_id = subscription_id
        school.stripe_subscription_status = subscription_status
        school.save(update_fields=[
            "stripe_customer_id", "stripe_subscription_id", "stripe_subscription_status",
        ])
        return
    if subscription_status == "incomplete_expired":
        return
    if subscription_status == "canceled":
        if same_subscription:
            handle_subscription_deleted(sub)
        return
    _sync_subscription_dates(school, sub)
    line_items = sub.get("items", {}).get("data", [])

    school.stripe_customer_id = customer_id
    school.stripe_subscription_id = subscription_id

    if line_items:
        price_id = line_items[0].get("price", {}).get("id", "")
        plan = price_to_plan(price_id)
        if plan:
            school.plan = plan

    school.stripe_subscription_status = subscription_status
    if subscription_status in ("active", "trialing", "past_due", "unpaid") and school.plan != ff.PLAN_TRIAL:
        school.is_active = True  # Reactivate only after checkout maps to a paid/internal plan.
    school.save(
        update_fields=[
            "stripe_customer_id",
            "stripe_subscription_id",
            "stripe_subscription_status",
            "plan",
            "is_active",
            "stripe_cancel_at",
            "stripe_cancel_at_period_end",
            "stripe_current_period_end",
        ]
    )
    from core.services.billing_invoices import refresh_payment_grace
    refresh_payment_grace(school)
    logger.info(
        "Stripe webhook checkout.session.completed: school=%s customer=%s subscription=%s plan=%s is_active=True",
        school.slug,
        customer_id,
        subscription_id,
        school.plan,
    )


@transaction.atomic
def handle_subscription_updated(subscription_data: dict, *, from_webhook=False) -> None:
    """Handle customer.subscription.updated — sync status + plan."""
    from core.models import School

    subscription_data = _stripe_object_to_dict(subscription_data)
    sub_id = subscription_data.get("id", "")
    if not sub_id:
        return
    status = subscription_data.get("status", "")

    school = School.objects.select_for_update().filter(stripe_subscription_id=sub_id).first()
    # Fallback: sometimes early events include metadata.school_slug
    if not school:
        meta_slug = (subscription_data.get("metadata") or {}).get("school_slug")
        if meta_slug:
            school = School.objects.select_for_update().filter(slug=meta_slug, stripe_subscription_id="").first()
            if not school and (subscription_data.get("metadata") or {}).get("billing_checkout"):
                school = School.objects.select_for_update().filter(slug=meta_slug).first()

    if not school:
        logger.warning(
            "Stripe webhook customer.subscription.updated: no school found for subscription %s",
            sub_id
        )
        return

    # A final cancellation is terminal for this ID. A new checkout binds a new ID.
    if school.stripe_subscription_id == sub_id and school.stripe_subscription_status == "canceled":
        return

    from core.models import SchoolBillingCheckout
    from core.services.school_pricing import apply_subscription
    negotiated = bool((subscription_data.get("metadata") or {}).get("billing_checkout")) or SchoolBillingCheckout.objects.filter(
        offer__school=school, subscription_id=sub_id,
    ).exists()
    if not negotiated and school.stripe_subscription_id != sub_id:
        # A metadata match alone cannot activate or cancel an unbound school.
        return
    if negotiated or from_webhook:
        # Re-read under the same school lock as checkout and cancellation.
        subscription_data = retrieve_billing_subscription(sub_id)
        status = subscription_data.get("status", "")
        if (subscription_data.get("id") != sub_id or not status
                or (school.stripe_subscription_id == sub_id and school.stripe_customer_id
                    and subscription_data.get("customer") != school.stripe_customer_id)):
            raise ValueError("Could not verify subscription update")
    if negotiated and not apply_subscription(school, subscription_data):
        return
    school.stripe_subscription_status = status
    if not negotiated and status in ("incomplete", "incomplete_expired"):
        school.save(update_fields=["stripe_subscription_status"])
        return

    # Determine plan from the subscription's current price
    items = subscription_data.get("items", {}).get("data", [])
    if items and not negotiated:
        price_id = items[0].get("price", {}).get("id", "")
        plan = price_to_plan(price_id)
        if plan:
            school.plan = plan

    _sync_subscription_dates(school, subscription_data)

    # Sync is_active based on subscription status
    if status in ("active", "trialing"):
        # Subscription is active — ensure school is accessible (idempotent)
        school.is_active = True
    elif status == "canceled" and not (school.stripe_cancel_at or school.stripe_cancel_at_period_end):
        # Immediately canceled with no remaining access period — lock school
        school.is_active = False
    # past_due / unpaid: do not change is_active — grace period, school retains access

    school.save(update_fields=[
        "stripe_subscription_status", "plan", "stripe_cancel_at", "stripe_cancel_at_period_end", "stripe_current_period_end", "is_active"
    ] + (["stripe_customer_id", "stripe_subscription_id", "feature_flags"] if negotiated else []))
    if negotiated:
        from core.services.billing_invoices import refresh_payment_grace
        refresh_payment_grace(school)
    logger.info(
        "Stripe webhook customer.subscription.updated: school=%s status=%s plan=%s is_active=%s",
        school.slug,
        status,
        school.plan,
        school.is_active,
    )


@transaction.atomic
def handle_subscription_deleted(subscription_data: dict) -> None:
    """Handle customer.subscription.deleted — lock school, keep plan."""
    from core.models import School

    subscription_data = _stripe_object_to_dict(subscription_data)
    sub_id = subscription_data.get("id", "")
    if not sub_id:
        return

    school = School.objects.select_for_update().filter(stripe_subscription_id=sub_id).first()
    if not school:
        logger.warning(
            "Stripe webhook customer.subscription.deleted: no school found for subscription %s",
            sub_id
        )
        return

    school.stripe_subscription_status = "canceled"
    school.is_active = False  # Lock the school (Option A: no revert to trial)
    # Keep school.plan unchanged — preserves what they had
    school.stripe_cancel_at = None
    school.stripe_cancel_at_period_end = False
    school.stripe_current_period_end = None
    school.save(update_fields=[
        "stripe_subscription_status", "is_active", "stripe_cancel_at", "stripe_cancel_at_period_end", "stripe_current_period_end"
    ])
    logger.info(
        "Stripe webhook customer.subscription.deleted: school=%s plan=%s locked (is_active=False)",
        school.slug,
        school.plan,
    )


# ---------------------------------------------------------------------------
# Per-school application fee PaymentIntents
# These use the school's OWN Stripe keys, not the platform keys.
# ---------------------------------------------------------------------------

def _application_fee_key(school):
    from core.services.portal_environment import require_deployment_school, validate_deployment_stripe_key
    require_deployment_school(school)
    secret_key = (school.app_fee_stripe_secret_key or "").strip()
    if not secret_key:
        raise ValueError(f"School {school.slug} has no app_fee_stripe_secret_key configured")
    validate_deployment_stripe_key(secret_key)
    return secret_key


def create_application_fee_intent(
    *,
    school,
    amount_cents: int,
    currency: str = "usd",
    metadata: dict | None = None,
    idempotency_key: str | None = None,
) -> tuple[str, str]:
    """
    Create a PaymentIntent on the school's Stripe account.
    Returns (client_secret, payment_intent_id).
    Raises stripe.error.StripeError or ImportError on failure.
    """
    try:
        import stripe
    except ImportError:
        raise ImportError("stripe package not installed — pip install stripe")

    secret_key = _application_fee_key(school)

    intent = stripe.PaymentIntent.create(
        amount=amount_cents,
        currency=currency,
        metadata=metadata or {},
        automatic_payment_methods={"enabled": True},
        api_key=secret_key,
        **({"idempotency_key": idempotency_key} if idempotency_key else {}),
    )
    return intent.client_secret, intent.id


def retrieve_application_fee_intent(*, school, payment_intent_id: str):
    """
    Retrieve a PaymentIntent from the school's Stripe account.
    Returns the PaymentIntent object.
    Raises stripe.error.StripeError or ImportError on failure.
    """
    try:
        import stripe
    except ImportError:
        raise ImportError("stripe package not installed — pip install stripe")

    secret_key = _application_fee_key(school)

    return stripe.PaymentIntent.retrieve(payment_intent_id, api_key=secret_key)
