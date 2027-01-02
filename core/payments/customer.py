"""A signed link grants access to one bill, never to staff or family history."""
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import School
from core.services.url_builder import demo_reverse

from . import checkout, requests
from .accounts import isolated_payments, request_collection_ready, request_sandbox

SALT = "payments.one-time-request"
LINK_LIFETIME = timedelta(days=7)


def payment_url(bill):
    order = bill.order
    token = signing.dumps([order.school_id, str(order.public_id), order.total_cents], salt=SALT)
    return private_link(order.school.slug, "once", token)


def private_link(slug, kind, token):
    if isolated_payments():
        return demo_reverse("monthly_review" if kind == "monthly" else "review_payment", args=[slug, token])
    # Like family schedule links, signed tokens never pass through HTTP access logs.
    return demo_reverse("payment_entry", args=[slug, kind]) + "#" + token


def _handle(token):
    return sha256(token.encode()).hexdigest()


def session_token(request, slug, kind, handle):
    item = request.session.get("payment_links", {}).get(handle)
    if not item or item[:2] != [slug, kind]:
        raise Http404
    return item[2]


@never_cache
@require_http_methods(["GET", "POST"])
def payment_entry(request, school_slug, kind):
    from .recurring_links import SIGNER_SALT
    from .accounts import customer_merchant

    if isolated_payments() or not customer_merchant() or kind not in ("once", "monthly"):
        raise Http404
    if request.method == "GET":
        response = render(request, "payments/entry.html")
        response["Referrer-Policy"] = "same-origin"
        return response
    token = request.POST.get("link", "")
    if not token or len(token) > 1024:
        raise Http404
    school = School.objects.filter(slug=school_slug, is_demo=True, is_active=True).first()
    if not school or request_sandbox(school) is None:
        raise Http404
    try:
        payload = signing.loads(token, salt=SIGNER_SALT if kind == "monthly" else SALT, max_age=LINK_LIFETIME)
    except signing.SignatureExpired:
        return render(request, "payments/review.html", {"school": school, "state": "expired"}, status=410)
    except signing.BadSignature:
        raise Http404
    if payload[0] != school.pk:
        raise Http404
    links = request.session.get("payment_links", {})
    handle = _handle(token)
    links.pop(handle, None)
    links[handle] = [school_slug, kind, token]
    request.session["payment_links"] = dict(list(links.items())[-8:])
    return redirect("monthly_review" if kind == "monthly" else "review_payment", school_slug, handle)


def _url(slug, token):
    return demo_reverse("review_payment", args=[slug, token if isolated_payments() else _handle(token)])


def _resolve(slug, token, *, lock=False):
    school = (School.objects.select_for_update() if lock else School.objects).filter(
        slug=slug, is_demo=True, is_active=True).first()
    if not school or request_sandbox(school) is None:
        raise Http404
    try:
        school_id, public_id, amount = signing.loads(token, salt=SALT, max_age=LINK_LIFETIME)
    except signing.SignatureExpired:
        return school, None, "expired"
    except (signing.BadSignature, TypeError, ValueError):
        return school, None, "invalid"
    bill = requests.bills_for(school).filter(order__public_id=public_id).first() if school_id == school.pk else None
    if not bill or bill.order.total_cents != amount:
        return school, None, "invalid"
    row = requests.summary(bill)
    state = row["status"]
    if bill.canceled_at:
        return school, None, "canceled"
    if state in ("outstanding", "failed"):
        if not request_collection_ready(school, bill.order.account):
            return school, None, "paused"
        if row["amounts"]["outstanding_cents"] != amount:
            return school, None, "needs_review"
    return school, row, state


def _resume_candidate(row, url, resume):
    if not row or not resume or row["status"] != "processing":
        return None
    attempt = row["attempts"][-1]
    bill = row["request"]
    if (attempt.state == "open" and attempt.provider_session and not attempt.close_requested
            and attempt.expires_at > timezone.now() and attempt.cancel_url == f"{url}?resume={resume}"
            and row["amounts"]["outstanding_cents"] == bill.order.total_cents == attempt.amount_cents
            and request_collection_ready(bill.order.school, bill.order.account)):
        return attempt


def _verified_resume(slug, token, resume, row):
    attempt = _resume_candidate(row, _url(slug, token), resume)
    if not attempt:
        return None
    # A cancel redirect isn't provider evidence. Don't hold database locks
    # during verification and never create a replacement through this path.
    try:
        checkout.validate_account(attempt.order)
        session = checkout.gateway.retrieve_order_checkout(attempt)
        checkout._validate_session(attempt, session)
    except Exception:
        return None
    if (session.get("status") == "open" and session.get("payment_status") == "unpaid"
            and "payment_intent" in session and session["payment_intent"] is None
            and session.get("url") == attempt.checkout_url
            and session.get("expires_at") == int(attempt.expires_at.timestamp())):
        return attempt.pk


@transaction.atomic
def _start(slug, token, resume, verified):
    # Serialize with cancellation, other browsers and settlement. Re-read the
    # signed quote under the same school lock before reserving a checkout.
    _, row, state = _resolve(slug, token, lock=True)
    url = _url(slug, token)
    if resume:
        candidate = _resume_candidate(row, url, resume)
        return candidate if candidate and verified == candidate.pk else None
    if state not in ("outstanding", "failed"):
        return None
    bill = row["request"]
    attempt = checkout.prepare_attempt(bill.order, return_url=url, cancel_url=f"{url}?resume={uuid4().hex}")
    if state == "failed" and attempt.state == "open":
        # Reuse the same checkout after a decline. Every tab must now wait for
        # fresh evidence, even if the browser never returns from the provider.
        bill.last_retry_at = timezone.now()
        bill.save(update_fields=["last_retry_at"])
    return attempt


@never_cache
@require_http_methods(["GET", "POST"])
def review_payment(request, school_slug, token):
    if not isolated_payments():
        token = session_token(request, school_slug, "once", token)
    resume = request.GET.get("resume")
    if request.method == "GET" or resume:
        school, row, state = _resolve(school_slug, token)
    verified = _verified_resume(school_slug, token, resume, row) if resume else None
    if request.method == "POST":
        try:
            attempt = _start(school_slug, token, resume, verified)
            destination = checkout.open_checkout(attempt) if attempt else ""
        except ValidationError:
            destination = _url(school_slug, token) + "?unavailable=1"
        response = redirect(destination or _url(school_slug, token))
    else:
        context = {"school": school, "state": state, "resume": bool(verified),
                   "can_pay": state in ("outstanding", "failed") or bool(verified),
                   "unavailable": request.GET.get("unavailable") and state in ("outstanding", "failed")}
        if row:
            bill = row["request"]
            context.update(payer=bill.payer_name.split()[0], description=bill.order.description,
                           due_date=bill.due_date, amounts=row["amounts"], pending_refund=row["pending_refund"])
        status = {"invalid": 404, "expired": 410, "canceled": 410}.get(state, 200)
        response = render(request, "payments/review.html", context, status=status)
    # Keep the signed path private without suppressing the POST's CSRF origin.
    response["Referrer-Policy"] = "strict-origin"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response
