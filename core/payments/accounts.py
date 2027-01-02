"""Explicit test-merchant scopes, independent of platform subscription mode."""
import os
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError

from .models import PaymentAccount
from core.services.portal_environment import deployment_environment


def isolated_payments():
    return os.environ.get("DJANGO_SETTINGS_MODULE") == "testing.settings" and deployment_environment() is None


def customer_scope():
    if isolated_payments():
        return PaymentAccount.Scope.PLATFORM_DEMO
    if deployment_environment() == "demo":
        return PaymentAccount.Scope.CUSTOMER_DEMO


def customer_merchant():
    if isolated_payments():
        return settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID
    account = settings.CUSTOMER_PAYMENTS_TEST_ACCOUNT_ID
    if (deployment_environment() == "demo" and re.fullmatch(r"acct_[a-zA-Z0-9]{1,95}", account)
            and account != settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID):
        return account


def hosted_collection_ready():
    from core.services.billing_stripe import customer_signing_secret, customer_test_key
    origin = urlsplit(settings.DEMO_BASE_URL)
    return bool(deployment_environment() == "demo" and customer_merchant()
                and origin.scheme == "https" and origin.hostname and not origin.username
                and origin.path in ("", "/") and not origin.query and not origin.fragment
                and customer_test_key() and customer_signing_secret())


def request_fixtures():
    """Only the isolated test runner can provision standalone requests."""
    if not isolated_payments():
        return {}
    return {pk: enabled for pk, enabled in getattr(settings, "PAYMENT_REQUEST_FIXTURES", {}).items()
            if isinstance(enabled, bool)}


def request_sandbox(school):
    """Absent = unavailable, False = servicing only. Booking settings never grant access."""
    if not school.is_demo:
        return None
    if isolated_payments():
        return request_fixtures().get(school.pk)
    merchant = customer_merchant()
    if merchant:
        return PaymentAccount.objects.filter(school=school, scope=PaymentAccount.Scope.CUSTOMER_DEMO,
            provider="stripe", environment="test", reference=merchant).values_list("enabled", flat=True).first()


def recurring_checkout_configured():
    return bool(customer_merchant() if not isolated_payments() else getattr(settings, "RECURRING_SIMULATOR", None))


def request_collection_ready(school, account):
    from core.models import SchoolAdminMembership
    from .providers import ready
    return bool(
        request_sandbox(school) is True and school.is_active and not school.is_access_expired
        and account and account.enabled and account.school_id == school.pk
        and account.scope == customer_scope() and account.environment == "test"
        and account.provider == "stripe" and account.reference.startswith("acct_")
        and account.reference == customer_merchant()
        and (hosted_collection_ready() if not isolated_payments() else (
            settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG.startswith("pmc_")
            and settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET.startswith("whsec_") and ready(account)))
        and SchoolAdminMembership.objects.filter(
            school=school, role="owner", is_active=True, user__is_staff=True,
            user__is_active=True, user__is_superuser=False,
        ).exists()
    )


def validate_scope(account):
    from core.services.portal_environment import deployment_environment, require_deployment_school
    require_deployment_school(account.school)
    if deployment_environment() == "demo" and account.environment != "test":
        raise ValidationError("The demo portal accepts sandbox payment accounts only.")
    if account.provider == "square":
        from .square import validate_account
        return validate_account(account)
    if account.provider != "stripe":
        raise ValidationError("Unsupported payment provider.")
    if account.scope == PaymentAccount.Scope.CUSTOMER_DEMO:
        if (deployment_environment() != "demo" or not account.school.is_demo or account.environment != "test"
                or account.reference != customer_merchant()):
            raise ValidationError("Customer payments require the dedicated demo account.")
        return
    if account.scope == PaymentAccount.Scope.CONNECTED:
        return
    if (account.scope != PaymentAccount.Scope.PLATFORM_DEMO or not account.school.is_demo
            or not account.reference.startswith("acct_")
            or account.reference != settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID):
        raise ValidationError("Shared sandbox checkout requires a demo business and the configured test account.")


def matches_event_account(account, event, *, customer=False):
    if account.provider != "stripe":
        return False
    validate_scope(account)
    if account.scope == PaymentAccount.Scope.CUSTOMER_DEMO:
        return customer and event.get("account") is None
    if customer:
        return False
    if account.scope == PaymentAccount.Scope.PLATFORM_DEMO:
        # Platform events have no connected-account envelope. The dedicated signing
        # secret plus order/attempt metadata bind them to the configured sandbox.
        return event.get("account") is None
    return event.get("account") == account.reference
