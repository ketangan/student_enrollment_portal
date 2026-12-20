from decimal import Decimal
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.utils import timezone

from core.payments.service import totals
from core.payments.models import PaymentAttempt, Refund
from .access import get_staff_reservation, require_location_access, staff_locations
from .models import PartyRequest
from .reservation_forms import BookingRefundForm, QuoteForm, ReservationFilterForm
from .reservation_queries import ATTENTION, BALANCE_DUE, completion_filter_query, staff_reservations, filter_reservations, reservation_location, preparation_queue, hide_completed_reservations
from .reservations import create_reservation, locked_profile
from .views import _context
from . import preparation, reservation_notes
from .reservation_workspace import detail_context, prep_context, inline_selections, online_payment_status
from .reservation_audit import audit_page, group_refund_history


@never_cache
@login_required
@require_GET
def reservation_list(request, school_slug):
    profile, role = require_location_access(request.user, school_slug, capability="reservations")
    context = _context(request, profile, role, "reservations")
    query = completion_filter_query(context["location_query"])
    if request.GET.get("preparation") == "1":
        query.setdefault("prep", "pending")
    form = ReservationFilterForm(query, profile=profile)
    scoped = staff_reservations(profile)
    if not context["location_filter"].is_valid():
        scoped = scoped.none()
    elif context["selected_location"]:
        scoped = scoped.filter(reservation_location(context["selected_location"]))
    hide_completed = form.is_valid() and form.cleaned_data["hide_completed"]
    if hide_completed:
        scoped = hide_completed_reservations(scoped, timezone.now())
    counts = scoped.aggregate(total=Count("pk"), attention=Count("pk", filter=ATTENTION), balance=Count("pk", filter=BALANCE_DUE))
    context.update(attention_count=counts["attention"], total_count=counts["total"], balance_count=counts["balance"],
        preparation_count=preparation_queue(scoped, timezone.now()).count())
    items = filter_reservations(scoped, form, profile)
    context["attention_only"] = request.GET.get("attention") == "1"
    if context["attention_only"]:
        items = items.filter(ATTENTION)
    context["balance_only"] = request.GET.get("balance") == "1"
    if context["balance_only"]:
        items = items.filter(BALANCE_DUE)
    context["preparation_only"] = request.GET.get("preparation") == "1" and request.GET.get("prep", "") in {"", "pending"}
    if context["preparation_only"]:
        items = preparation_queue(items, timezone.now())
    ordering = {"name": "snapshot__name", "-name": "-snapshot__name", "scheduled": "starts_at", "-scheduled": "-starts_at"}
    sort = request.GET.get("sort", "")
    if sort in ordering:
        items = items.order_by(ordering[sort], "pk")
    context["items"] = Paginator(items, 50).get_page(request.GET.get("page"))
    for item in context["items"]:
        item.balance_amount = max(0, item.effective_total - item.net_received) / Decimal("100")
    filters = context["location_query"].copy()
    filters.pop("page", None)
    filters.pop("attention", None)
    if not filters.get("location"):
        filters.pop("location", None)
    tab_filters = filters.copy()
    tab_filters.pop("preparation", None)
    metric_filters = context["location_query"].copy()
    for key in list(metric_filters):
        if key not in {"location", "hide_completed", "show_completed"}:
            metric_filters.pop(key)
    total_url = "?" + metric_filters.urlencode()
    balance_filters = metric_filters.copy()
    balance_filters["balance"] = "1"
    preparation_filters = metric_filters.copy()
    preparation_filters["preparation"] = "1"
    metric_filters["attention"] = "1"
    sort_urls = {}
    for key in ("name", "scheduled"):
        query = context["location_query"].copy()
        query.pop("page", None)
        query["sort"] = "-" + key if sort == key else key
        sort_urls[key] = "?" + query.urlencode()
    context.update(filter_form=form, filters=filters.urlencode(),
        tab_filters=tab_filters.urlencode(), sort_urls=sort_urls, sort=sort,
        total_url=total_url, balance_url="?" + balance_filters.urlencode(), preparation_url="?" + preparation_filters.urlencode(), attention_url="?" + metric_filters.urlencode(), hide_completed=hide_completed,
        has_filters=any(value for key, value in filters.items() if key not in {"location", "sort", "hide_completed", "show_completed"}))
    from .calendar import calendar_available
    if context["can_edit_sessions"] and calendar_available(profile) and context["location_filter"].is_valid():
        from django.urls import reverse
        from .staff_workshops import booking_offerings
        workshops = booking_offerings(profile)
        if context["selected_location"]:
            workshops = [item for item in workshops if item.location_id == context["selected_location"].pk]
        context["reservation_create_choices"] = [
            {"title": f"{item.name} ({item.location.name})", "createUrl": reverse(
                "scheduling:staff_workshop_create", kwargs={"school_slug": school_slug, "offering_pk": item.pk})}
            for item in workshops]
        context["reservation_editor_enabled"] = True
        if context["features"]["parties"] and context["party_packages_only"]:
            from .staff_parties import StaffPartyForm
            parties = StaffPartyForm(profile=profile).fields["offering"].queryset
            if context["selected_location"]:
                parties = parties.filter(location=context["selected_location"])
            context["party_create_choices"] = [{"title": str(item), "createUrl": reverse(
                "scheduling:staff_party_create", kwargs={"school_slug": school_slug}) + f"?offering={item.pk}"}
                for item in parties]
    return render(request, "scheduling/reservations.html", context)


