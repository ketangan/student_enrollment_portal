"""Local one-time request workspace. Synthetic links only; no external delivery."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.design_system.forms import PontoraFormRenderer
from core.models import School
from core.views_school_common import _school_admin_base_context

from . import customer, recurring, requests
from .models import PaymentAttempt, Refund


class RequestForm(forms.Form):
    default_renderer = PontoraFormRenderer
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
    student_name = forms.CharField(label="Student", max_length=100)
    payer_name = forms.CharField(max_length=100)
    payer_email = forms.EmailField(max_length=254)
    description = forms.CharField(max_length=200)
    amount = forms.DecimalField(label="Amount, USD", min_value=Decimal("0.50"), max_digits=8, decimal_places=2)
    due_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))


class CancelForm(forms.Form):
    default_renderer = PontoraFormRenderer
    reason = forms.CharField(label="Reason (optional)", max_length=240, required=False)


class RefundForm(CancelForm):
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
    attempt_id = forms.UUIDField(widget=forms.HiddenInput)
    expected_net_cents = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    return_excess = forms.TypedChoiceField(choices=[("yes", "Yes"), ("no", "No")],
                                           coerce=lambda value: value == "yes", widget=forms.HiddenInput)
    amount = forms.DecimalField(label="Amount, USD", min_value=Decimal("0.01"), max_digits=8, decimal_places=2)
    field_order = ["amount", "reason"]


class Filters(forms.Form):
    default_renderer = PontoraFormRenderer
    search = forms.CharField(required=False, max_length=200, widget=forms.TextInput(attrs={"placeholder": "Search bills"}))
    status = forms.ChoiceField(required=False, choices=[
        ("", "All statuses"), ("outstanding", "Outstanding"), ("attention", "Needs attention"),
        ("processing", "Processing"), ("paid", "Paid"), ("refunded", "Refunded"), ("canceled", "Canceled"),
    ])
    dates = forms.ChoiceField(label="Created", required=False, choices=[
        ("", "All dates"), ("this", "This month"), ("last", "Last month"),
    ])


BADGES = {
    "failed": ("Payment failed", "danger"),
    "outstanding": ("Awaiting payment", "info"), "overdue": ("Past due", "warning"),
    "needs_review": ("Needs review", "warning"), "processing": ("Processing", "info"),
    "paid": ("Paid", "success"), "refund_pending": ("Refund pending", "info"),
    "refund_failed": ("Refund failed", "danger"), "refunded": ("Refunded", ""),
    "partially_refunded": ("Partially refunded", ""), "canceled": ("Canceled", ""),
}


def _present(row, today):
    bill = row.get("request") or row["invoice"]
    row["order"] = bill.order
    row["contact"] = row.get("request") or bill.agreement
    row["collectible"] = row["amounts"]["outstanding"] if row["status"] in ("outstanding", "failed") else 0
    row["price"] = Decimal(bill.order.total_cents) / 100
    status = row["status"]
    if status == "outstanding" and "request" in row and bill.due_date and bill.due_date < today:
        status = "overdue"
    row["label"], row["tone"] = BADGES[status]
    return status


def _filtered(actor, school, *, search, status, dates):
    today = timezone.localdate()
    start = end = None
    if dates:
        first = today.replace(day=1)
        if dates == "this":
            start, end = first, (first + timedelta(days=32)).replace(day=1)
        else:
            start, end = (first - timedelta(days=1)).replace(day=1), first
    groups = {
        "attention": {"needs_review", "refund_failed", "overdue", "failed"},
        "outstanding": {"overdue", "outstanding", "failed"},
        "refunded": {"refunded", "partially_refunded"},
        "processing": {"processing", "refund_pending"},
    }
    rows = requests.activity(actor, school, search=search, start=start, end=end)
    rows.extend(recurring.activity(actor, school, search=search, start=start, end=end))
    visible = []
    for row in rows:
        badge = _present(row, today)
        if not status or badge in groups.get(status, {status}):
            visible.append(row)
    return sorted(visible, key=lambda row: row["order"].pk, reverse=True)


def _context(request, school):
    context = _school_admin_base_context(request, school, "payments")
    context["payment_base"] = "school_admin/base.html"
    if context["billing_only"]:
        from scheduling.access import require_access
        from scheduling.views import _context as booking_context
        profile, role = require_access(request.user, school.slug)
        context.update(booking_context(request, profile, role, "payments"))
        context["payment_base"] = "scheduling/base.html"
    return context


def _school(request, slug):
    school = get_object_or_404(School, slug=slug)
    if not requests.can_manage(request.user, school):
        raise Http404
    return school


def _submit(form, operation, *args, **scope):
    if not form.is_valid():
        return None
    values = form.cleaned_data.copy()
    if "amount" in values:
        values["amount_cents"] = int(values.pop("amount") * 100)
    try:
        return operation(*args, **scope, **values)
    except ValidationError as exc:
        form.add_error(None, " ".join(exc.messages))


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def activity(request, school_slug):
    school = _school(request, school_slug)
    enabled = requests.can_collect(request.user, school)
    form = RequestForm(request.POST if request.method == "POST" else None)
    if form.is_bound:
        if not enabled:
            raise PermissionDenied
        bill = _submit(form, requests.create, request.user, school)
        if bill:
            return redirect("payment_detail", school.slug, bill.order.public_id)
    filters = Filters(request.GET)
    rows = _filtered(request.user, school, **filters.cleaned_data) if filters.is_valid() else []
    page = Paginator(rows, 10).get_page(request.GET.get("page"))
    outstanding = sum(row["collectible"] for row in rows)
    return render(request, "payments/activity.html", {
        **_context(request, school),
        "enabled": enabled, "form": form, "filters": filters, "page": page, "outstanding": outstanding,
    }, status=400 if form.errors or filters.errors else 200)


def _refundable(row):
    if (any(a.state in PaymentAttempt.ACTIVE for a in row["attempts"])
            or any(r.state in Refund.ACTIVE for r in row["refunds"])):
        return
    for attempt in reversed(row["attempts"]):
        if attempt.state != "paid" or not attempt.entry_id or not attempt.provider_intent:
            continue
        remaining = attempt.amount_cents - sum(
            r.amount_cents for r in attempt.refunds.all() if r.state not in ("failed", "canceled"))
        if remaining > 0:
            return {"attempt_id": attempt.public_id, "return_excess": "yes" if row["excess_cents"] else "no",
                    "expected_net_cents": row["amounts"]["net_cents"],
                    "amount": Decimal(min(remaining, row["excess_cents"] or remaining)).scaleb(-2)}


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def detail(request, school_slug, public_id):
    school = _school(request, school_slug)
    args = request.user, school, public_id
    action = request.POST.get("action") if request.method == "POST" else None
    form = None
    if request.method == "POST":
        if action == "cancel":
            form = CancelForm(request.POST)
            saved = _submit(form, requests.cancel, *args)
        elif action == "refund":
            form = RefundForm(request.POST)
            saved = _submit(form, requests.approve_refund, *args)
        else:
            raise PermissionDenied
        if saved:
            return redirect("payment_detail", school.slug, public_id)
    row = requests.history(*args)
    _present(row, timezone.localdate())
    initial = _refundable(row)
    unpaid = row["status"] in ("outstanding", "failed")
    cancelable = unpaid and all(a.state == "expired" for a in row["attempts"])
    link = customer.payment_url(row["request"]) if unpaid and requests.can_collect(request.user, school) else ""
    stale = (action == "cancel" and not cancelable) or (
        action == "refund" and (not initial or any(
            request.POST.get(key) != str(initial[key])
            for key in ("attempt_id", "return_excess", "expected_net_cents")
        ))
    )
    if form is None or stale:
        form = CancelForm() if cancelable else RefundForm(initial=initial) if initial else None
    events = _history_events(row)
    return render(request, "payments/detail.html", {
        **_context(request, school),
        "row": row, "bill": row["request"], "form": form, "events": events,
        "cancelable": cancelable, "refundable": initial,
        "payment_url": link,
        "stale": stale,
    }, status=400 if stale or (form and form.errors) else 200)


def _history_events(row):
    events = []
    paid_dates = {entry.pk: entry.created_at for entry in row["entries"]}
    for item in row["attempts"] + row["refunds"]:
        amount = Decimal(item.amount_cents) / 100
        label = "Refund" if isinstance(item, Refund) else "Payment"
        result = item.get_state_display()
        if isinstance(item, Refund) and item.state == "queued":
            result = "Refund pending"
        date = item.created_at
        if isinstance(item, PaymentAttempt):
            for decline in requests.declines(item):
                events.append(dict(date=decline.occurred_at or decline.created_at, label=label,
                                   amount=amount, result="Payment failed"))
            if item.state in PaymentAttempt.ACTIVE:
                if row["status"] == "failed":
                    continue
                result = BADGES[row["status"]][0]
            if item.entry_id:
                date = paid_dates.get(item.entry_id, item.created_at)
            elif item.state == "open" and row["request"].last_retry_at:
                date = max(date, row["request"].last_retry_at)
        events.append(dict(date=date, label=label, amount=amount, result=result))
    return sorted(events, key=lambda item: item["date"], reverse=True)
