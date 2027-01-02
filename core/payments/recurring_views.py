"""Staff servicing only. No provider calls or payer authorization from these views."""
from datetime import UTC, timedelta
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Case, CharField, Exists, OuterRef, Q, Subquery, Sum, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from core.design_system.forms import PontoraFormRenderer
from . import recurring, recurring_links, requests
from .customer import LINK_LIFETIME
from .models import RecurringAgreement, RecurringInvoice, RecurringReview
from .recurring_forms import AgreementForm, InvoiceRefundForm, StopForm, create_offer
from .views import BADGES, _context, _present, _school, _submit


STATES = {
    "active": ("Active", "success"),
    "draft": ("Draft", ""),
    "setup": ("Setup pending", "info"),
    "pending": ("Awaiting authorization", "info"),
    "expired": ("Link expired", "warning"),
    "ending": ("Ending", ""),
    "cancel_pending": ("Cancellation pending", "warning"),
    "ended": ("Ended", ""),
    "failed": BADGES["failed"],
    "needs_review": BADGES["needs_review"],
}


class Filters(forms.Form):
    default_renderer = PontoraFormRenderer
    search = forms.CharField(required=False, max_length=200, widget=forms.TextInput(attrs={"placeholder": "Search services"}))
    status = forms.ChoiceField(required=False, choices=[("", "All statuses"), *[(k, v[0]) for k, v in STATES.items()]])


def agreements(actor, school):
    school = requests._school(actor, school, lock=False)
    checks = RecurringReview.objects.filter(agreement_id=OuterRef("pk"))
    invoices = RecurringInvoice.objects.filter(agreement_id=OuterRef("pk"), order__school=school,
                                                order__purpose=RecurringInvoice.PURPOSE)
    return RecurringAgreement.objects.filter(school=school, account__school=school).select_related(
        "authorization", "account", "school").annotate(
        uncertain=Exists(checks.filter(reason__in=recurring._UNCERTAIN)),
        unpaid_failure=Exists(invoices.filter(failed_at__isnull=False, paid_at__isnull=True)),
        last_period=Subquery(invoices.order_by("-period_start").values("period_start")[:1]),
    ).annotate(state=Case(
        When(Q(uncertain=True) | Exists(checks.filter(acknowledged_at__isnull=True)), then=Value("needs_review")),
        When(ended_at__isnull=False, then=Value("ended")),
        When(cancel_at__isnull=False, then=Value("ending")),
        When(cancel_requested_at__isnull=False, then=Value("cancel_pending")),
        When(authorization__isnull=True, setup_key__isnull=True,
             link_issued_at__lte=timezone.now() - LINK_LIFETIME, then=Value("expired")),
        When(authorization__isnull=True, setup_key__isnull=True, link_key__isnull=False, then=Value("pending")),
        When(authorization__isnull=True, setup_key__isnull=True, then=Value("draft")),
        When(authorization__isnull=True, checkout_session__isnull=True, then=Value("setup")),
        When(authorization__isnull=True, then=Value("pending")),
        When(unpaid_failure=True, then=Value("failed")),
        default=Value("active"), output_field=CharField(),
    )).order_by("-pk")


def present(item):
    item.label, item.tone = STATES[item.state]
    item.price = Decimal(item.amount_cents) / 100
    if item.state == "ending":
        item.label += " " + date_format(item.cancel_at.astimezone(UTC), "M j, Y") + " UTC"
    if item.state in ("cancel_pending", "needs_review"):
        item.expected = "Not confirmed"
    elif item.state in ("ended", "ending"):
        item.expected = "None"
    elif item.state in ("draft", "setup", "pending", "expired"):
        item.expected = "Not authorized"
    else:
        next_date = recurring._next(item.first_charge, item.last_period) if item.last_period else None
        item.expected = (date_format(next_date, "M j, Y") + " UTC"
                         if next_date and next_date >= timezone.now().date() else "Not confirmed")
    return item


