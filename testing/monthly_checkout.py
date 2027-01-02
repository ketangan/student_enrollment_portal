"""Offline provider responses for the isolated test runner. No credentials or network."""
from datetime import UTC, datetime, time
from uuid import uuid4

from django.core.cache import cache
from django.utils import timezone

from core.payments import recurring
from core.payments.models import RecurringAuthorization, RecurringInvoice


def _binding(item):
    auth = item.authorization
    return recurring.Subscription(item.public_id, item.merchant_reference, auth.customer.provider_customer,
                                  auth.provider_subscription, False)


def authorize(item, terms):
    customer = "cus_" + uuid4().hex
    binding = recurring.Subscription(item.public_id, item.merchant_reference, customer, "sub_" + uuid4().hex, False)
    proof = recurring.CustomerProof(item.school_id, binding.merchant, item.setup_key, customer, uuid4(), False)
    auth = recurring.confirm_setup(
        item.school, binding, proof=proof, provider_setup="cs_test_" + uuid4().hex,
        accepted_at=timezone.now(), accepted_terms=terms, consent=True, status="active",
        amount_cents=item.amount_cents, currency="usd", interval="month", first_charge=item.first_charge,
    )
    if not isinstance(auth, RecurringAuthorization):
        return None
    _paid(item, binding, "in_" + uuid4().hex, item.first_charge)
    return auth


def _paid(item, binding, reference, start):
    result = recurring.record_invoice(item.school, recurring.InvoiceSnapshot(
        binding, reference, start, recurring._next(item.first_charge, start), item.amount_cents, "usd",
        "paid", timezone.now(), item.amount_cents, "pi_" + uuid4().hex))
    if not isinstance(result, RecurringInvoice) or not result.paid_at:
        raise ValueError("Simulated settlement was not confirmed.")


def recover(item, invoice):
    _paid(item, _binding(item), invoice.provider_invoice, invoice.period_start)


def cancel(item, boundary):
    recurring.confirm_cancellation(
        item.school, _binding(item), status="ending" if boundary else "ended",
        effective_at=datetime.combine(boundary, time.min, tzinfo=UTC) if boundary else timezone.now(),
    )


def _method_key(item):
    return f"simulated-method:{item.school_id}:{item.authorization.provider_subscription}"


def method(item):
    return cache.get(_method_key(item), "original")


def change_method(item):
    # Fake provider state only. Neither card data nor a new payment enters Pontora.
    cache.set(_method_key(item), uuid4().hex, timeout=3600)
