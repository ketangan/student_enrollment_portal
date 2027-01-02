"""Verified Stripe test payments for fixed monthly school agreements."""
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from urllib.parse import urlsplit
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from stripe import StripeError

from core.services import billing_stripe as gateway
from core.services.billing_stripe import _stripe_object_to_dict as stripe_dict
from core.services.url_builder import demo_reverse
from .accounts import customer_merchant, hosted_collection_ready, isolated_payments, request_collection_ready
from . import recurring, recovery, refunds
from .models import RecurringAgreement, RecurringInvoice, Refund


def _require(valid):
    if not valid:
        raise ValidationError("Stripe evidence does not match the recurring agreement.")


def _at(seconds):
    _require(type(seconds) is int and 0 < seconds < 253402300800)
    return datetime.fromtimestamp(seconds, UTC)


def _merchant_api(respond):
    _require(transaction.get_autocommit())
    api = gateway.recurring_api(respond)
    if respond is gateway.HOSTED_CUSTOMER_TEST:
        return api  # The dedicated client already verified its account.
    merchant = stripe_dict(api.accounts.retrieve_current())
    _require(merchant.get("object") == "account"
             and recurring._reference(merchant.get("id"), "acct_")
             and merchant["id"] == customer_merchant())
    return api


def _api(agreement, respond):
    recurring._check_account(agreement)
    return _merchant_api(respond)


def _metadata(agreement):
    return {"purpose": RecurringInvoice.PURPOSE, "agreement": str(agreement.public_id),
            "setup": str(agreement.setup_key), "school": str(agreement.school_id)}


def _matches_metadata(agreement, obj):
    metadata = obj.get("metadata") or {}
    return (isinstance(metadata, dict) and agreement.setup_key is not None
            and all(metadata.get(k) == v for k, v in _metadata(agreement).items()))


def _resolve(obj):
    """Resolve only from a freshly retrieved Session or Subscription, never the event body."""
    metadata = obj.get("metadata") or {}
    _require(isinstance(metadata, dict) and metadata.get("purpose") == RecurringInvoice.PURPOSE
             and isinstance(metadata.get("setup"), str))
    try:
        agreement = RecurringAgreement.objects.select_related("school", "account", "authorization").get(
            setup_key=UUID(metadata["setup"]))
    except (ValueError, RecurringAgreement.DoesNotExist) as exc:
        raise ValidationError("Unknown recurring setup.") from exc
    _require(_matches_metadata(agreement, obj))
    recurring._check_account(agreement)
    return agreement


def _check_object(obj, kind, reference):
    _require(obj.get("object") == kind and obj.get("id") == reference and obj.get("livemode") is False)


def _session(agreement, session, reference):
    _check_object(session, "checkout.session", reference)
    _require(_matches_metadata(agreement, session))
    _require(recurring._reference(reference, "cs_test_") and agreement.checkout_session in (None, reference)
             and session.get("client_reference_id") == str(agreement.setup_key)
             and session.get("mode") == "subscription"
             and session.get("currency") == "usd" and session.get("amount_total") == agreement.amount_cents
             and (session.get("consent_collection") or {}).get("terms_of_service") == "required"
             and ((session.get("custom_text") or {}).get("terms_of_service_acceptance") or {}).get("message")
             == agreement.terms)


@transaction.atomic
def _remember(agreement, reference):
    current = recurring._agreement(agreement.school, agreement.public_id)
    _require(current.setup_key == agreement.setup_key and current.checkout_session in (None, reference))
    if not current.checkout_session:
        current.checkout_session = reference
        current.save(update_fields=["checkout_session"])
    return current


CHECKOUT_LIFETIME = timedelta(minutes=90)


def _expiry(agreement):
    now = timezone.now()
    midnight = datetime.combine(agreement.first_charge + timedelta(days=1), time.min, UTC)
    # Do not allow a retry to change the payload or create a second day's subscription.
    expires = min(agreement.setup_at + CHECKOUT_LIFETIME, midnight - timedelta(seconds=1))
    _require(agreement.first_charge == now.date() and expires > now + timedelta(minutes=31))
    return int(expires.timestamp())


