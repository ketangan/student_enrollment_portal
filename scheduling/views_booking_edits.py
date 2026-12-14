from zoneinfo import ZoneInfo
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from . import import_notifications
from . import booking_edits, staff_notifications
from .access import get_staff_reservation, require_location_access
from .views import _context


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def edit(request, school_slug, public_id):
    profile, role = require_location_access(request.user, school_slug, "setup.edit", capability="reservations")
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    if not (item.workshop_request_id or item.party_request_id):
        raise Http404
    destination = reverse("scheduling:reservation_detail", kwargs={"school_slug": school_slug, "public_id": public_id})
    from .calendar import return_url
    calendar_return = return_url(request, profile)
    if calendar_return:
        destination += "?" + urlencode({"calendar": calendar_return})
    with timezone.override(ZoneInfo(booking_edits.offering_for(item).location.timezone_name)):
        form = booking_edits.BookingEditForm(request.POST if request.method == "POST" else None, item=item, user=request.user)
        if request.method == "GET" and "quote_quantity" in request.GET and item.workshop_request_id:
            from core.payments.service import totals
            try:
                quantity = form.fields["quantity"].clean(request.GET["quote_quantity"])
                adjustment = form.fields["price_adjustment"].clean(request.GET.get("quote_adjustment", ""))
                total, _, revised = booking_edits.price_for(item, quantity, adjustment)
                money = totals(item.order)
                balance = max(0, money["total_cents"] + total - item.order.total_cents - money["net_cents"])
                from .booking_documents import pricing_rows, quote_breakdown
                breakdown = (revised["subtotal_cents"], revised["tax_cents"]) if revised else quote_breakdown(item)
                effective_total = money["total_cents"] + total - item.order.total_cents
                if effective_total < 0:
                    raise ValidationError("The revised price is less than the existing discounts or credits. Review those adjustments first.")
                saved = revised or item.workshop_request.session_snapshot.get("price_breakdown", {})
                base = breakdown[0] - saved.get("adjustment_cents", 0) if breakdown else None
                unit = base // quantity if base is not None and base % quantity == 0 else None
                rows = pricing_rows(breakdown, total=effective_total, net=money["net_cents"])
                if breakdown and saved.get("adjustment_cents"):
                    rows[0] = {"label": "Subtotal before adjustment", "cents": base}
                    rows.insert(1, {"label": "Price adjustment", "cents": saved["adjustment_cents"]})
                return JsonResponse({"balance": balance, "currency": item.order.currency,
                    "quantity": quantity, "unit_price": unit,
                    "rows": rows})
            except ValidationError as exc:
                return JsonResponse({"error": " ".join(exc.messages)}, status=400)
        preview = None
        if request.method == 'POST' and request.headers.get('X-Notification-Preview') == '1':
            if not import_notifications.allowed(item):
                return JsonResponse({"error": "Email is disabled for this booking."}, status=400)
            try:
                _, preview_form, data = booking_edits.save(request.user, school_slug, public_id,
                    request.POST, notification_preview=True)
                if preview_form.errors or data is None:
                    return JsonResponse({'error': 'Check the reservation fields before previewing.'}, status=400)
                return JsonResponse(data)
            except ValidationError as exc:
                return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
        if request.method == "POST":
            try:
                saved, form, preview = booking_edits.save(request.user, school_slug, public_id, request.POST)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
            else:
                if saved:
                    if request.headers.get("X-Calendar-Editor") == "1":
                        return JsonResponse({"saved": True})
                    messages.success(request, "Booking updated.")
                    return redirect(destination)
        context = _context(request, profile, role, "reservations")
        if item.workshop_request_id:
            from .session_picker import choices
            context.update(session_choices=choices(form, booking_edits.offering_for(item), reservation=item),
                picker_today=timezone.localdate().isoformat())
        context.update(item=item, form=form, preview=preview, return_url=destination, hide_setup_tabs=True,
            edit_unavailable=booking_edits.unavailable_reason(item),
            can_edit_booking=booking_edits.editable(item), calendar_editor=request.headers.get("X-Calendar-Editor") == "1")
        change_fields = []
        for name in ("purchaser_name", "purchaser_email", "purchaser_phone", "session", "starts_at", "package", "quantity", "price_adjustment"):
            if name not in form.fields:
                continue
            field = form.fields[name]
            value = field.prepare_value(form.get_initial_for_field(field, name))
            if name == "starts_at":
                if timezone.is_aware(value):
                    value = timezone.localtime(value)
                value = value.strftime("%Y-%m-%dT%H:%M")
            change_fields.append({"name": name, "label": field.label,
                "value": str(value) if value is not None else ""})
        context["booking_change_fields"] = change_fields
        context.update(staff_notifications.context(form, [staff_notifications.recipient(item)] if import_notifications.allowed(item) else [],
            heading='Email the updated reservation'))
        return render(request, "scheduling/booking_edit.html", context,
            status=400 if request.method == "POST" else 200)
