from datetime import timedelta, timezone as datetime_timezone
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from . import import_notifications
from . import session_changes, staff_notifications
from .access import require_location_access
from .calendar import editor_request
from .views import _context
from . import workshop_schedule


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def change(request, school_slug, pk, action="edit"):
    profile, role = require_location_access(request.user, school_slug,
        "setup.edit" if action == "cancel" else "sessions.edit", capability="workshops")
    session = session_changes.get_session(profile, pk)
    if not session_changes.available(profile, session):
        raise Http404
    if action == "edit" and session.series_id:
        return schedule(request, school_slug, session.offering_id, action, seed_pk=str(session.pk))
    calendar_editor = editor_request(request, profile)
    with timezone.override(ZoneInfo(session.offering.location.timezone_name)):
        form = session_changes.build_form(request.user, profile, session, action,
            request.POST if request.method == "POST" else None)
        preview = None
        saved = False
        if request.method == 'POST' and (request.headers.get('X-Notification-Preview') == '1'
                or request.headers.get('X-Cancellation-Preview') == '1'):
            from .session_notifications import content
            from copy import copy
            form.notification_preview = True
            if not form.is_valid():
                return JsonResponse({'error': 'Check the session and email fields.'}, status=400)
            items = session_changes.affected(profile, session)
            item = next((item for item in items if import_notifications.allowed(item) and str(item.pk) == request.POST.get('preview_recipient')
                and (item.state == 'confirmed' or action == 'cancel' and item.net_received > 0)), None)
            if item is None:
                return JsonResponse({'error': 'This booking is no longer available.'}, status=400)
            before = {'start': session.starts_at.isoformat()}
            if action == 'edit':
                item = copy(item)
                item.starts_at, item.ends_at, item.room = form.instance.starts_at, form.instance.ends_at, form.instance.room
            data = content(item, 'canceled' if action == 'cancel' else 'rescheduled', before,
                refund_requested=form.cleaned_data.get('resolution') == 'with_refund' and item.net_received > 0,
                customer_message=form.cleaned_data['customer_message'],
                notification_template=form.cleaned_data.get('notification_template'))
            return JsonResponse(staff_notifications.preview_response(data))
        preflight = request.method == "POST" and request.headers.get("X-Session-Preflight") == "1" and action == "edit"
        if request.method == "POST":
            try:
                saved, form, preview = session_changes.save(request.user, school_slug, pk, action, request.POST,
                    preview_only=preflight, confirm_cancellation=action == 'cancel')
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
            else:
                if saved and not preflight:
                    if calendar_editor:
                        return JsonResponse({"saved": True})
                    messages.success(request, "Session canceled." if action == "cancel" else "Session updated.")
                    return redirect("scheduling:workshop_detail", school_slug=school_slug, pk=session.offering_id)
        if preflight:
            if saved:
                return JsonResponse({"valid": False, "errors": {"__all__": [{"message": "This change was already saved. Reopen the session."}]}}, status=400)
            return JsonResponse({"valid": not bool(form.errors), "errors": form.errors.get_json_data(),
                "review_token": form["review_token"].value() if not form.errors else "",
                "review_html": render_to_string("scheduling/session_change_review.html", {"preview": preview}) if not form.errors else ""},
                status=400 if form.errors else 200)
        context = _context(request, profile, role, "workshops")
        context.update(form=form, session=session, preview=preview, canceling=action == "cancel", scope_action=action,
            calendar_editor=calendar_editor, hide_setup_tabs=True,
            customers=session_changes.preview_rows(session_changes.affected(profile, session)))
        if action == 'cancel':
            items = session_changes.affected(profile, session)
            context.update(unknown_payment=any(item.order.import_restricted for item in items), cancellation_seats=sum(item.quantity for item in items),
                cancellation_paid=any(item.net_received > 0 for item in items),
                cancellation_recipients=[{'id': item.pk, 'name': item.workshop_request.purchaser_name,
                    'email': item.workshop_request.purchaser_email} for item in items
                    if import_notifications.allowed(item) and (item.state == 'confirmed' or item.net_received > 0) and item.workshop_request.purchaser_email])
        items = session_changes.affected(profile, session)
        context.update(staff_notifications.context(form,
            [staff_notifications.recipient(item) for item in items if import_notifications.allowed(item) and item.workshop_request.purchaser_email
                and (item.state == 'confirmed' or action == 'cancel' and item.net_received > 0)],
            heading='Email a cancellation notice' if action == 'cancel' else 'Email the updated session'))
        return render(request, "scheduling/session_change.html", context,
            status=400 if form.errors else 200)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def schedule(request, school_slug, offering_pk, action, *, session_editor=False, seed_pk=None):
    profile, role, offering = workshop_schedule.offering_for(request.user, school_slug, offering_pk, action)
    calendar_editor = editor_request(request, profile)
    with timezone.override(ZoneInfo(offering.location.timezone_name)):
        initial = {"first_date": timezone.localdate(), "interval": 1, "mode": "once", "visibility": "published"}
        if session_editor:
            initial["creation_token"] = workshop_schedule.creation_token(request.user, offering)
        if session_editor and request.GET.get("starts_at"):
            from django.utils.dateparse import parse_datetime
            try:
                start = parse_datetime(request.GET["starts_at"])
            except ValueError:
                start = None
            if start:
                initial.update(first_date=start.date(), start_time=start.time())
        seed_pk = seed_pk or request.GET.get("session", "")
        seed = offering.sessions.filter(pk=int(seed_pk) if seed_pk.isdigit() else None).first()
        series_seed = seed if seed and action != "create" and (seed.series_id or request.method == "POST" and request.POST.get("preview_token")) else None
        if seed_pk and action != "create" and not series_seed:
            raise Http404
        if seed:
            local = timezone.localtime(seed.starts_at)
            initial.update(first_date=max(timezone.localdate(), local.date() + timedelta(days=7 if action == "create" else 0)), weekday=local.weekday(),
                current_time=local.time(), start_time=local.time(), room=seed.room_id, capacity=seed.capacity,
                duration_minutes=round((seed.ends_at - seed.starts_at).total_seconds() / 60))
        form_class = workshop_schedule.NewSessionForm if session_editor else workshop_schedule.ScheduleForm
        form = form_class(request.POST if request.method == "POST" else None,
            offering=offering, action=action, initial=initial, seed=series_seed)
        if action != 'create' and request.method == 'POST' and request.headers.get('X-Notification-Preview') == '1':
            from copy import copy
            from .session_notifications import content
            form.notification_preview = True
            if not form.is_valid():
                return JsonResponse({'error': 'Check the schedule and email fields.'}, status=400)
            values = form.cleaned_data
            for current in workshop_schedule.matching(offering, values, series_seed):
                item = next((item for item in session_changes.affected(profile, current)
                    if import_notifications.allowed(item) and str(item.pk) == request.POST.get('preview_recipient')
                    and (item.state == 'confirmed' or action == 'cancel' and item.net_received > 0)), None)
                if item is None:
                    continue
                before = {'start': current.starts_at.isoformat()}
                if action == 'edit':
                    item = copy(item)
                    local = timezone.localtime(current.starts_at)
                    start = workshop_schedule.local_datetime(local.date(),
                        values.get('weekday_times', {}).get(local.weekday(), values['start_time']),
                        ZoneInfo(offering.location.timezone_name))
                    item.starts_at = start
                    item.ends_at = start.astimezone(datetime_timezone.utc) + timedelta(minutes=values.get('duration_minutes',
                        round((current.ends_at-current.starts_at).total_seconds()/60)))
                return JsonResponse(staff_notifications.preview_response(content(item,
                    'canceled' if action == 'cancel' else 'rescheduled', before,
                    refund_requested=values.get('resolution') == 'with_refund' and item.net_received > 0,
                    customer_message=values['customer_message'], notification_template=values.get('notification_template'))))
            return JsonResponse({'error': 'Choose a booking included in this schedule change.'}, status=400)
        rows = []
        recurring_edit = bool(series_seed and action == "edit")
        preflight = recurring_edit and request.headers.get("X-Session-Preflight") == "1"
        if recurring_edit and request.method == "GET":
            from django.http import QueryDict
            initial_data = QueryDict(mutable=True)
            initial_data.update({field.name: field.value() or "" for field in form})
            try:
                form, rows, _ = workshop_schedule.save(request.user, school_slug, offering_pk, action,
                    initial_data, seed=series_seed, preview_only=True)
            except ValidationError as exc:
                form = form_class(initial_data, offering=offering, action=action, seed=series_seed)
                form.is_valid()
                form.add_error(None, " ".join(exc.messages))
        if request.method == "POST":
            try:
                form, rows, saved = workshop_schedule.save(request.user, school_slug, offering_pk, action, request.POST,
                    seed=series_seed, session_editor=session_editor, preview_only=preflight)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
                form.data = form.data.copy()
                form.data["preview_token"] = ""
            else:
                if saved and not preflight:
                    if calendar_editor:
                        return JsonResponse({"saved": True, "session_created": True}) if session_editor else JsonResponse({"saved": True})
                    messages.success(request, "Schedule updated.")
                    return redirect("scheduling:workshop_detail", school_slug=school_slug, pk=offering.pk)
        context = _context(request, profile, role, "workshops")
        conflicts = sum(bool(row.get("conflicts")) for row in rows)
        recipients = {}
        for row in rows:
            row["seats"] = sum(customer["quantity"] for customer in row["rows"])
            for customer in row["rows"]:
                email = customer["email"].strip().lower()
                if email:
                    recipients.setdefault(email, {"name": customer["name"], "email": email})
        impact = {"rows": rows, "conflict_count": conflicts, "recipients": list(recipients.values())}
        notification_recipients = {customer['id']: customer for row in rows for customer in row['rows']
            if customer['email_allowed'] and customer['email'] and (customer['state'] == 'confirmed' or action == 'cancel' and customer['paid'] > 0)}
        if preflight:
            valid = not form.errors and not conflicts and bool(form["preview_token"].value())
            return JsonResponse({"valid": valid, "errors": form.errors.get_json_data(),
                "review_token": form["preview_token"].value() if valid else "",
                "notification_recipients": [{'id': item['id'], 'name': item['name']} for item in notification_recipients.values()],
                "review_html": render_to_string("scheduling/recurring_session_review.html", impact)}, status=200 if valid else 400)
        context.update(form=form, offering=offering, rows=rows, schedule_action=action,
            setup_return_url=reverse("scheduling:workshop_detail", kwargs={"school_slug": school_slug, "pk": offering.pk}),
            schedule_seed=seed.pk if seed else None, session=seed, multiple_sessions=True,
            canceling=action == "cancel", scope_action=action, session_editor=session_editor,
            booking_count=sum(row["count"] for row in rows), calendar_editor=calendar_editor, hide_setup_tabs=True)
        context.update(impact)
        if action != 'create':
            context.update(staff_notifications.context(form, list(notification_recipients.values()),
                heading='Email a cancellation notice' if action == 'cancel' else 'Email the updated sessions'))
        if recurring_edit:
            context["editor_action"] = reverse("scheduling:workshop_schedule", kwargs={"school_slug":school_slug,
                "offering_pk":offering.pk, "action":"edit"}) + f"?session={seed.pk}"
        return render(request, "scheduling/recurring_session_edit.html" if recurring_edit else "scheduling/workshop_schedule.html",
            context, status=400 if form.errors else 200)