@login_required
@never_cache
@require_GET
def index(request, school_slug):
    school = _school(request, school_slug)
    rows = agreements(request.user, school)
    confirmed = rows.filter(authorization__isnull=False, ended_at__isnull=True, cancel_at__isnull=True, uncertain=False)
    total = confirmed.aggregate(cents=Sum("amount_cents", default=0))["cents"]
    filters = Filters(request.GET)
    if filters.is_valid():
        if search := filters.cleaned_data["search"]:
            rows = rows.filter(Q(description__icontains=search) | Q(student_name__icontains=search)
                               | Q(payer_name__icontains=search))
        if status := filters.cleaned_data["status"]:
            rows = rows.filter(state=status)
    else:
        rows = rows.none()
    page = Paginator(rows, 10).get_page(request.GET.get("page"))
    page.object_list = [present(item) for item in page.object_list]
    return render(request, "payments/recurring.html", {
        **_context(request, school), "enabled": requests.can_collect(request.user, school),
        "filters": filters, "page": page, "monthly": Decimal(total) / 100,
    }, status=400 if filters.errors else 200)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def create(request, school_slug):
    school = _school(request, school_slug)
    if not requests.can_collect(request.user, school):
        raise PermissionDenied
    if request.method == "POST":
        form, item = create_offer(request.user, school, request.POST)
        if item:
            return redirect("recurring_detail", school.slug, item.public_id)
    else:
        form = AgreementForm(None, school)
    return render(request, "payments/recurring_create.html", {
        **_context(request, school), "offer": form,
    }, status=400 if form.errors else 200)


def invoice_row(invoice):
    row = recurring.invoice_summary(invoice)
    _present(row, timezone.localdate())
    return row


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def detail(request, school_slug, public_id):
    school = _school(request, school_slug)
    args = request.user, school, public_id
    item = present(get_object_or_404(agreements(request.user, school), public_id=public_id))
    cancelable = item.status == "active" or (item.status == "pending" and not item.setup_key)
    post = request.POST if request.method == "POST" else None
    form = StopForm(post, item)
    stale = False
    if post is not None:
        if post.get("action") == "issue":
            recurring_links.issue(*args, previous=post.get("previous"))
            return redirect("recurring_detail", school.slug, public_id)
        if post.get("action") != "cancel":
            raise PermissionDenied
        if not cancelable or post.get("expected_status") != item.status:
            stale = True
            form = StopForm(None, item)
        elif _submit(form, recurring.request_cancel, *args):
            return redirect("recurring_detail", school.slug, public_id)
    rows = [invoice_row(inv) for inv in recurring.history(*args)]
    balance = sum(row["collectible"] for row in rows)
    through = None
    if rows and rows[0]["invoice"].paid_at and not (balance or item.uncertain or rows[0]["flagged"]):
        through = recurring._next(item.first_charge, rows[0]["invoice"].period_start) - timedelta(days=1)
        if through < timezone.now().date() or rows[0]["refunds"]:
            through = None
    can_issue = (recurring_links.available(item) and not item.reviews.exists()
                 and requests.request_collection_ready(school, item.account))
    return render(request, "payments/recurring_detail.html", {
        "can_issue": can_issue, "authorization_url": recurring_links.authorization_url(item) if can_issue else None,
        "link_expires": recurring_links.expires(item),
        **_context(request, school), "item": item, "bills": rows, "form": form,
        "cancelable": cancelable, "through": through, "balance": balance, "stale": stale,
    }, status=400 if stale or form.errors else 200)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def invoice(request, school_slug, public_id, invoice_id):
    school = _school(request, school_slug)
    args = request.user, school, public_id
    bill = get_object_or_404(recurring.history(*args), public_id=invoice_id)
    item = bill.agreement
    row = invoice_row(bill)
    post = request.POST if request.method == "POST" else None
    amounts = row["amounts"]
    form = InvoiceRefundForm(post, initial={"expected_net_cents": amounts["net_cents"], "amount": amounts["net"]})
    if post is not None:
        if post.get("action") != "refund":
            raise PermissionDenied
        if _submit(form, recurring.approve_refund, *args, invoice_id=invoice_id):
            return redirect("recurring_invoice", school.slug, public_id, invoice_id)
    stale = post is not None and (not row["refundable"] or post.get("expected_net_cents") != str(amounts["net_cents"]))
    if stale:
        form = InvoiceRefundForm(initial={"expected_net_cents": amounts["net_cents"], "amount": amounts["net"]})
    return render(request, "payments/recurring_invoice.html", {
        **_context(request, school), "item": item, "row": row, "form": form, "stale": stale,
    }, status=400 if stale or form.errors else 200)
