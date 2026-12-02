"""Durable application-fee quotes; retries never start a second payment."""

from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.models import DraftSubmission


def prepare_attempt(draft, *, school, amount_cents, metadata):
    with transaction.atomic():
        locked = DraftSubmission.objects.select_for_update().get(pk=draft.pk)
        if locked.submitted_at:
            raise ValueError("Application has already been submitted")
        if not locked.payment_quote:
            locked.payment_quote = {
                "amount_cents": amount_cents,
                "metadata": metadata,
                "idempotency_key": f"application:{uuid4()}",
                "started_at": timezone.now().isoformat(),
                "account_key_fingerprint": sha256(school.app_fee_stripe_secret_key.strip().encode()).hexdigest(),
            }
            locked.save(update_fields=["payment_quote"])
        draft.payment_quote = locked.payment_quote
        draft.payment_intent_id = locked.payment_intent_id
    return draft.payment_quote


def obtain_attempt(draft, *, school, create, retrieve):
    quote = draft.payment_quote
    if draft.payment_intent_id:
        return retrieve(school=school, payment_intent_id=draft.payment_intent_id)
    if quote.get("account_key_fingerprint") != sha256(school.app_fee_stripe_secret_key.strip().encode()).hexdigest():
        raise ValueError("Payment credentials changed; reconcile the existing attempt first")
    # Stripe may prune idempotency records after 24 hours. An ambiguous old
    # request must be reconciled by staff, never silently charged again.
    if timezone.now() - parse_datetime(quote["started_at"]) >= timedelta(hours=23):
        raise ValueError("An earlier payment attempt needs reconciliation")
    _secret, intent_id = create(
        school=school, amount_cents=quote["amount_cents"],
        metadata=quote["metadata"], idempotency_key=quote["idempotency_key"],
    )
    DraftSubmission.objects.filter(pk=draft.pk, payment_intent_id__isnull=True).update(
        payment_intent_id=intent_id)
    draft.refresh_from_db(fields=["payment_intent_id"])
    if draft.payment_intent_id != intent_id:
        raise ValueError("Payment identity changed")
    # Creation can return an already-successful intent after a lost response.
    # The client secret alone is not proof that payment is still outstanding.
    return retrieve(school=school, payment_intent_id=intent_id)