@never_cache
@login_required
@require_POST
@transaction.atomic
def reservation_settings(request, school_slug):
    from .access import require_access
    require_access(request.user, school_slug, "setup.edit")
    profile = locked_profile(request.user, school_slug)
    require_access(request.user, school_slug, "setup.edit")
    action = request.POST.get("action")
    if action not in {"enable", "disable"}:
        return HttpResponseBadRequest("Choose enable or disable.")
    profile.native_reservations_enabled = action == "enable"
    profile.save(update_fields=["native_reservations_enabled"])
    from core.models import AdminAuditLog
    AdminAuditLog.objects.create(actor=request.user, action="change", model_label="scheduling.schedulingprofile",
        object_id=str(profile.pk), object_repr=str(profile.pk), changes={"native_reservations_enabled": profile.native_reservations_enabled})
    return redirect("scheduling:reservations", school_slug=school_slug)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reservation_create(request, school_slug, kind, public_id):
    profile, role = require_location_access(request.user, school_slug, "setup.edit", capability="reservations")
    initial = {}
    if kind == "party":
        source = get_object_or_404(PartyRequest, public_id=public_id, offering__location__in=staff_locations(profile))
        initial = {"total": source.proposed_total, "deposit": source.proposed_deposit, "source_revision": source.revision}
    else:
        from .models import WorkshopRequest
        source = get_object_or_404(WorkshopRequest, public_id=public_id, session__offering__location__in=staff_locations(profile))
        initial["deposit"] = source.session.offering.deposit_per_participant * source.participants.count()
    form = QuoteForm(request.POST if request.method == "POST" else None, initial=initial)
    form.fields["online"].label = f"Accept online payment with {profile.get_payment_provider_display()}"
    if kind == "party":
        form.fields["total"].disabled = form.fields["deposit"].disabled = True
        form.fields["source_revision"].required = True
        form.fields["confirm"].label = "I approve this quote and reserve the space until staff cancels"
    if request.method == "POST" and form.is_valid():
        try:
            item = create_reservation(request.user, school_slug, kind, public_id,
                int(form.cleaned_data["total"] * 100), int(form.cleaned_data["deposit"] * 100),
                source_revision=form.cleaned_data["source_revision"], online=form.cleaned_data["online"],
                staff_managed=kind == "party")
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect("scheduling:reservation_detail", school_slug=school_slug, public_id=item.public_id)
    context = _context(request, profile, role, "reservations")
    context.update(form=form, source=source, staff_managed=kind == "party")
    return render(request, "scheduling/reservation_create.html", context, status=400 if request.method == "POST" else 200)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reservation_detail(request, school_slug, public_id):
    return _reservation_page(request, school_slug, public_id)


