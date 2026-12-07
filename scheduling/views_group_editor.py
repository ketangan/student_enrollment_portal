import json

from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from . import group_session_editor as groups, session_changes
from .session_students import editor_student_choices, submission_student
from .views import _context
from .views_session_editor import student_access, disable_historical_form, resource_options as shared_resource_options


def resource_options(user, profile, data, session):
    initial = groups.initial_values(user, profile, session)
    values = data.copy()
    values["revision"] = initial["revision"]
    values["name"] = values.get("name") or "Group session"
    rows = groups.roster(profile, session)
    return shared_resource_options(profile, "group", values, session,
        form_factory=lambda candidate: groups.GroupSessionForm(candidate, profile=profile,
            session=session, initial=initial, roster_rows=rows), planner=groups.plan, capacity_field="capacity")


def editor(request, school_slug, pk=None):
    profile, role = groups.access(request.user, school_slug)
    student_access(request, school_slug)
    session = session_changes.get_session(profile, pk) if pk else None
    if session and (not session.lesson_service_id or session.camps.exists()):
        raise Http404
    read_only = bool(session and (session.canceled_at or session.starts_at <= timezone.now()))
    if read_only and (request.method != 'GET' or request.GET.get('mode')):
        return JsonResponse({'error': 'This session is read-only.'}, status=400)
    initial = groups.initial_values(request.user, profile, session)
    if not session:
        from .session_editor_forms import calendar_start_initial
        calendar_start_initial(request, initial)
    mode = request.GET.get("mode")
    if mode == "options":
        return JsonResponse(resource_options(request.user, profile, request.GET, session))
    if mode == "validate":
        data = request.GET.copy()
        data["revision"] = initial["revision"]
        form = groups.GroupSessionForm(data, profile=profile, session=session, initial=initial)
        return JsonResponse(form.validation_payload())
    form = groups.GroupSessionForm(request.POST if request.method == "POST" else None,
        profile=profile, session=session, initial=initial)
    if read_only:
        disable_historical_form(form, initial)
    if mode == "students":
        raw = request.GET.get("service", "")
        service = form.fields["service"].queryset.filter(pk=initial.get("service") if form.fields["service"].disabled
            else raw if raw.isdigit() else 0).first()
        if not service:
            return JsonResponse({"count": 0, "students": [], "next_page": None})
        try:
            keys = json.loads(request.GET.get("roster") or "[]")
            if not isinstance(keys, list) or len(keys) > 10000 or any(not isinstance(k, str) for k in keys):
                raise ValueError
            return JsonResponse(editor_student_choices(profile, service.program, query=request.GET.get("q", ""),
                page=int(request.GET.get("page", "1")),
                exclude_students=[k[2:] for k in keys if k.startswith("s:") and k[2:].isdigit()],
                exclude_enrollments=[k[2:] for k in keys if k.startswith("e:") and k[2:].isdigit()]))
        except (ValueError, ValidationError):
            return JsonResponse({"error": "Choose a valid search."}, status=400)
    review = None
    if request.method == "POST" and form.is_valid():
        try:
            result, _ = groups.save(request.user, school_slug, request.POST, pk)
            if result.get("saved"):
                return JsonResponse({"saved": True})
            review = result["review"]
            form.data = form.data.copy()
            form.data.update(change_token=result["change_token"], review_token=result["review_token"])
        except ValidationError as exc:
            form.add_error(None, exc)
    rows = form.roster_rows
    if form.is_bound:
        # Only hydrate names from authorized, validated server records, never raw JSON labels.
        selected = set(form.cleaned_data.get("roster_keys", [r["key"] for r in rows]))
        rows = [r for r in rows if r["key"] in selected]
        present = {r["key"] for r in rows}
        for student in form.cleaned_data.get("roster_students", []):
            if f"s:{student.pk}" not in present:
                rows.append({"key": f"s:{student.pk}", "name": student.name, "email": student.household.email,
                    "quantity": 1, "protected": False})
        for submission in form.cleaned_data.get("roster_enrollments", []):
            student = submission_student(submission)
            rows.append({"key": f"e:{submission.pk}", "name": student.name, "email": student.household.email,
                "quantity": 1, "protected": False})
    serializable = [{k: v for k, v in r.items() if k != "reservation"} for r in rows]
    context = _context(request, profile, role, "lessons")
    context.update(form=form, session_format="group", editing=bool(session), group_roster=serializable,
        readonly_occupied=sum(row['quantity'] for row in serializable),
        read_only=read_only,
        editor_title=f'{"View" if read_only else "Edit" if session else "New"} group session', group_review=review,
        group_series=session.series_id if session else None,
        return_url=reverse("scheduling:school_schedule", args=[school_slug]),
        cancel_url=reverse("scheduling:session_cancel", args=[school_slug, pk]) if pk else "")
    return render(request, "scheduling/school/session_editor.html", context, status=400 if form.errors else 200)
