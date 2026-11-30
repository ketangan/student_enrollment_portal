from django.contrib import messages
from django import forms
from django.db import transaction
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from urllib.parse import urlencode

from core.services.portal_environment import scope_schools
from .access import require_access
from .capabilities import require_capability
from .guides import GuideForm, replace, uploads_enabled
from .models import SchedulingProfile
from .views import _context


class NotificationSettingsForm(forms.ModelForm):
    class Meta:
        model = SchedulingProfile
        fields = ["party_notifications_enabled", "workshop_notifications_enabled",
                  "appointment_reminders_enabled"]
        labels = {"party_notifications_enabled": "Party confirmations and guest-list reminders",
                  "workshop_notifications_enabled": "Workshop confirmations",
                  "appointment_reminders_enabled": "Appointment reminders"}


EMAIL_FILTERS = (("all", "All"), ("sent", "Sent"), ("not_sent", "Not sent"), ("failed", "Failed"))


class EmailHistoryForm(forms.Form):
    email_status = forms.ChoiceField(choices=EMAIL_FILTERS, required=False)
    before = forms.IntegerField(min_value=1, max_value=9223372036854775807, required=False)


def email_history(request, profile):
    from .message_models import BookingMessage
    form = EmailHistoryForm(request.GET)
    if not form.is_valid():
        raise Http404
    selected = form.cleaned_data["email_status"] or "all"
    before = form.cleaned_data["before"]
    query = BookingMessage.objects.filter(profile=profile, reservation__isnull=False)
    if selected == "sent":
        query = query.filter(state="sent")
    elif selected == "failed":
        query = query.filter(state__in=["failed", "uncertain"])
    elif selected == "not_sent":
        query = query.exclude(state__in=["sent", "failed", "uncertain"])
    if before:
        query = query.filter(pk__lt=before)
    # A stable cursor avoids duplicates when new emails arrive between batches.
    rows = list(query.only("public_id", "subject", "recipient", "created_at", "state").order_by("-pk")[:21])
    more = request.path + "?" + urlencode({"email_status": selected, "before": rows[19].pk}) if len(rows) > 20 else ""
    return {"recent_messages": rows[:20], "email_status": selected, "email_before": before or "",
        "email_more_url": more, "email_filters": [(key, label, request.path + "?" + urlencode({"email_status": key}))
            for key, label in EMAIL_FILTERS]}


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def settings(request, school_slug):
    profile, role = require_access(request.user, school_slug, "setup.edit", capability="workshops")
    get_object_or_404(scope_schools(SchedulingProfile.objects.all(), request, "school__"), pk=profile.pk)
    if request.method == "GET" and request.GET.get("email_history") == "1":
        return render(request, "scheduling/email_history_page.html",
            {"business": profile.school, **email_history(request, profile)})
    current = profile.design_guides.first()
    notification_action = request.method == "POST" and request.POST.get("action") == "notifications"
    form = GuideForm(request.POST if request.method == "POST" and not notification_action else None, request.FILES or None,
        initial={"current_version": current.pk if current else 0})
    notification_form = NotificationSettingsForm(request.POST if notification_action else None, instance=profile)
    if notification_action and notification_form.is_valid():
        with transaction.atomic():
            SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
            require_access(request.user, school_slug, "setup.edit", capability="workshops")
            from .setup import _audit
            previous = SchedulingProfile.objects.get(pk=profile.pk)
            before = {name: getattr(previous, name) for name in notification_form.fields}
            for name in notification_form.fields:
                setattr(profile, name, notification_form.cleaned_data[name])
            profile.save(update_fields=list(notification_form.fields))
            if profile.appointment_reminders_enabled:
                from .booking_email_templates import seed_defaults
                from .appointment_reminders import EVENTS
                seed_defaults(profile, events=EVENTS)
            _audit(request.user, profile, profile, before, "change")
        messages.success(request, "Notification settings saved.")
        return redirect(request.path)
    if request.method == "POST" and not notification_action and form.is_valid():
        try:
            replace(request.user, school_slug, form)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Design guide updated.")
            return redirect(request.path)
    context = _context(request, profile, role, "guest_communication")
    from .party_notifications import live_enabled
    from .reservation_email import demo_delivery_enabled
    from .appointment_reminders import EVENTS
    from core.models import SchoolEmailTemplate
    context.update(form=form, notification_form=notification_form, live_delivery=live_enabled(profile),
                   reminder_template_id=SchoolEmailTemplate.objects.filter(school=profile.school,
                       purpose="bookings", booking_event__in=EVENTS).order_by("name", "pk").values_list("pk", flat=True).first(),
                   demo_delivery=profile.school.is_demo and demo_delivery_enabled(profile),
                   **email_history(request, profile),
                   current_guide=current, guide_versions=profile.design_guides.select_related("uploaded_by")[:20],
                   uploads_enabled=uploads_enabled())
    return render(request, "scheduling/guest_communication.html", context, status=400 if form.errors or notification_form.errors else 200)


@never_cache
@require_GET
def download(request, school_slug, pk=None):
    profile = get_object_or_404(scope_schools(SchedulingProfile.objects.select_related("school"), request, "school__"),
                               school__slug=school_slug, enabled=True)
    require_capability(profile, "workshops")
    if pk is not None:
        require_access(request.user, school_slug, "setup.edit", capability="workshops")
        guide = get_object_or_404(profile.design_guides, pk=pk)
    else:
        guide = profile.design_guides.first()
    if guide is None:
        raise Http404
    try:
        stream = guide.file.open("rb")
    except FileNotFoundError:
        raise Http404
    response = FileResponse(stream, as_attachment=True, filename="design-guide.pdf", content_type="application/pdf")
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response