def start(actor, school, public_id, *, respond):
    """Only a verified, open Checkout URL can be returned; never confirmation."""
    _require(transaction.get_autocommit())
    with transaction.atomic():
        agreement = recurring.prepare_setup(actor, school, public_id)
        _expiry(agreement)
    url = open_prepared(agreement, respond=respond)
    recurring.prepare_setup(actor, school, public_id)
    return url


def open_prepared(agreement, *, respond):
    """A staff or signed-link caller must first reserve the setup under lock."""
    _require(transaction.get_autocommit() and agreement.setup_key and agreement.status == "pending")
    _require(request_collection_ready(agreement.school, agreement.account))
    expires = _expiry(agreement)
    target = demo_reverse("monthly_received", args=[agreement.school.slug, agreement.public_id])
    if isolated_payments():
        _require(urlsplit(target).hostname in {"localhost", "127.0.0.1", "::1"})
    else:
        _require(hosted_collection_ready() and target.startswith(settings.DEMO_BASE_URL.rstrip("/") + "/"))
    api = _api(agreement, respond)
    sessions = api.checkout.sessions
    if agreement.checkout_session:
        session = sessions.retrieve(agreement.checkout_session)
    else:
        metadata = _metadata(agreement)
        session = sessions.create(params={
            "mode": "subscription", "payment_method_types": ["card"],
            "client_reference_id": str(agreement.setup_key), "metadata": metadata,
            "subscription_data": {"metadata": metadata},
            "line_items": [{"quantity": 1, "price_data": {
                "currency": "usd", "unit_amount": agreement.amount_cents,
                "product_data": {"name": agreement.description},
                "recurring": {"interval": "month", "interval_count": 1},
            }}],
            "consent_collection": {"terms_of_service": "required"},
            "custom_text": {"terms_of_service_acceptance": {"message": agreement.terms}},
            "expires_at": expires, "success_url": target + (
                "?session={CHECKOUT_SESSION_ID}" if isolated_payments() else "?returned=1"),
            "cancel_url": target + "?cancel=1",
        }, options={"idempotency_key": f"monthly:{agreement.setup_key}"})
    session = stripe_dict(session)
    reference = session.get("id")
    _session(agreement, session, reference)
    url = urlsplit(session.get("url") or "")
    _require(session.get("status") == "open" and session.get("expires_at") == expires
             and url.scheme == "https" and url.netloc == "checkout.stripe.com")
    _remember(agreement, reference)
    # A pause while Stripe was responding still blocks release of the URL.
    latest = recurring._agreement(agreement.school, agreement.public_id, lock=False)
    _require(latest.setup_key == agreement.setup_key and latest.status == "pending")
    if not request_collection_ready(latest.school, latest.account):
        raise PermissionDenied
    return session["url"]


def _read_subscription(api, reference):
    _require(recurring._reference(reference, "sub_"))
    sub = stripe_dict(api.subscriptions.retrieve(reference))
    _check_object(sub, "subscription", reference)
    return sub


def _binding(agreement, sub, customer):
    _require(_matches_metadata(agreement, sub))
    _require(recurring._reference(customer, "cus_") and sub.get("customer") == customer)
    return recurring.Subscription(agreement.public_id, agreement.merchant_reference, customer, sub["id"], False)


def _subscription(api, agreement, reference, customer):
    sub = _read_subscription(api, reference)
    return _binding(agreement, sub, customer), sub


def _monthly_item(sub, agreement):
    items = sub.get("items") or {}
    _require(items.get("has_more") is False and len(items.get("data", [])) == 1)
    item = items["data"][0]
    price = item.get("price") or {}
    cadence = price.get("recurring") or {}
    _require(item.get("quantity") == 1 and price.get("currency") == "usd"
             and price.get("unit_amount") == agreement.amount_cents
             and cadence.get("interval") == "month" and cadence.get("interval_count") == 1
             and cadence.get("usage_type") == "licensed" and sub.get("collection_method") == "charge_automatically")
    return item