def _reservation_page(request, school_slug, public_id, tab="details"):
    from . import terminal_payments
    from . import reservation_email
    profile, role = require_location_access(request.user, school_slug, capability="reservations")
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    error = ""
    action = request.POST.get("action") if request.method == "POST" else None
    if tab == "preparation" and request.method == "POST" and action not in {"save_notes", "save_selections", "save_guest"}:
        return HttpResponseBadRequest("Choose a preparation action.")
    notes_form = None
    email_form = None
    guest_form = None
    guest_index = None
    refund_form = None
    if action == "send_email":
        require_location_access(request.user, school_slug, "sessions.edit", capability="reservations")
        if not (item.party_request_id or item.workshop_request_id):
            return HttpResponseBadRequest("Email is unavailable for this reservation.")
        email_form, notice = reservation_email.send(request.user, school_slug, public_id, request.POST)
        if notice:
            if notice.state in {"queued", "retry", "sending"}:
                messages.success(request, "Email queued.")
            return redirect(request.path + "?audit_page=1#audit-title")
    elif action == "refund_payment":
        from .checkout import approve_booking_refund
        from .views_recovery import process_refund
        require_location_access(request.user, school_slug, "setup.edit", capability="reservations")
        refund_form = BookingRefundForm(request.POST, prefix="refund")
        if refund_form.is_valid():
            data = refund_form.cleaned_data
            try:
                approved = approve_booking_refund(request.user, school_slug, public_id, key=data["key"],
                    amount_cents=int(data["amount"] * 100), description=data["description"],
                    expected_total=data["expected_total"], expected_net=data["expected_net"], expected_state=data["expected_state"])
            except ValidationError as exc:
                refund_form.add_error(None, exc)
            else:
                for refund in approved:
                    process_refund(request.user, item, refund)
                return redirect(request.path + "#money-title")
    elif action == "save_notes":
        notes_form = reservation_notes.update(request.user, school_slug, public_id, request.POST)
        if notes_form.is_valid():
            query = request.GET.copy()
            query.pop("notes_page", None)
            return redirect(request.path + ("?" + query.urlencode() if query else "") + "#internal-notes")
    elif action == "save_guest":
        from . import guest_lists
        try:
            guest_index = int(request.POST.get("guest_index", ""))
        except (ValueError, TypeError):
            return HttpResponseBadRequest("Choose a guest.")
        try:
            item, guest_form = guest_lists.save_guest(request.user, school_slug, public_id, guest_index, request.POST)
        except ValidationError as exc:
            guest_form = guest_lists.StaffGuestForm(request.POST, item=item, index=guest_index)
            guest_form.is_valid()
            guest_form.add_error(None, exc)
        if not guest_form.errors:
            query = request.GET.copy()
            query.pop("edit_guest", None)
            return redirect(request.path + ("?" + query.urlencode() if query else "") + "#party-guests")
        error = "Check the guest details below."
    elif action == "save_selections":
        from . import workshop_selections
        try:
            participant_id = int(request.POST.get("participant_id", ""))
        except (ValueError, TypeError):
            return HttpResponseBadRequest("Choose a participant.")
        try:
            workshop_selections.update(request.user, school_slug, public_id, participant_id, request.POST)
        except ValidationError as exc:
            error = " ".join(exc.messages)
        else:
            messages.success(request, "Participant selections saved.")
            query = request.GET.copy()
            query.pop("edit_participant", None)
            return redirect(request.path + ("?" + query.urlencode() if query else "") + "#participants-title")
    elif request.method == "POST":
        require_location_access(request.user, school_slug, "setup.edit", capability="reservations")
        try:
            if action == "request_payment":
                from . import payment_requests
                notice = payment_requests.send(request.user, school_slug, public_id, request.POST.get("request_token", ""))
                if notice.state in {"queued", "retry", "sending"}:
                    messages.success(request, "Payment request queued for email delivery.")
                elif notice.state not in {"draft", "simulated"}:
                    messages.info(request, "This payment request has already been processed. Check its delivery status in the audit log.")
                return redirect("scheduling:reservation_detail", school_slug=school_slug, public_id=public_id)
            elif action == "record_terminal":
                terminal_payments.record(request.user, school_slug, public_id, request.POST)
            elif action in {"void_terminal", "correct_terminal"}:
                try:
                    entry_id = int(request.POST.get("entry_id", ""))
                except (ValueError, TypeError):
                    return HttpResponseBadRequest("Choose a recorded payment.")
                operation = terminal_payments.correct if action == "correct_terminal" else terminal_payments.void
                operation(request.user, school_slug, public_id, entry_id, request.POST)
            else:
                return HttpResponseBadRequest("Choose a payment action.")
        except ValidationError as exc:
            error = " ".join(exc.messages)
        else:
            if action == "correct_terminal":
                return redirect(request.path + "#payment-corrections")
            messages.success(request, "Payment recorded. No card was charged." if action == "record_terminal"
                else "Incorrect entry voided. No money was refunded.")
            return redirect("scheduling:reservation_detail", school_slug=school_slug, public_id=public_id)
    context = detail_context(request, _context(request, profile, role, "reservations"), item, tab)
    context["selection_error"] = error if action == "save_selections" else ""
    if context["selection_error"]:
        from .requests import catalog_for
        for entry in context.get("selection_forms", []):
            if entry["person"].pk == participant_id:
                entry["form"] = workshop_selections.form_for(entry["person"],
                    catalog_for(item.workshop_request.session.offering), request.POST,
                    edit_name=True, include_details=True, staff=True)
                entry["error"] = error
    context["notes_form"] = notes_form if notes_form is not None else reservation_notes.form_for(item, profile)
    if context["can_edit_sessions"]:
        context.update(reservation_email.context_for(request.user, item, email_form))
    context.update(reservation_notes.context_for(item, request.GET.get("notes_page")))
    context["audit_open"] = "audit_page" in request.GET
    context.update(prep_context(item, profile))
    if item.party_request_id and item.party_request.offering.inventory_catalog_id:
        from .guest_lists import staff_context
        context.update(staff_context(request, item, can_edit=context["can_edit_sessions"],
            bound_form=guest_form, editing=guest_index))
    from .reservation_workspace import selection_summary
    context["preparation_selections"] = selection_summary(context["participants"])
    inline_selections(request, context)
    if item.workshop_request_id or (item.party_request_id and context.get("party_guest_rows")):
        from .participant_preparation import rows_for
        prepared_people = {person["key"]: person for person in rows_for(item)}
        context["participant_preparation_enabled"] = True
        context["participant_preparation_writable"] = (
            context["can_edit_sessions"] and item.state == "confirmed" and not context["materials_used"])
        for person in context.get("participant_table", {}).get("rows", []):
            person["preparation"] = prepared_people.get(str(person.get("pending_id")))
        for guest in context.get("party_guest_rows", []):
            guest["preparation"] = prepared_people.get(str(guest["index"]))
    if context.get("inline_selection"):
        context["reservation_tab"] = "details"
        for index, section in enumerate(context["booking_navigation"]["section"]["tabs"]):
            section["active"] = index == 0
    context.update(amounts=totals(item.order), audit=audit_page(item, request.GET.get("audit_page")))
    if item.party_request_id or item.workshop_request_id:
        from .booking_documents import quote_breakdown, money
        breakdown = quote_breakdown(item)
        if breakdown is not None:
            context["saved_price_breakdown"] = {"subtotal": money(breakdown[0]), "tax": money(breakdown[1])}
    from .terminal_checkout import devices_for
    from core.payments.square_terminal import enabled as terminal_enabled
    if item.order.account_id and terminal_enabled(item.order.account) and item.state in {"confirmed", "completed"}:
        context["collection_devices"] = list(devices_for(item))
        context["collection_key"] = uuid.uuid4()
        from core.payments.checkout import amount_due
        minimum = amount_due(item.order)
        if 0 < minimum < context["amounts"]["outstanding_cents"]:
            context["terminal_deposit_due"] = Decimal(minimum) / 100
            context["terminal_deposit_due_cents"] = minimum
    if item.order.account_id:
        from .checkout import payment_token
        from django.urls import reverse
        context["payment_url"] = reverse("scheduling:customer_payment", kwargs={"school_slug": school_slug, "token": payment_token(item)})
        if item.party_request_id and item.state in ("held", "confirmed") and context["amounts"]["outstanding_cents"]:
            context["share_payment_url"] = request.build_absolute_uri(context["payment_url"])
        context["attempts"] = list(item.order.attempts.filter(state__in=PaymentAttempt.ACTIVE).select_related("account").order_by("-created_at"))
        for attempt in context["attempts"]:
            attempt.online_status = online_payment_status(attempt)
        context["checkout_pending"] = bool(context["attempts"])
        context["overpaid"] = context["amounts"]["net_cents"] > context["amounts"]["total_cents"]
        context["refunds"] = Refund.objects.filter(attempt__order=item.order, state__in=Refund.ACTIVE).order_by("-created_at")
    context.update(terminal_error=error if action not in {"save_selections", "save_guest"} else "",
        terminal_form=terminal_payments.TerminalPaymentForm(request.POST if action == "record_terminal" else None,
            initial={"amount": context["amounts"]["outstanding"] or None, "expected_balance": context["amounts"]["outstanding_cents"],
                     "expected_total": context["amounts"]["total_cents"], "paid_on": terminal_payments.studio_today(item)}),
        terminal_entries=item.order.entries.filter(channel__in=["terminal", "cash"], kind="payment", reversal__isnull=True).select_related("actor", "reversal"),
        payment_history=item.order.entries.exclude(kind="void").filter(reversal__isnull=True).select_related("actor", "reversal", "paymentattempt").order_by("-created_at"))
    from .checkout import refundable_payments, supports_refund_adjustment
    context["adjustable_refunds"] = supports_refund_adjustment(item)
    if context["adjustable_refunds"]:
        booking_refunds = list(Refund.objects.filter(attempt__order=item.order).order_by("-created_at"))
        active_refunds = [refund for refund in booking_refunds if refund.state in Refund.ACTIVE]
        pending_refund = bool(active_refunds)
        context["refund_in_progress"] = pending_refund
        context["refunds"] = [refund for refund in booking_refunds if refund.state in (*Refund.ACTIVE, "failed")]
        context["refund_check_id"] = active_refunds[0].public_id if active_refunds else None
        context["payment_history"] = group_refund_history(item, context["payment_history"], booking_refunds)
        context["refund_pending_amount"] = Decimal(sum(refund.amount_cents for refund in active_refunds)) / 100
        maximum = max(0, min(context["amounts"]["net_cents"], sum(value for _, value in refundable_payments(item.order))))
        context["can_refund"] = maximum > 0 and not pending_refund and not context.get("checkout_pending")
        context["refund_form"] = refund_form if refund_form is not None else BookingRefundForm(prefix="refund", initial={
            "expected_total": context["amounts"]["total_cents"], "expected_net": context["amounts"]["net_cents"], "expected_state": item.state})
    elif refund_form is not None:
        context["refund_form"] = refund_form
    editing_payment = str(request.POST.get("entry_id", "")) if action in {"correct_terminal", "void_terminal"} else request.GET.get("edit_payment", "")
    query = request.GET.copy()
    query.pop("edit_payment", None)
    context["payment_cancel_url"] = request.path + ("?" + query.urlencode() if query else "") + "#payment-corrections"
    for entry in context["terminal_entries"]:
        query["edit_payment"] = entry.pk
        entry.edit_url = request.path + "?" + query.urlencode() + "#payment-corrections"
        if context["can_edit_setup"] and str(entry.pk) == editing_payment:
            form = terminal_payments.CorrectTerminalPaymentForm(request.POST if action == "correct_terminal" else None,
                auto_id="correct_%s",
                initial={"amount": entry.amount, "external_reference": entry.external_reference,
                    "expected_balance": context["amounts"]["outstanding_cents"], "expected_total": context["amounts"]["total_cents"]})
            for field in form.fields.values():
                field.widget.attrs["form"] = "payment-correction-form"
                field.widget.attrs["aria-label"] = field.label or "Payment correction"
            entry.correction_form = form
            context.update(payment_correction_form=form, payment_correction_entry=entry,
                void_form=terminal_payments.VoidTerminalPaymentForm(request.POST if action == "void_terminal" else None, auto_id="void_%s"))
    return render(request, "scheduling/reservation_detail.html", context,
        status=400 if error or (notes_form is not None and notes_form.errors) or (email_form is not None and email_form.errors)
        or (refund_form is not None and refund_form.errors) else 200)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reservation_preparation(request, school_slug, public_id):
    return _reservation_page(request, school_slug, public_id, "preparation")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reservation_complete(request, school_slug, public_id):
    from .completion import complete
    profile, role = require_location_access(request.user, school_slug, "sessions.edit", capability="reservations")
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    error = ""
    if request.method == "POST":
        try:
            if request.POST.get("action") != "complete":
                raise ValidationError("Confirm completion to update this reservation and its materials.")
            complete(request.user, school_slug, public_id)
        except ValidationError as exc:
            error = " ".join(exc.messages)
        else:
            from .school_navigation import workflow_policy
            if "inventory" in workflow_policy(profile.school)["optional_features"]:
                messages.success(request, "Reservation completed. Materials recorded as used.")
            else:
                messages.success(request, "Reservation completed.")
            return redirect("scheduling:reservation_detail", school_slug=school_slug, public_id=public_id)
    context = detail_context(request, _context(request, profile, role, "reservations"), item)
    context.update(error=error, completion_review=True)
    return render(request, "scheduling/reservation_complete.html", context, status=400 if error else 200)


