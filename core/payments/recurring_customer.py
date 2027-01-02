"""Monthly test checkout. An offer URL is never proof of payer access."""
from calendar import monthrange
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from stripe import StripeError

from core.models import School
from core.services.billing_stripe import customer_transport
from . import recurring, recurring_links, recurring_stripe
from .accounts import isolated_payments, recurring_checkout_configured, request_sandbox

GRANT = "monthly_payer"
CHECKOUT = "monthly_checkout"
SESSION_LIFETIME = timedelta(minutes=30)


def _school(request, slug):
    schools = School.objects.select_for_update() if request.method == "POST" else School.objects
    school = get_object_or_404(schools, slug=slug, is_demo=True, is_active=True)
    if request_sandbox(school) is None or not recurring_checkout_configured():
        raise Http404
    if request.user.is_authenticated:
        raise PermissionDenied
    return school


def _private(response):
    response["Referrer-Policy"] = "strict-origin"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _save_scope(request, key, scope, *, lifetime=SESSION_LIFETIME):
    request.session[key] = dict(scope=scope, expires=(timezone.now() + lifetime).timestamp())


def _matches(request, key, scope):
    value = request.session.get(key, {})
    return value.get("scope") == scope and value.get("expires", 0) > timezone.now().timestamp()


def _scope(item):
    return [item.school_id, str(item.public_id), item.authorization.pk]


@never_cache
@require_http_methods(["GET", "POST"])
def review(request, school_slug, token):
    if not isolated_payments():
        from .customer import session_token
        token = session_token(request, school_slug, "monthly", token)
    transport = customer_transport()
    if transport and request.method == "POST" and request.POST.get("action") != "continue":
        raise PermissionDenied
    result = _review(request, school_slug, token, transport)
    if isinstance(result, HttpResponse):
        return result
    # Only contact Stripe once the locked reservation has committed.
    try:
        return _private(redirect(recurring_stripe.open_prepared(result, respond=transport)))
    except (ValidationError, StripeError):
        return _reviewing(request, result.school)


def _reviewing(request, school):
    return _private(render(request, "payments/monthly_review.html", {"school": school, "state": "reviewing"}))


@transaction.atomic
def _review(request, school_slug, token, transport):
    school = _school(request, school_slug)
    checkout = request.session.get(CHECKOUT, {})
    resume = None
    if transport and checkout.get("offer") == request.path and checkout["expires"] > timezone.now().timestamp():
        resume = checkout["scope"][-1]
    item, state = recurring_links.resolve(school, token, lock=request.method == "POST", resume=resume)
    if state == "used":
        # Only a confirmed grant, never another browser's checkout, can reopen billing.
        if _matches(request, GRANT, _scope(item)):
            return _private(redirect("monthly_received", school.slug, item.public_id))
        return _private(render(request, "payments/monthly_review.html", {"school": school, "state": state}))
    if not item:
        return _private(render(request, "payments/review.html", {"school": school, "state": state},
                               status={"invalid": 404, "expired": 410}.get(state, 200)))
    today = timezone.now().date()
    terms = recurring.terms_for(item, today)
    scope = [item.school_id, str(item.public_id), str(item.link_key), terms]
    challenge = request.session.get(CHECKOUT, {}).get("challenge")
    if not transport and request.GET.get("checkout") and _matches(request, CHECKOUT, scope):
        state = "checkout"
    action = request.POST.get("action")
    if request.method == "POST":
        if action == "back":
            request.session.pop(CHECKOUT, None)
            return _private(redirect(request.path))
        if action == "continue":
            if transport:
                try:
                    with transaction.atomic():
                        recurring._reserve_setup(item, None, first_charge=today)
                        recurring_stripe._expiry(item)
                except ValidationError:
                    return _private(render(request, "payments/review.html", {"school": school, "state": "paused"}))
                if not resume:
                    request.session.cycle_key()
                    _save_scope(request, CHECKOUT, [school.pk, str(item.public_id), str(item.setup_key)],
                                lifetime=recurring_stripe.CHECKOUT_LIFETIME)
                    request.session[CHECKOUT]["offer"] = request.path
                return item
            # Rotate before consent. Concurrent consent retries must not delete the payer's session.
            request.session.cycle_key()
            _save_scope(request, CHECKOUT, scope)
            request.session[CHECKOUT]["challenge"] = uuid4().hex
            return _private(redirect(request.path + "?checkout=1"))
        elif (action == "authorize" and request.POST.get("consent") == "yes"
              and challenge and request.POST.get("challenge") == challenge and _matches(request, CHECKOUT, scope)):
            # Only the locked, still-current offer may adopt today's UTC anchor.
            previous_day = item.first_charge
            recurring._reserve_setup(item, None, first_charge=today)
            auth = import_module(settings.RECURRING_SIMULATOR).authorize(item, terms)
            if not auth:
                return _reviewing(request, school)
            item.authorization = auth
            recurring._audit(item, None, "recurring_authorized", original_day=previous_day.isoformat(),
                             first_charge=today.isoformat())
            request.session.pop(CHECKOUT, None)
            _save_scope(request, GRANT, _scope(item))
            return _private(redirect("monthly_received", school.slug, item.public_id))
        else:
            state = "changed"
    return _private(render(request, "payments/monthly_review.html", {
        "school": school, "item": item, "state": state, "terms": terms, "today": today, "challenge": challenge,
        "next_date": recurring._next(today, today), "price": Decimal(item.amount_cents) / 100,
        "expires": recurring_links.expires(item),
    }, status=409 if state == "changed" else 200))