def _setup(api, agreement, session, kind, created=None):
    reference = session["id"]
    _session(agreement, session, reference)
    if kind == "checkout.session.expired":
        _require(session.get("status") == "expired" and not session.get("subscription")
                 and session.get("payment_status") == "unpaid")
        with transaction.atomic():
            recurring.confirm_setup_expired(agreement.school, agreement.public_id,
                merchant=agreement.merchant_reference, setup_key=agreement.setup_key, livemode=False, status="expired")
            return _remember(agreement, reference)
    _require(session.get("status") == "complete" and session.get("payment_status") == "paid"
             and (session.get("consent") or {}).get("terms_of_service") == "accepted")
    binding, sub = _subscription(api, agreement, session.get("subscription"), session.get("customer"))
    customer = stripe_dict(api.customers.retrieve(binding.customer))
    _check_object(customer, "customer", binding.customer)
    _require(not customer.get("deleted"))
    item = _monthly_item(sub, agreement)
    # This sandbox always asks Checkout for a fresh customer. The opaque setup
    # key scopes that single signup; it grants no access to other family bills.
    proof = recurring.CustomerProof(agreement.school_id, binding.merchant, agreement.setup_key,
                                    binding.customer, agreement.setup_key, False)
    with transaction.atomic():
        result = recurring.confirm_setup(agreement.school, binding, proof=proof, provider_setup=reference,
            accepted_at=created, accepted_terms=session["custom_text"]["terms_of_service_acceptance"]["message"],
            consent=True, status=sub.get("status"), amount_cents=item["price"]["unit_amount"],
            currency=item["price"]["currency"], interval=item["price"]["recurring"]["interval"],
            first_charge=_at(sub.get("start_date")).date())
        _remember(agreement, reference)
        return result


def _cancellation(agreement, binding, sub):
    if sub.get("status") == "canceled":
        status, effective = "ended", _at(sub.get("ended_at"))
    elif sub.get("cancel_at_period_end") is True or sub.get("cancel_at"):
        try:
            _require(sub.get("cancel_at_period_end") is True)
            period_end = _monthly_item(sub, agreement).get("current_period_end")
            _require(sub.get("cancel_at") == period_end)
            status, effective = "ending", _at(period_end)
        except ValidationError:
            with transaction.atomic():
                bound = recurring._bound(agreement.school, binding)
                return recurring._review(bound, "changed_cancellation", binding)
    else:
        _require(sub.get("cancel_at_period_end") is False and not sub.get("cancel_at"))
        status, effective = "active", None
    return recurring.confirm_cancellation(agreement.school, binding, status=status, effective_at=effective)


def _cancel_target(api, agreement):
    # Only a stop request may rely on the existing authorization instead of
    # mutable routing metadata. Never use this path to accept money or sign up.
    auth = agreement.authorization
    sub = _read_subscription(api, auth.provider_subscription)
    _require(sub.get("customer") == auth.customer.provider_customer)
    binding = recurring.Subscription(agreement.public_id, agreement.merchant_reference,
                                     sub["customer"], sub["id"], False)
    with transaction.atomic():
        current = recurring._bound(agreement.school, binding)
        _require(hasattr(current, "authorization") and current.cancel_mode == agreement.cancel_mode)
        if not _matches_metadata(current, sub):
            recurring._review(current, "changed_subscription_metadata", binding)
    return binding, sub


def cancel(actor, school, public_id, *, respond, mode="period_end"):
    _require(transaction.get_autocommit())
    agreement = recurring.request_cancel(actor, school, public_id, mode=mode)
    return submit_cancellation(agreement, respond=respond)


