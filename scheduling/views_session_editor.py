from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.utils import timezone

from core.services.school_permissions import require_school_role
from core.views_school_common import _get_accessible_school_for_admin
from . import session_editor
from .lessons import lesson_access
from .session_editor_forms import SessionEditorForm
from .session_students import editor_student_choices, submission_student
from .views import _context


def student_access(request, slug):
    school = _get_accessible_school_for_admin(request, slug)
    require_school_role(request, school, "editor")


def disable_historical_form(form, initial):
    # Retired resources must still be visible on historical sessions.
    for name in ('service', 'teacher', 'room', 'location', 'student'):
        if name in form.fields and initial.get(name):
            field = form.fields[name]
            field.queryset = field.queryset.model.objects.filter(pk=initial[name])
            field.widget.choices = field.choices
    for field in form.fields.values():
        field.disabled = True


def resource_options(profile, session_format, data, item, *, form_factory=None, planner=session_editor.plan,
                     capacity_field=None):
    build = form_factory or (lambda values: SessionEditorForm(values, profile=profile, session_format=session_format, occurrence=item))
    base = build(data)
    teachers, rooms = [], []
    for field, results in (("teacher", teachers), ("room", rooms)):
        for resource in base.fields[field].queryset[:100]:
            values = data.copy()
            values[field] = str(resource.pk)
            if field == "teacher":
                values["room"] = ""
            form = build(values)
            available, reason = None, ""
            if form.is_valid():
                try:
                    rows = planner(form)
                    reason = next((r["reason"] for r in rows if r["state"] != "scheduled"), "")
                    available = not bool(reason)
                except ValidationError as exc:
                    available, reason = False, "; ".join(exc.messages)
            elif field == "room":
                from .room_policy import validate_room
                raw_service = base["service"].value()
                service = base.fields["service"].queryset.filter(pk=raw_service if str(raw_service).isdigit() else 0).first()
                if service:
                    try:
                        capacity = int(data.get(capacity_field) or 1) if capacity_field else 1
                        validate_room(profile, resource, service, capacity)
                        if capacity > resource.capacity:
                            raise ValidationError("The class exceeds this room's student capacity.")
                    except (ValueError, ValidationError) as exc:
                        available, reason = False, "; ".join(exc.messages) if isinstance(exc, ValidationError) else "Choose a valid capacity."
            results.append({"id": resource.pk, "name": resource.name, "available": available, "reason": reason})
        results.sort(key=lambda r: (r["available"] is False, r["name"].casefold()))
    dates = [value.date().isoformat() for value in base.dates()] if base.is_valid() else []
    return {"teachers": teachers, "rooms": rooms, "dates": dates}


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def editor(request, school_slug, session_format, pk=None):
    if session_format == "group":
        from .views_group_editor import editor as group_editor
        return group_editor(request, school_slug, pk)
    if session_format not in {"private", "trial"}:
        raise Http404
    profile, role = lesson_access(request.user, school_slug, "sessions.edit")
    session_editor.require_editor(profile)
    item = session_editor.occurrence_for(profile, pk) if pk else None
    if item and ("trial" if item.is_trial_session else "private") != session_format:
        raise Http404
    read_only = bool(item and (item.state != 'scheduled' or item.starts_at <= timezone.now()))
    if read_only and (request.method != 'GET' or request.GET.get('mode')):
        return JsonResponse({'error': 'This session is read-only.'}, status=400)
    initial = {"revision": session_editor.revision_token(request.user, profile, session_format, item)}
    if not item:
        from .session_editor_forms import calendar_start_initial
        calendar_start_initial(request, initial)
    if item:
        series = item.series
        local = item.starts_at.astimezone(ZoneInfo(series.location.timezone_name))
        initial.update(service=series.service_id, student=item.assigned_student_id,
            teacher=series.teacher_id, location=series.location_id, room=series.room_id,
            first_date=local.date(), last_date=local.date(), start_time=local.time(),
            duration_minutes=int((item.ends_at - item.starts_at).total_seconds() / 60))
    mode = request.GET.get("mode")
    if mode in {"students", "options", "validate"}:
        data = request.GET.copy()
        data["revision"] = initial["revision"]
        form = SessionEditorForm(data, profile=profile, session_format=session_format, occurrence=item)
        if mode == "validate":
            if data.get("student") or data.get("enrollment"):
                student_access(request, school_slug)
            return JsonResponse(form.validation_payload())
        if mode == "options":
            return JsonResponse(resource_options(profile, session_format, data, item))
        student_access(request, school_slug)
        service = form.fields["service"].queryset.filter(pk=data.get("service") if str(data.get("service")).isdigit() else 0).first()
        if not service or not service.program_id:
            return JsonResponse({"count": 0, "students": [], "next_page": None})
        try:
            result = editor_student_choices(profile, service.program, directory=False, query=request.GET.get("q", ""), page=int(request.GET.get("page", "1")))
            return JsonResponse(result)
        except (ValueError, ValidationError):
            return JsonResponse({"error": "Choose a valid search and page."}, status=400)
    if request.method == "POST" and (request.POST.get("student") or request.POST.get("enrollment")):
        student_access(request, school_slug)
    form = SessionEditorForm(request.POST if request.method == "POST" else None, profile=profile,
        session_format=session_format, occurrence=item, initial=initial)
    if read_only:
        disable_historical_form(form, initial)
    if request.method == "POST" and form.is_valid():
        try:
            series = session_editor.save(request.user, school_slug, session_format, request.POST, pk)
            return JsonResponse({"saved": True, "id": str(series.public_id)})
        except ValidationError as exc:
            form.add_error(None, exc)
    student_id = form["student"].value()
    selected = form.fields["student"].queryset.filter(pk=student_id if str(student_id).isdigit() else 0).first()
    if not selected and str(form["enrollment"].value()).isdigit():
        submission = form.fields["enrollment"].queryset.filter(pk=form["enrollment"].value()).first()
        selected = submission_student(submission) if submission else None
    context = _context(request, profile, role, "lessons")
    context.update(form=form, session_format=session_format, editing=bool(item), selected_student=selected,
        read_only=read_only,
        editor_title=f'{"View" if read_only else "Edit" if item else "New"} {session_format} session',
        return_url=reverse("scheduling:school_schedule", args=[school_slug]),
        cancel_url=reverse("scheduling:lesson_cancel", args=[school_slug, pk]) if item else "")
    return render(request, "scheduling/school/session_editor.html", context, status=400 if form.errors else 200)