def _verified(request, school, public_id):
    item = recurring._agreement(school, public_id, lock=request.method == "POST")
    if not hasattr(item, "authorization") or not _matches(request, GRANT, _scope(item)):
        return None
    try:
        recurring._check_account(item)
    except ValidationError as exc:
        raise PermissionDenied from exc
    if item.authorization.customer.account_id != item.account_id or item.authorization.terms != item.terms:
        raise PermissionDenied
    return item


def _next_boundary(item):
    today = timezone.now().date()
    first = item.first_charge
    if today.day < first.day:
        day = min(first.day, monthrange(today.year, today.month)[1])
        if today.day < day:
            return today.replace(day=day)
    return recurring._next(first, today)


def _bills(item):
    return recurring.invoices_for(item.school).filter(agreement=item)


@never_cache
@require_GET
def received(request, school_slug, public_id):
    transport = customer_transport()
    returned = request.GET.get("returned") == "1"
    if returned or (transport and ("session" in request.GET or "cancel" in request.GET)):
        school = _school(request, school_slug) if returned else get_object_or_404(School, slug=school_slug, is_demo=True)
        try:
            item = recurring._agreement(school, public_id, lock=False)
        except PermissionDenied:
            if not returned:
                raise
            item = None
        scope = [school.pk, str(public_id), str(item.setup_key)] if item else None
        if returned:
            # An already verified payer can revisit the receipt. Otherwise
            # only the initiating session may trigger a provider lookup.
            if item and hasattr(item, "authorization") and _matches(request, GRANT, _scope(item)):
                return _private(redirect("monthly_received", school.slug, public_id))
            if not scope or not transport or not _matches(request, CHECKOUT, scope):
                return _private(render(request, "payments/monthly_review.html",
                                       {"school": school, "state": "unverified"}))
        if "cancel" in request.GET:
            if not _matches(request, CHECKOUT, scope):
                raise PermissionDenied
            return _private(redirect(request.session[CHECKOUT]["offer"]))
        if isolated_payments():
            valid_return = request.GET.get("session") == item.checkout_session
        else:
            valid_return = returned
        if not item.setup_key or not item.checkout_session or not valid_return:
            raise PermissionDenied
        # Settle already-issued payments even when the browser or availability
        # changed. A return URL alone never grants access to customer details.
        try:
            recurring_stripe.recover(school, public_id, respond=transport, retry_cancellation=False)
        except (ValidationError, StripeError):
            return _reviewing(request, school)
        if (not _matches(request, CHECKOUT, scope) or not school.is_active
                or request_sandbox(school) is None or request.user.is_authenticated):
            return _reviewing(request, school)
        school = _school(request, school_slug)
        item.refresh_from_db()
        if (not hasattr(item, "authorization") or item.authorization.provider_setup != item.checkout_session
                or not _bills(item).filter(period_start=item.first_charge, paid_at__isnull=False).exists()):
            return _reviewing(request, school)
        request.session.pop(CHECKOUT, None)
        _save_scope(request, GRANT, _scope(item))
        return _private(redirect("monthly_received", school.slug, item.public_id))
    school = _school(request, school_slug)
    item = _verified(request, school, public_id)
    if not item:
        raise PermissionDenied
    first = get_object_or_404(_bills(item), period_start=item.first_charge, paid_at__isnull=False)
    return _private(render(request, "payments/monthly_received.html", {
        "school": school, "item": item, "bill": first, "amounts": recurring.invoice_summary(first)["amounts"],
    }))


