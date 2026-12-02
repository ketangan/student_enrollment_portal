"""Validate Stripe evidence before marking an enrollment application paid."""
from collections.abc import Mapping


def matches_application_fee(intent, *, payment_intent_id, school_slug, draft_token, legacy_amount_cents):
    metadata = getattr(intent, 'metadata', None)
    if not isinstance(metadata, Mapping):
        return False
    if (getattr(intent, 'id', None) != payment_intent_id
            or getattr(intent, 'status', None) != 'succeeded'
            or metadata.get('school_slug') != school_slug
            or metadata.get('draft_token') != draft_token
            or getattr(intent, 'currency', None) != 'usd'):
        return False
    # Stripe retains the server's quote independently of later configuration edits.
    # Legacy intents without a quote must still match the configured fee.
    quoted = metadata.get('application_fee_cents')
    if quoted is None:
        expected = legacy_amount_cents
    elif isinstance(quoted, str) and quoted.isascii() and quoted.isdigit() and len(quoted) <= 10:
        expected = int(quoted)
    else:
        return False
    if type(expected) is not int or expected <= 0:
        return False
    return (type(getattr(intent, 'amount', None)) is int
            and type(getattr(intent, 'amount_received', None)) is int
            and intent.amount == intent.amount_received == expected)