def submit_cancellation(agreement, *, respond):
    _require(transaction.get_autocommit())
    mode = agreement.cancel_mode
    if agreement.status != "cancel_pending":
        return agreement
    api = _api(agreement, respond)
    binding, sub = _cancel_target(api, agreement)
    if sub.get("status") != "canceled" and sub.get("cancel_at_period_end") is False and not sub.get("cancel_at"):
        if mode == "immediate":
            api.subscriptions.cancel(binding.subscription, params={"prorate": False, "invoice_now": False})
        else:
            api.subscriptions.update(binding.subscription, params={"cancel_at_period_end": True},
                                     options={"idempotency_key": f"end:{agreement.public_id}"})
        binding, sub = _cancel_target(api, agreement)
    return _cancellation(agreement, binding, sub)


def _payments(api, invoice, binding):
    """Use the full InvoicePayment list, not a partial expansion or legacy invoice fields."""
    paid = []
    params = {"invoice": invoice["id"], "limit": 100}
    for _ in range(3):
        page = stripe_dict(api.invoice_payments.list(params=params))
        for row in page["data"]:
            _require(row.get("invoice") == invoice["id"] and row.get("livemode") is False
                     and row.get("currency") == invoice["currency"])
            if row.get("status") == "paid":
                paid.append(row)
        if page.get("has_more") is False:
            break
        _require(page["data"])
        params["starting_after"] = page["data"][-1]["id"]
    else:
        return [], False
    receipts = []
    for row in paid:
        payment = row.get("payment") or {}
        intent = payment.get("payment_intent")
        amount = row.get("amount_paid")
        _require(type(amount) is int)
        if payment.get("type") != "payment_intent" or not recurring._reference(intent, "pi_"):
            return [], False
        verified = stripe_dict(api.payment_intents.retrieve(intent))
        _check_object(verified, "payment_intent", intent)
        _require(verified.get("customer") == binding.customer and verified.get("status") == "succeeded"
                 and verified.get("currency") == invoice["currency"] and verified.get("amount_received") == amount)
        receipts.append((intent, amount))
    return receipts, True


def _invoice(api, agreement, invoice, sub, binding, kind, created):
    reference = invoice["id"]
    # Verify the local mandate before looking up further financial references.
    with transaction.atomic():
        recurring._bound(agreement.school, binding)
    lines = invoice.get("lines") or {}
    rows = lines.get("data") or []
    line = rows[0] if rows else {}
    details = (line.get("parent") or {}).get("subscription_item_details") or {}
    period = line.get("period") or {}
    amount = invoice.get("amount_paid")
    _require(type(amount) is int and type(invoice.get("total")) is int)
    receipts, complete = _payments(api, invoice, binding)
    paid = invoice.get("status") == "paid"
    if paid:
        occurred = _at((invoice.get("status_transitions") or {}).get("paid_at"))
        status = "paid"
    elif invoice.get("status") == "open" and kind == "invoice.payment_failed" and invoice.get("attempt_count"):
        occurred, status = created, "failed"
    else:
        occurred, status = created, invoice.get("status")
    items = (sub.get("items") or {}).get("data", [])
    supported = (
        complete and len(rows) == 1 and lines.get("has_more") is False
        and len(items) == 1 and items[0].get("id") and details.get("subscription_item") == items[0]["id"]
        and details.get("subscription") == binding.subscription and details.get("proration") is False
        and line.get("quantity") == 1 and line.get("amount") == invoice["total"]
        and line.get("currency") == invoice.get("currency")
        and invoice.get("amount_due") == invoice["total"] and invoice.get("amount_overpaid") == 0
        and len(receipts) == int(paid) and sum(value for _, value in receipts) == amount
        and period.get("start") and period.get("end")
    )
    snapshot = recurring.InvoiceSnapshot(
        binding, reference, _at(period["start"]).date() if supported else occurred.date(),
        _at(period["end"]).date() if supported else occurred.date(), invoice["total"], invoice.get("currency"),
        status if supported or status in ("void", "uncollectible") else "review", occurred, amount,
        receipts[0][0] if len(receipts) == 1 else "",
    )
    if len(receipts) > 1:
        # Keep each verified payment reference for review; never collapse split
        # payments into a fabricated single payment or credit them twice.
        with transaction.atomic():
            reviews = [recurring.record_invoice(agreement.school, replace(
                snapshot, status="review", intent=intent, paid_cents=value)) for intent, value in receipts]
        return reviews[0]
    return recurring.record_invoice(agreement.school, snapshot)


