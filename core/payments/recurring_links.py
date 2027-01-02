"""Staff can distribute an offer, never a customer's servicing credentials."""
from uuid import uuid4

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from . import recurring, requests
from .accounts import request_collection_ready
from .customer import LINK_LIFETIME, private_link

SIGNER_SALT = "payments.recurring.offer"


def available(item):
    return item.status == "pending" and not item.setup_key and item.first_charge <= timezone.now().date()


def expires(item):
    if item.link_issued_at:
        return item.link_issued_at + LINK_LIFETIME


def current(item):
    return item.link_key and expires(item) and expires(item) > timezone.now()


def _payload(item):
    return [item.school_id, str(item.public_id), str(item.link_key), item.amount_cents]


def authorization_url(item):
    if available(item) and current(item):
        token = signing.dumps(_payload(item), salt=SIGNER_SALT)
        return private_link(item.school.slug, "monthly", token)


@transaction.atomic
def issue(actor, school, public_id, previous):
    school = requests._school(actor, school)
    item = recurring._agreement(school, public_id)
    recurring._check_account(item)
    if (not available(item) or not request_collection_ready(school, item.account)
            or item.reviews.exists() or previous != str(item.link_key or "")):
        raise PermissionDenied
    item.link_key, item.link_issued_at = uuid4(), timezone.now()
    item.save(update_fields=["link_key", "link_issued_at"])
    recurring._audit(item, actor, "recurring_link_issued")


def resolve(school, token, *, lock, resume=None):
    try:
        payload = signing.loads(token, salt=SIGNER_SALT, max_age=LINK_LIFETIME)
        school_id, public_id, _, _ = payload
        if school_id != school.pk:
            return None, "invalid"
        item = recurring._agreement(school, public_id, lock=lock)
    except signing.SignatureExpired:
        return None, "expired"
    except (signing.BadSignature, TypeError, ValueError, PermissionDenied):
        return None, "invalid"
    if not item.link_key or payload != _payload(item):
        return None, "invalid"
    if hasattr(item, "authorization"):
        return item, "used"
    retry = (item.status == "pending" and item.setup_key and resume == str(item.setup_key)
             and item.first_charge == timezone.now().date())
    if (not available(item) and not retry) or item.reviews.exists():
        return None, "invalid"
    if not current(item):
        return None, "expired"
    if not request_collection_ready(school, item.account):
        return None, "paused"
    recurring._check_account(item)
    return item, "review"