@never_cache
@login_required
@require_POST
def preparation_update(request, school_slug, public_id):
    profile, _ = require_location_access(request.user, school_slug, "sessions.edit", capability="reservations")
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    try:
        preparation.update(request.user, school_slug, public_id, request.POST)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Preparation saved. Stock and payments are unchanged.")
    if request.POST.get("return_to") == "preparation" and item.workshop_request_id:
        from .experience_demo.config import available
        if available(profile):
            from django.urls import reverse
            return redirect(f'{reverse("scheduling:experience_preparation", kwargs={"school_slug": school_slug})}?session={item.session_id}')
    return redirect("scheduling:reservation_preparation", school_slug=school_slug, public_id=public_id)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reservation_cancel(request, school_slug, public_id):
    from . import reservation_cancellation, reservation_email, staff_notifications
    from .views_recovery import process_refund
    profile, role = require_location_access(request.user, school_slug, "setup.edit", capability="reservations")
    from .calendar import editor_request
    calendar_editor = editor_request(request, profile)
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    amounts = totals(item.order)
    form = reservation_cancellation.form_for(request.user, item, request.POST if request.method == "POST" else None)
    if request.method == 'POST' and (request.headers.get('X-Cancellation-Preview') == '1'
            or request.headers.get('X-Notification-Preview') == '1'):
        if item.order.import_restricted and not reservation_email.enabled(item):
            return JsonResponse({"error": "Email is disabled for this booking."}, status=400)
        form.notification_preview = True
        if not form.is_valid():
            return JsonResponse({'error': 'Check the message and refund options.'}, status=400)
        refund_requested = False
        if form.cleaned_data['resolution'] == 'with_refund':
            from .cancellation import refund_plan
            try:
                planned, _ = refund_plan(profile, item)
                refund_requested = bool(planned)
            except ValidationError as exc:
                return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
        return JsonResponse(staff_notifications.preview_response(reservation_cancellation.content(item,
            customer_message=form.cleaned_data['customer_message'],
            refund_requested=refund_requested, notification_template=form.cleaned_data.get('notification_template'))))
    if request.method == "POST" and form.is_valid():
        try:
            _, approved = reservation_cancellation.save(request.user, school_slug, public_id, form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            for refund in approved:
                process_refund(request.user, item, refund)
            if calendar_editor:
                return JsonResponse({"saved": True})
            if form.cleaned_data["resolution"] == "with_refund":
                messages.success(request, "Reservation canceled. Refund requests saved; check their status below." if approved else
                    "Reservation canceled and simulated payment refunded.")
            else:
                messages.success(request, "Reservation canceled without a refund. Payments remain recorded.")
            return redirect("scheduling:reservation_detail", school_slug=school_slug, public_id=public_id)
    context = detail_context(request, _context(request, profile, role, "reservations"), item)
    context.update(form=form, amounts=amounts, cancellation_review=True, calendar_editor=calendar_editor)
    contact = reservation_email.variables(item)
    customer = {'id': item.pk, 'name': contact['customer_name'], 'email': contact['email'],
        'quantity': item.quantity, 'currency': item.order.currency.upper(), 'paid': amounts['net'], 'unknown_payment': item.order.import_restricted}
    context.update(customers=[customer], cancellation_seats=item.quantity,
        unknown_payment=item.order.import_restricted, cancellation_paid=amounts['net_cents'] > 0,
        cancellation_recipients=[customer] if contact['email'] and reservation_email.enabled(item)
            and (item.state == 'confirmed' or amounts['net_cents'] > 0) else [])
    context.update(staff_notifications.context(form, context['cancellation_recipients'], heading='Email a cancellation notice'))
    return render(request, "scheduling/reservation_cancel.html", context, status=400 if request.method == "POST" else 200)