def _event(event):
    _require(isinstance(event, dict) and event.get("object") == "event" and event.get("livemode") is False
             and event.get("account") is None and recurring._reference(event.get("id"), "evt_"))
    created = _at(event.get("created"))
    _require(recurring._timestamp(created, tolerance=300))
    data = event.get("data")
    _require(isinstance(data, dict) and isinstance(data.get("object"), dict))
    return event.get("type"), data["object"].get("id"), created


def _pages(resource, **params):
    # Bounded discovery only. Never silently treat a partial scan as complete.
    for _ in range(3):
        page = stripe_dict(resource.list(params={**params, "limit": 100}))
        yield from page["data"]
        if page.get("has_more") is False:
            return
        _require(page["data"])
        params["starting_after"] = page["data"][-1]["id"]
    raise ValidationError("Recurring recovery exceeded its lookup limit.")


def _recover_setup(api, agreement, expected=None):
    # A lost create response is not permission to create a replacement checkout.
    start = int(agreement.setup_at.timestamp())
    window = {"gte": start - 60, "lte": start + 91 * 60}
    reference = agreement.checkout_session
    if not reference:
        match = gateway._find_payment_resource(api.checkout.sessions, {"created": window},
                                               "setup", agreement.setup_key)
        reference = match.get("id")
    _require(recurring._reference(reference, "cs_test_"))
    session = stripe_dict(api.checkout.sessions.retrieve(reference))
    _session(agreement, session, reference)
    if expected:
        _require(session.get("subscription") == expected.subscription
                 and session.get("customer") == expected.customer)
    if session.get("status") == "open":
        _require(not expected and not session.get("subscription") and session.get("payment_status") == "unpaid")
        return _remember(agreement, reference)
    if session.get("status") == "expired":
        return _setup(api, agreement, session, "checkout.session.expired")
    _require(session.get("status") == "complete")
    # Never invent the consent timestamp from a payment, the local clock or a retry.
    completed = "checkout.session.completed"
    times = set()
    for event in _pages(api.events, type=completed, created=window):
        data = event.get("data")
        obj = data.get("object") if isinstance(data, dict) else None
        if not isinstance(obj, dict) or obj.get("id") != reference:
            continue
        kind, _, created = _event(event)
        if kind == completed:
            _require(window["gte"] <= created.timestamp() <= window["lte"])
            times.add(created)
    _require(len(times) == 1)
    return _setup(api, agreement, session, completed, times.pop())


def _invoice_subscription(invoice):
    parent = invoice.get("parent") or {}
    _require(parent.get("type") == "subscription_details")
    return (parent.get("subscription_details") or {}).get("subscription")


def receive(payload, signature, *, respond):
    """A signed event identifies an object, never a school or authority to collect."""
    kind, reference, created = _event(gateway.construct_recurring_test_event(payload, signature))
    return process_event(kind, reference, created, respond=respond)


CHECKOUT_EVENTS = ("checkout.session.completed", "checkout.session.expired")
INVOICE_EVENTS = ("invoice.paid", "invoice.payment_succeeded", "invoice.payment_failed",
                  "invoice.voided", "invoice.marked_uncollectible", "invoice.finalized")
SUBSCRIPTION_EVENTS = ("customer.subscription.updated", "customer.subscription.deleted")