def _submit_stop(item, transport):
    try:
        recurring_stripe.submit_cancellation(item, respond=transport)
    except (StripeError, ValidationError):
        # The committed request remains pending until provider confirmation.
        # Re-read before retrying; never claim the stop succeeded on a timeout.
        try:
            recurring_stripe.recover(item.school, item.public_id, respond=transport)
        except (StripeError, ValidationError):
            return


@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def manage(request, school_slug, public_id):
    school = _school(request, school_slug)
    item = _verified(request, school, public_id)
    if not item:
        return _private(render(request, "payments/monthly_manage.html", {"school": school}, status=403))
    uncertain = item.reviews.filter(reason__in=recurring._UNCERTAIN).exists()
    rows = [recurring.invoice_summary(inv) for inv in _bills(item)]
    for row in rows:
        row["recoverable"] = (not uncertain and row["status"] in ("failed", "outstanding")
                              and row["amounts"]["outstanding_cents"] == item.amount_cents)
    transport = customer_transport()
    can_update = not transport and not uncertain and (item.status == "active" or any(r["recoverable"] for r in rows))
    if transport:
        for row in rows:
            row["recoverable"] = False
    boundary = _next_boundary(item)
    stale = False
    if request.method == "POST":
        action = request.POST.get("action")
        provider = None if transport else import_module(settings.RECURRING_SIMULATOR)
        if action == "cancel":
            mode = request.POST.get("mode")
            if mode not in ("immediate", "period_end") or request.POST.get("confirm") != "yes":
                raise PermissionDenied
            if item.status != "active":
                return _private(redirect(request.path))
            if request.POST.get("boundary") != boundary.isoformat():
                stale = True
            else:
                recurring._request_cancel(item, None, mode, "", "active")
                if transport:
                    transaction.on_commit(lambda: _submit_stop(item, transport))
                else:
                    provider.cancel(item, boundary if mode == "period_end" else None)
        elif action == "method":
            if not can_update:
                return _private(redirect(request.path))
            provider.change_method(item)
            recurring._audit(item, None, "recurring_method_updated", simulated=True)
            request.session["monthly_updated"] = _scope(item)
        elif action == "recover":
            row = next((r for r in rows if str(r["invoice"].public_id) == request.POST.get("invoice")), None)
            if row and row["invoice"].paid_at:
                return _private(redirect(request.path))
            if not row or not row["recoverable"]:
                raise PermissionDenied
            bill = row["invoice"]
            provider.recover(item, bill)
            recurring._audit(item, None, "recurring_invoice_recovered", invoice_id=bill.pk)
        else:
            raise PermissionDenied
        if not stale:
            return _private(redirect(request.path))
    return _private(render(request, "payments/monthly_manage.html", {
        "school": school, "item": item, "rows": rows, "can_update": can_update, "stale": stale,
        "price": Decimal(item.amount_cents) / 100, "boundary": boundary, "uncertain": uncertain,
        "updated": request.session.pop("monthly_updated", None) == _scope(item),
    }))


@never_cache
@require_GET
def receipt(request, school_slug, public_id, invoice_id):
    school = _school(request, school_slug)
    item = _verified(request, school, public_id)
    if not item:
        raise PermissionDenied
    invoice = get_object_or_404(_bills(item), public_id=invoice_id, paid_at__isnull=False)
    amounts = recurring.invoice_summary(invoice)["amounts"]
    body = (f"Receipt summary - not proof of payment\n{school.display_name}\n{item.description}\n"
            f"Period starting {invoice.period_start}\nPaid on {invoice.paid_at.date()} UTC\n"
            f"Paid USD {amounts['paid']:.2f}\nRefunded USD {amounts['refunded']:.2f}\n")
    response = HttpResponse(body, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="receipt.txt"'
    return _private(response)