def process_event(kind, reference, created, *, respond):
    """Reconstruct from current provider evidence, including when replaying the inbox."""
    if kind in CHECKOUT_EVENTS:
        _require(recurring._reference(reference, "cs_test_"))
        api = _merchant_api(respond)
        session = stripe_dict(api.checkout.sessions.retrieve(reference))
        _check_object(session, "checkout.session", reference)
        return _setup(api, _resolve(session), session, kind, created)

    invoice = None
    if kind in INVOICE_EVENTS:
        _require(recurring._reference(reference, "in_"))
        api = _merchant_api(respond)
        invoice = stripe_dict(api.invoices.retrieve(reference))
        _check_object(invoice, "invoice", reference)
        sub = _read_subscription(api, _invoice_subscription(invoice))
    elif kind in SUBSCRIPTION_EVENTS:
        _require(recurring._reference(reference, "sub_"))
        api = _merchant_api(respond)
        sub = _read_subscription(api, reference)
    else:
        raise ValidationError("Not a supported school subscription event.")
    agreement = _resolve(sub)
    binding = _binding(agreement, sub, (invoice or sub).get("customer"))
    if not hasattr(agreement, "authorization") and not agreement.reviews.filter(
            reason="unexpected_activation", provider_subscription=binding.subscription,
            provider_customer=binding.customer).exists():
        _recover_setup(api, agreement, expected=binding)
    if invoice is not None:
        return _invoice(api, agreement, invoice, sub, binding, kind, created)
    return _cancellation(agreement, binding, sub)


def recover(school, public_id, *, respond, retry_cancellation=True, since=None):
    """Check one durable setup against Stripe, even if no webhook ever arrived."""
    agreement = recurring._agreement(school, public_id, lock=False)
    _require(agreement.setup_key)
    stop_error = None
    if retry_cancellation and agreement.status == "cancel_pending":
        try:
            submit_cancellation(agreement, respond=respond)
        except (StripeError, ValidationError) as exc:
            # An unavailable stop endpoint must not suppress payment evidence.
            stop_error = exc
        agreement.refresh_from_db()
    api = _api(agreement, respond)
    auth = getattr(agreement, "authorization", None)
    if not auth:
        result = _recover_setup(api, agreement)
        if isinstance(result, RecurringAgreement):
            return result  # Still open, or confirmed expired.
        agreement.refresh_from_db()
        auth = getattr(agreement, "authorization", None)
    if auth:
        binding, sub = _subscription(api, agreement, auth.provider_subscription, auth.customer.provider_customer)
        result = _cancellation(agreement, binding, sub)
    else:
        # An unexpected activation can still generate invoices. Preserve
        # those references for review without crediting an unauthorized bill.
        _require(result.reason == "unexpected_activation")
        binding, sub = _subscription(api, agreement, result.provider_subscription, result.provider_customer)
    filters = {"subscription": binding.subscription}
    if since is not None:
        filters["created"] = {"gte": int(since.timestamp())}
    for invoice in _pages(api.invoices, **filters):
        _require(recurring._reference(invoice.get("id"), "in_"))
        _check_object(invoice, "invoice", invoice["id"])
        _require(_invoice_subscription(invoice) == binding.subscription and invoice.get("customer") == binding.customer)
        if invoice.get("status") != "draft":
            _invoice(api, agreement, invoice, sub, binding, None, _at(invoice.get("created")))
    if stop_error:
        raise stop_error
    return result


def process_refund(refund_id, *, respond):
    """Use the shared lease and refund ledger. Never re-submit an uncertain refund."""
    refund = Refund.objects.get(public_id=refund_id, attempt__collection_method="invoice",
                                attempt__order__purpose=RecurringInvoice.PURPOSE)

    def process(current):
        if current.state not in Refund.ACTIVE:
            return
        order = current.attempt.order
        invoice = order.recurring_invoice
        _require(current.attempt.account_id == order.account_id == invoice.agreement.account_id
                 and order.school_id == invoice.agreement.school_id
                 and order.merchant_reference == invoice.agreement.merchant_reference
                 and order.environment == "test")
        api = _api(invoice.agreement, respond)
        if not current.submitted_at:
            _require(not invoice.agreement.reviews.filter(reference=invoice.provider_invoice).exists())
            refunds.claim_submission(current)
            snapshot = gateway.submit_order_refund(api.refunds, current)
        else:
            snapshot = gateway.lookup_order_refund(api.refunds, current)
        # Stripe refunds can omit livemode. Use the same bound-account and
        # refund evidence checks as one-time payments, including rejecting live data.
        refunds.apply_snapshot(current, snapshot)

    return recovery.run(refund, process, retry_cap_minutes=60)
