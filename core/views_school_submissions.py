import copy
import csv
import io
import json
import logging
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from functools import partial
from urllib.parse import urlencode

from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, Exists, IntegerField, OuterRef, Prefetch, Q, Value, When
from django.http import Http404, HttpResponse, FileResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from django.contrib import messages
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_http_methods
from django_ratelimit.decorators import ratelimit
from django_ratelimit.exceptions import Ratelimited
from django.core.validators import validate_email as _validate_email
from django.core.exceptions import ValidationError as _ValidationError

from .models import (
    AdminAuditLog,
    DraftSubmission,
    Lead,
    LEAD_SOURCE_CHOICES,
    LEAD_STATUS_CHOICES,
    LEAD_STATUS_CONTACTED,
    LEAD_STATUS_ENROLLED,
    LEAD_STATUS_LOST,
    LEAD_STATUS_NEW,
    LEAD_STATUS_TRIAL_SCHEDULED,
    School,
    SchoolProgram,
    Submission,
    StudentTag,
    SubmissionFile,
)
from .services import feature_flags as ff
from scheduling.admissions import direct_application_allowed
from .services.config_loader import (
    application_available,
    valid_form_structure,
    find_email_field_key,
    fixed_program_label,
    get_forms,
    has_application_fields,
    get_program_options,
    load_school_config,
    PROGRAM_FIELD_KEYS,
)
from .services.form_utils import build_option_label_map
from .services.admin_submission_yaml import (
    build_yaml_sections,
    get_effective_submission_status_choices,
    get_submission_status_choices,
    get_submission_workflow_filters,
    get_submission_workflow_transitions,
)
from .services.admin_lead_yaml import (
    get_lead_workflow_filters,
    get_lead_workflow_transitions,
)
from core.admin.audit import log_admin_audit
from .services.validation import validate_submission
from .services.notifications import (
    manual_confirmation_config,
    send_applicant_confirmation_email,
    send_resume_link_email,
    send_status_link_email,
    send_submission_notification_email,
    send_admin_message,
    _resolve_from_email,
)
from .services.lead_conversion import try_convert_lead
from .services.programs import catalog_form_key, place_new_submission, resolve_submission_program_and_session
from .services.integrations import get_export_configs, normalize_csv_value, resolve_export_row
from .services.ai_summary import generate_ai_summary
from .services.capacity import get_capacity_summary, get_program_field_key, get_program_value
from .services.school_permissions import require_school_role
from .forms_tags import StudentTagSelectionForm
from .services.student_tags import bulk_update_submission_tags

from .views_school_common import *  # noqa: F401,F403
from .views_school_common import (  # noqa: F401 — private names not exported by *
    _get_accessible_school_for_admin,
    _log_page_view,
    _safe_load_school_config,
    _safe_redirect_url,
    _school_admin_base_context,
    _apply_submission_filters,
    _build_submission_row,
    _extract_contact_field,
    _build_list_url,
    _parse_sort,
    _PARENT_EMAIL_KEYS,
    _PARENT_PHONE_KEYS,
    _SMART_FILTERS,
    _SMART_FILTER_KEYS,
)
from .views_public import _strip_file_fields, _plain_post_values  # noqa: F401


_SCHED_FIELD_LABELS = {
    "sched_day_preference": "Weekday / Weekend preference",
    "sched_preferred_timing": "Preferred time of day",
    "sched_days_unavailable": "Days that don't work",
    "sched_preferred_slot": "Ideal day and time",
    "sched_preferred_start_week": "Preferred start week",
}


def _submission_tag_filter(request, school, qs):
    form = StudentTagSelectionForm(request.GET, school=school)
    if not form.is_valid():
        raise _ValidationError("Selected tags are unavailable. Clear the tag filter and try again.")
    selected = list(form.cleaned_data["tags"])
    if selected:
        qs = qs.filter(tags__in=selected).distinct()
    return qs, form, selected


def _extract_sched_fields_from_submission(submission) -> list[dict]:
    data = submission.data or {}
    result = []
    for key, label in _SCHED_FIELD_LABELS.items():
        raw = data.get(key)
        if raw:
            value = ", ".join(str(v) for v in raw) if isinstance(raw, list) else str(raw)
            result.append({"key": key, "label": label, "value": value})
    return result


def _get_display_form_dict(forms: dict, form_key: str) -> dict:
    """
    Return the form dict (with a 'sections' key) to use for admin display/edit.

    For multi-step submissions (form_key='multi'), all steps' sections are merged
    so the admin sees every field from every page in a single view.
    For single-form or named-form submissions, the matching form entry is returned.
    """
    if form_key == "multi" and forms:
        combined = []
        for step_entry in forms.values():
            step_form = step_entry.get("form", {}) if isinstance(step_entry, dict) else {}
            combined.extend(step_form.get("sections") or [])
        return {"sections": combined}
    form_entry = forms.get(form_key) or forms.get("default") or {}
    return form_entry.get("form", {}) if isinstance(form_entry, dict) else {}


@login_required
def school_submissions_view(request, school_slug: str):
    """
    Modern submissions list for school admins.
    URL: /schools/<slug>/admin/submissions/
    Filters: ?filter=<workflow_key>  ?status=<exact>  ?q=<search>

    When the school YAML defines admin.submission_workflow.filters, the template
    renders named filter tabs (?filter=needs_review etc.) instead of the generic
    status dropdown. Both parameters co-exist: ?filter= takes precedence.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    _log_page_view(request, school, "submissions_list")

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}
    label_map = build_option_label_map(config.form) if (config and config.form) else {}

    workflow_filters = get_submission_workflow_filters(config_raw)

    active_filter = (request.GET.get("filter") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    search_q = (request.GET.get("q") or "").strip()
    program_filter = (request.GET.get("program") or "").strip()

    _SUB_SORTABLE = {"submitted", "last_activity"}
    _SUB_SORT_NATURAL_DIR = {"submitted": "desc", "last_activity": "desc"}
    sort_key, sort_dir = _parse_sort(request, _SUB_SORTABLE, default="submitted", default_dir="desc")
    _ord = "" if sort_dir == "asc" else "-"
    _orm_sort = f"{_ord}updated_at" if sort_key == "last_activity" else f"{_ord}created_at"

    # select_related school+program avoids N+1 from program_display_name().
    _now = timezone.now()
    qs = _apply_submission_filters(
        Submission.objects.filter(school=school).select_related("school", "program").annotate(
            has_files=Exists(SubmissionFile.objects.filter(submission=OuterRef("pk"))),
        ).order_by(_orm_sort),
        active_filter, status_filter, workflow_filters, search_q,
        program_filter=program_filter,
    )

    tags_enabled = school.features.student_tags_enabled
    tag_filter_error = ""
    try:
        qs, tag_filter_form, selected_tags = _submission_tag_filter(request, school, qs)
    except _ValidationError as exc:
        tag_filter_error = exc.messages[0]
        qs, selected_tags = qs.none(), []
        tag_filter_form = StudentTagSelectionForm(school=school)
    selected_tag_ids = [tag.pk for tag in selected_tags]
    bulk_tags_form = None
    if tags_enabled:
        # Both pickers share one school-owned choices query, independent of row count.
        tag_choices = list(school.student_tags.filter(is_archived=False).values_list("pk", "name"))
        tag_filter_form.fields["tags"].choices = tag_choices
        bulk_tags_form = StudentTagSelectionForm(school=school, auto_id="bulk_%s")
        bulk_tags_form.fields["tags"].choices = tag_choices
        qs = qs.prefetch_related(Prefetch(
            "tags", queryset=StudentTag.objects.filter(school=school), to_attr="display_tags",
        ))
    display_rows, display_cap_hit = fetch_queryset_with_cap(qs, 200)
    result_count = qs.count() if display_cap_hit else len(display_rows)

    fixed_label = fixed_program_label(config)
    submissions = [
        _build_submission_row(s, label_map, school_slug=school_slug, fixed_label=fixed_label)
        for s in display_rows
    ]
    if tags_enabled:
        for row, submission in zip(submissions, display_rows):
            row["tags"] = submission.display_tags

    # Distinct statuses for the fallback dropdown (only rendered when no workflow_filters).
    status_choices = list(
        Submission.objects.filter(school=school)
        .values_list("status", flat=True)
        .distinct()
        .order_by("status")
    )

    allowed_statuses, _ = get_effective_submission_status_choices(config_raw, school)
    # Checkboxes and bulk bar are always shown — download/print work without YAML workflow.
    # The status-update dropdown is independently gated on having bulk_status_choices.
    workflow_actions_enabled = True

    # Metrics — school-wide status counts (not affected by active filter/search).
    sub_by_status = {
        row["status"]: row["n"]
        for row in Submission.objects.filter(school=school).values("status").annotate(n=Count("id"))
    }
    submissions_metrics = {
        "new": sub_by_status.get(STATUS_NEW, 0),
        "total": sum(sub_by_status.values()),
    }

    _export_params = {}
    if active_filter:
        _export_params["filter"] = active_filter
    elif status_filter:
        _export_params["status"] = status_filter
    if program_filter:
        _export_params["program"] = program_filter
    if search_q:
        _export_params["q"] = search_q
    if selected_tag_ids:
        _export_params["tags"] = selected_tag_ids
    export_base = reverse("school_submission_export", kwargs={"school_slug": school_slug})
    export_url = export_base + ("?" + urlencode(_export_params, doseq=True) if _export_params else "")

    _qs_suffix = ("?" + urlencode(_export_params, doseq=True)) if _export_params else ""
    export_profiles = [
        {
            "name": profile_name,
            "url": reverse(
                "school_submission_profile_export",
                kwargs={"school_slug": school_slug, "profile_name": profile_name},
            ) + _qs_suffix,
        }
        for profile_name in get_export_configs(config_raw)
    ]

    from core.services.url_builder import request_reverse
    direct = direct_application_allowed(school)
    apply_url = ""
    if direct and application_available(school, config):
        apply_url = request_reverse(request, "apply", kwargs={"school_slug": school_slug})

    capacity_summary = get_capacity_summary(school, config_raw)

    # Column filter data — program filter only shown for FK-backed schools.
    sub_base = reverse("school_submissions", kwargs={"school_slug": school_slug})
    build_sub_url = partial(_build_list_url, sub_base, tags=selected_tag_ids)
    clear_tags_url = _build_list_url(sub_base, active_filter=active_filter, status_filter=status_filter,
                                    program_filter=program_filter, search_q=search_q, sort=sort_key, sort_dir=sort_dir)
    show_program_filter = bool(school.program_field_key)
    program_options = (
        list(
            SchoolProgram.objects.filter(school=school, is_deleted=False)
            .order_by("display_order", "name")
            .values_list("name", flat=True)
        )
        if show_program_filter else []
    )
    # Per-option URLs for the column header dropdown panels.
    # Status filter links intentionally omit active_filter to resolve smart-filter conflict.
    program_filter_urls = {
        prog: build_sub_url(active_filter=active_filter, status_filter=status_filter, search_q=search_q, program_filter=prog, sort=sort_key, sort_dir=sort_dir)
        for prog in program_options
    }
    status_filter_urls = {
        st: build_sub_url(program_filter=program_filter, search_q=search_q, status_filter=st, sort=sort_key, sort_dir=sort_dir)
        for st in allowed_statuses
    }
    clear_program_url = build_sub_url(active_filter=active_filter, status_filter=status_filter, search_q=search_q, sort=sort_key, sort_dir=sort_dir)
    clear_status_url = build_sub_url(active_filter=active_filter, program_filter=program_filter, search_q=search_q, sort=sort_key, sort_dir=sort_dir)
    clear_filter_url = build_sub_url(status_filter=status_filter, program_filter=program_filter, search_q=search_q, sort=sort_key, sort_dir=sort_dir)
    active_filter_label = (_SMART_FILTERS.get(active_filter) or {}).get("label", active_filter) if active_filter else ""

    def _sub_sort_url(field):
        new_dir = ("asc" if sort_dir == "desc" else "desc") if field == sort_key else _SUB_SORT_NATURAL_DIR[field]
        return build_sub_url(active_filter=active_filter, status_filter=status_filter,
                               program_filter=program_filter, search_q=search_q, sort=field, sort_dir=new_dir)
    sub_sort_urls = {f: _sub_sort_url(f) for f in _SUB_SORTABLE}

    from core.services.playdates import get_playdate_config

    ctx = _school_admin_base_context(request, school, "submissions")
    ctx.update(
        {
            "submissions": submissions,
            "student_tags_enabled": tags_enabled,
            "tag_filter_form": tag_filter_form,
            "bulk_tags_form": bulk_tags_form,
            "tag_filter_error": tag_filter_error,
            "selected_tags": selected_tags,
            "clear_tags_url": clear_tags_url,
            "playdate_enabled": get_playdate_config(config_raw) is not None,
            "total_count": len(submissions),
            "result_count": result_count,
            "display_cap_hit": display_cap_hit,
            "active_filter": active_filter,
            "active_filter_label": active_filter_label,
            "status_filter": status_filter,
            "program_filter": program_filter,
            "search_q": search_q,
            "status_choices": status_choices,
            "workflow_filters": workflow_filters,
            "workflow_actions_enabled": workflow_actions_enabled,
            "submissions_url": sub_base,
            "status_update_url_name": "school_submission_status_update",
            "bulk_status_choices": allowed_statuses,
            "bulk_update_url": reverse(
                "school_submission_bulk_status_update",
                kwargs={"school_slug": school_slug},
            ),
            "submissions_metrics": submissions_metrics,
            "export_url": export_url,
            "export_profiles": export_profiles,
            "apply_url": apply_url,
            "can_create_submission": direct and bool(_staff_application_forms(config)),
            "smart_filters": _SMART_FILTERS,
            "capacity_summary": capacity_summary,
            "show_program_filter": show_program_filter,
            "program_options": program_options,
            "program_filter_urls": program_filter_urls,
            "status_filter_urls": status_filter_urls,
            "clear_program_url": clear_program_url,
            "clear_status_url": clear_status_url,
            "clear_filter_url": clear_filter_url,
            "sort_key": sort_key,
            "sort_dir": sort_dir,
            "sub_sort_urls": sub_sort_urls,
        }
    )
    return render(request, "school_admin/submissions.html", ctx, status=400 if tag_filter_error else 200)


# ── School admin: submission CSV export ──────────────────────────────────────

@login_required
@require_http_methods(["GET"])
def school_submission_export_view(request, school_slug: str):
    """
    Export filtered submissions as CSV.
    GET /schools/<slug>/admin/submissions/export/

    Respects the same filter params as the list view:
      filter= (named workflow filter key)
      status= (exact status)
      q=      (search — applies Python-level search with no row cap)

    Columns: fixed metadata (ID, Status, Submitted At, Internal Notes)
    followed by all YAML form fields in schema order (label as header).

    Reuses:
      _apply_submission_filters   — identical filtering logic as the list view
      build_yaml_sections         — YAML field order and labels (schema-driven)
      normalize_csv_value         — type-safe value serialisation
      log_admin_audit             — audit trail for every export
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}

    workflow_filters = get_submission_workflow_filters(config_raw)

    active_filter = (request.GET.get("filter") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    search_q = (request.GET.get("q") or "").strip()
    program_filter = (request.GET.get("program") or "").strip()

    qs = _apply_submission_filters(
        Submission.objects.filter(school=school).select_related("school", "program").order_by("-created_at"),
        active_filter, status_filter, workflow_filters, search_q,
        program_filter=program_filter,
    )

    try:
        qs, _, _ = _submission_tag_filter(request, school, qs)
    except _ValidationError as exc:
        return HttpResponse(exc.messages[0], status=400)
    # No row cap for exports — iterate all matching rows.
    all_submissions = list(qs)

    # YAML-ordered field list for columns — same source as detail page rendering.
    # build_yaml_sections with empty data gives us (key, label) without values.
    yaml_sections = build_yaml_sections(config, existing_data={}) if config else []
    yaml_fields: list[tuple[str, str]] = [
        (f["key"], f["label"])
        for sec in yaml_sections
        for f in sec["fields"]
    ]

    fixed_headers = [
        "Submission ID", "Status", "Enrolled", "Submitted At", "Internal Notes", "Linked Lead ID",
    ]
    headers = fixed_headers + [label for _, label in yaml_fields]

    # Build submission_pk → lead_id lookup in one query to avoid N+1.
    sub_ids = [s.id for s in all_submissions]
    lead_by_sub: dict[int, int] = {
        row["converted_submission_id"]: row["id"]
        for row in Lead.objects.filter(
            school=school, converted_submission_id__in=sub_ids
        ).values("id", "converted_submission_id")
    } if sub_ids and school.features.leads_enabled else {}

    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{school.slug}-submissions.csv"'

    writer = csv.writer(resp)
    writer.writerow(headers)

    for s in all_submissions:
        data = s.data or {}
        is_enrolled = (s.status or "") == STATUS_ENROLLED
        writer.writerow(
            [
                s.public_id,
                s.status or "",
                "Yes" if is_enrolled else "No",
                timezone.localtime(s.created_at).strftime("%Y-%m-%d %H:%M"),
                s.internal_notes or "",
                lead_by_sub.get(s.id, ""),
            ]
            + [normalize_csv_value(data.get(key)) for key, _ in yaml_fields]
        )

    log_admin_audit(
        request=request,
        action="action",
        obj=school,
        changes={},
        extra={"name": "export_csv", "model": "submission", "count": len(all_submissions)},
    )

    return resp


# ── School admin: submission profile (Brightwheel etc.) export ───────────

@login_required
@require_http_methods(["GET"])
def school_submission_profile_export_view(request, school_slug: str, profile_name: str):
    """
    Export filtered submissions using a YAML-configured export profile.
    GET /schools/<slug>/admin/submissions/export/<profile_name>/

    profile_name must match a key under exports: in the school's YAML.
    Respects the same filter params as the standard export view.
    Uses resolve_export_row() to map submission data → profile columns.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}

    export_configs = get_export_configs(config_raw)
    if profile_name not in export_configs:
        raise Http404(f"Export profile '{profile_name}' not found.")

    field_map = export_configs[profile_name]
    workflow_filters = get_submission_workflow_filters(config_raw)

    active_filter = (request.GET.get("filter") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    search_q = (request.GET.get("q") or "").strip()
    program_filter = (request.GET.get("program") or "").strip()

    qs = _apply_submission_filters(
        Submission.objects.filter(school=school).order_by("-created_at"),
        active_filter, status_filter, workflow_filters, search_q,
        program_filter=program_filter,
    )
    try:
        qs, _, _ = _submission_tag_filter(request, school, qs)
    except _ValidationError as exc:
        return HttpResponse(exc.messages[0], status=400)
    all_submissions = list(qs)

    from .services.integrations import slugify_export_name
    filename = f"{school.slug}-{slugify_export_name(profile_name)}-export.csv"
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'

    writer = csv.writer(resp)
    writer.writerow(list(field_map.keys()))

    all_warnings: list[str] = []
    for s in all_submissions:
        row, warnings = resolve_export_row(s.data or {}, field_map)
        writer.writerow([row.get(col, "") for col in field_map.keys()])
        all_warnings.extend(warnings)

    if all_warnings:
        logger.warning(
            "Profile export '%s' for school '%s' had %d mapping warning(s): %s",
            profile_name, school_slug, len(all_warnings), "; ".join(all_warnings[:10]),
        )

    log_admin_audit(
        request=request,
        action="action",
        obj=school,
        changes={},
        extra={"name": "export_csv", "model": "submission", "profile": profile_name, "count": len(all_submissions)},
    )

    return resp


# ── School admin: submission status update ────────────────────────────────

@login_required
@require_http_methods(["POST"])
def school_submission_status_update_view(request, school_slug: str, submission_id: int):
    """
    Inline status transition for a single submission.

    POST /schools/<slug>/admin/submissions/<id>/status/

    Required POST params:
      new_status  — target status string
      next        — (optional) full local path+query to redirect back to;
                    validated for safety; falls back to submissions list URL

    Validation (all must pass or request is rejected with an error message):
      1. Submission belongs to this school (school scoped get_object_or_404).
      2. new_status is in this school's configured submission_statuses.
      3. School YAML defines submission_workflow.transitions.
      4. The transition from submission.status → new_status is explicitly allowed.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    new_status = (request.POST.get("new_status") or "").strip()
    next_url   = (request.POST.get("next") or "").strip()

    fallback     = reverse("school_submissions", kwargs={"school_slug": school_slug})
    redirect_url = _safe_redirect_url(request, next_url, fallback)

    # School-scoped lookup: submission_id not belonging to this school → 404.
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}

    effective_statuses, _ = get_effective_submission_status_choices(config_raw, school)
    if new_status not in effective_statuses:
        messages.error(request, f"'{new_status}' is not a valid status for this school.")
        return redirect(redirect_url)

    old_status = submission.status
    submission.status = new_status
    extra = {"name": "status_update", "from": old_status, "to": new_status}
    system_statuses = {STATUS_ENROLLED, STATUS_WAITLISTED}
    if old_status in system_statuses or new_status in system_statuses:
        extra["manual_enrollment_override"] = True
        if submission.program:
            extra["program_code"] = submission.program.code
        if submission.session:
            extra["session_code"] = str(submission.session.id)
    with transaction.atomic():
        submission.save(update_fields=["status", "updated_at"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra=extra,
        )

    messages.success(request, f"Status updated to \"{new_status}\".")
    return redirect(redirect_url)


# ── School admin: bulk submission status update ───────────────────────────

@login_required
@require_http_methods(["POST"])
def school_submission_bulk_status_update_view(request, school_slug: str):
    """
    Bulk inline status transition for multiple submissions.

    POST /schools/<slug>/admin/submissions/bulk-status/

    Required POST params:
      submission_ids  — repeated (one value per selected submission)
      new_status      — target status string
      next            — (optional) full local path+query to redirect back to;
                        validated for safety; falls back to submissions list URL

    Per-submission logic:
      - School-scoped lookup (cross-school IDs silently excluded).
      - Transition validated against YAML workflow per submission.
      - Eligible → update + audit log. Ineligible → skip + count.
      - Flash message reports updated/skipped counts.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    new_status = (request.POST.get("new_status") or "").strip()
    next_url   = (request.POST.get("next") or "").strip()
    raw_ids    = request.POST.getlist("submission_ids")

    fallback     = reverse("school_submissions", kwargs={"school_slug": school_slug})
    redirect_url = _safe_redirect_url(request, next_url, fallback)

    if not raw_ids:
        messages.error(request, "No submissions selected.")
        return redirect(redirect_url)

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}

    effective_statuses, _ = get_effective_submission_status_choices(config_raw, school)
    if new_status not in effective_statuses:
        messages.error(request, f"'{new_status}' is not a valid status for this school.")
        return redirect(redirect_url)

    # Parse IDs — ignore non-integer values silently.
    ids = []
    for sid in raw_ids:
        try:
            ids.append(int(sid))
        except (ValueError, TypeError):
            pass

    if not ids:
        messages.error(request, "No valid submissions selected.")
        return redirect(redirect_url)

    # School-scoped queryset — cross-school IDs silently excluded.
    submissions = list(Submission.objects.filter(id__in=ids, school=school))
    if not submissions:
        messages.error(request, "No matching submissions found.")
        return redirect(redirect_url)

    updated = 0
    for sub in submissions:
        old_status = sub.status
        sub.status = new_status
        sub.save(update_fields=["status", "updated_at"])
        extra = {"name": "bulk_status_update", "from": old_status, "to": new_status}
        system_statuses = {STATUS_ENROLLED, STATUS_WAITLISTED}
        if old_status in system_statuses or new_status in system_statuses:
            extra["manual_enrollment_override"] = True
            if sub.program:
                extra["program_code"] = sub.program.code
            if sub.session:
                extra["session_code"] = str(sub.session.id)
        log_admin_audit(
            request=request,
            action="action",
            obj=sub,
            changes={},
            extra=extra,
        )
        updated += 1

    noun = "submission" if updated == 1 else "submissions"
    if updated:
        messages.success(request, f"{updated} {noun} updated to \"{new_status}\".")
    else:
        messages.warning(request, "No submissions found to update.")

    return redirect(redirect_url)


@login_required
@require_http_methods(["POST"])
def school_submission_inline_status_view(request, school_slug: str, submission_id: int):
    """
    Inline status override from the submissions list.
    POST /schools/<slug>/admin/submissions/<id>/inline-status/
    behaviour so admins can correct status mistakes regardless of configured workflow.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    new_status = (request.POST.get("new_status") or "").strip()
    next_url = request.POST.get("next", "").strip()
    fallback = reverse("school_submissions", kwargs={"school_slug": school_slug})
    redirect_url = _safe_redirect_url(request, next_url, fallback)

    submission = get_object_or_404(Submission, id=submission_id, school=school)
    config_raw = getattr(load_school_config(school.slug), "raw", {}) or {}
    allowed_statuses, _ = get_effective_submission_status_choices(config_raw, school)

    if new_status not in allowed_statuses:
        messages.error(request, f"'{new_status}' is not a valid submission status.")
        return redirect(redirect_url)

    if new_status == submission.status:
        return redirect(redirect_url)

    old_status = submission.status
    submission.status = new_status
    system_statuses = {STATUS_ENROLLED, STATUS_WAITLISTED}
    extra = {"name": "inline_status_update", "from": old_status, "to": new_status}
    if old_status in system_statuses or new_status in system_statuses:
        extra["manual_enrollment_override"] = True
        if submission.program:
            extra["program_code"] = submission.program.code
        if submission.session:
            extra["session_code"] = str(submission.session.id)
    with transaction.atomic():
        submission.save(update_fields=["status"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={"status": {"from": old_status, "to": new_status}},
            extra=extra,
        )
    return redirect(redirect_url)


# ── School admin: submission detail ──────────────────────────────────────────

@login_required
@require_http_methods(["GET"])
def school_submission_detail_view(request, school_slug: str, submission_id: int):
    """
    Read-only submission detail page for school admins.
    GET /schools/<slug>/admin/submissions/<id>/

    Shows all form fields with labels (from YAML), status, contact info,
    any linked lead (via lead.converted_submission), and audit log history.
    Status workflow actions POST to the existing status-update endpoint with
    next= pointing back to this page.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    submission = get_object_or_404(Submission, id=submission_id, school=school)
    _log_page_view(request, school, "submission_detail",
                   submission_id=submission.id,
                   student=submission.student_display_name() or "")

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}

    # Select the right form config for this submission's form_key.
    # Multi-step submissions (form_key='multi') get all steps merged into one view.
    forms = get_forms(config) if config else {}
    form_key = submission.form_key or "default"
    form_dict = _get_display_form_dict(forms, form_key)

    # build_yaml_sections populates value from submission.data for each field.
    # school= enables DB program injection (options + value normalization) for the
    # inline edit mode on this page.
    yaml_sections = build_yaml_sections(config, submission.data, form=form_dict, school=school, form_key=submission.form_key or "default") if config else []

    # Find a lead linked to this submission (reverse of lead.converted_submission).
    linked_lead = None
    if school.features.leads_enabled:
        linked_lead = Lead.objects.filter(converted_submission=submission, school=school).first()

    # Audit log for this submission (most recent first, capped to avoid large pages).
    audit_log = (
        AdminAuditLog.objects
        .filter(model_label="core.submission", object_id=str(submission.pk))
        .select_related("actor")
        .order_by("-created_at")[:50]
    )

    from core.services.playdates import get_playdate_config, playdate_context
    playdate_config = get_playdate_config(config_raw)
    playdate = playdate_context(playdate_config, submission) if playdate_config else None
    sched_fields = _extract_sched_fields_from_submission(submission)
    if playdate:
        sched_fields = [{"label": "Date & time", "value": playdate["label"]}] if playdate["label"] else []

    status = submission.status or STATUS_NEW
    yaml_status_choices, _ = get_submission_status_choices(config_raw)
    status_choices, _ = get_effective_submission_status_choices(config_raw, school)
    # status_is_system only fires for truly unknown values — Enrolled/Waitlisted are
    # always in effective_choices for DB-program schools, so this is a fallback only.
    status_is_system = bool(status) and status not in status_choices

    # AI summary (Growth feature flag).
    ai_summary_enabled = school.features.ai_summary_enabled
    ai_summary_text = ""
    if ai_summary_enabled and isinstance(submission.ai_summary, dict):
        ai_summary_text = submission.ai_summary.get("summary", "")

    # Attached files for this submission.
    submission_files = list(submission.files.all().order_by("created_at"))

    # Follow-up overdue indicator.
    is_followup_overdue = bool(
        submission.next_follow_up_at and submission.next_follow_up_at < timezone.now()
    )

    # Program/class for the snapshot card.
    program_display = submission.program_display_name(fixed_label=fixed_program_label(config))

    submissions_url = reverse("school_submissions", kwargs={"school_slug": school_slug})
    detail_url = request.path

    # Prev/Next navigation — adjacent submissions by school_submission_number (or id fallback).
    def _sub_url(sub):
        return reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": sub.id})

    if submission.school_submission_number:
        prev_sub = Submission.objects.filter(
            school=school,
            school_submission_number=submission.school_submission_number - 1,
        ).first()
        next_sub = Submission.objects.filter(
            school=school,
            school_submission_number=submission.school_submission_number + 1,
        ).first()
    else:
        prev_sub = Submission.objects.filter(school=school, id__lt=submission.id).order_by("-id").first()
        next_sub = Submission.objects.filter(school=school, id__gt=submission.id).order_by("id").first()

    # Family portal
    family_portal_enabled = school.features.family_portal_enabled
    family_status_url = ""
    if family_portal_enabled:
        from core.services.url_builder import request_reverse
        family_status_url = request_reverse(request, "family_status", kwargs={"school_slug": school_slug, "token": submission.status_token})

    # Email templates for the compose form
    import json as _json
    from core.models import SchoolCustomToken, SchoolEmailTemplate
    _templates = SchoolEmailTemplate.objects.filter(school=school, purpose="enrollment", is_active=True).order_by("name")
    email_templates_json = _json.dumps([
        {"id": t.pk, "name": t.name, "subject": t.subject, "body": t.body}
        for t in _templates
    ])
    # Resolved token values for client-side substitution
    _full_name  = submission.student_display_name() or ""
    _first_name = _full_name.split()[0] if _full_name else ""
    template_vars_json = _json.dumps({
        "full_name":   _full_name,
        "first_name":  _first_name,
        "email":       _extract_contact_field(submission.data, _PARENT_EMAIL_KEYS),
        "program":     program_display,
        "status":      submission.status or "",
        "school_name": school.display_name or "",
    })

    from scheduling.admissions import family_context as booking_family_context
    from scheduling.enrollment_links import related_trials
    ctx = _school_admin_base_context(request, school, "submissions")
    if school.features.student_tags_enabled:
        from core.forms_tags import SubmissionTagsForm
        selected_tags = list(submission.tags.filter(school=school))
        ctx.update({
            "student_tags_enabled": True,
            "student_tags": selected_tags,
            "student_tags_form": SubmissionTagsForm(school=school, submission=submission, selected=selected_tags),
        })
    ctx.update({
        "submission": submission,
        "yaml_sections": yaml_sections,
        "linked_lead": linked_lead,
        "booking_admissions": booking_family_context(submission),
        "related_trials": related_trials(request, submission),
        "audit_log": audit_log,
        "status_choices": status_choices,
        "yaml_status_choices": yaml_status_choices,
        "status_is_system": status_is_system,
        "status_css": get_submission_status_css(status),
        "parent_email": _extract_contact_field(submission.data, _PARENT_EMAIL_KEYS),
        "parent_phone": _extract_contact_field(submission.data, _PARENT_PHONE_KEYS),
        "submissions_url": submissions_url,
        "detail_url": detail_url,
        "email_enabled": school.features.email_notifications_enabled,
        "can_send_confirmation": school.allows_email() and bool(manual_confirmation_config(config_raw)),
        "ai_summary_enabled": ai_summary_enabled,
        "ai_summary_text": ai_summary_text,
        "submission_files": submission_files,
        "is_followup_overdue": is_followup_overdue,
        "program_display": program_display,
        "is_multi_form": len(forms) > 1,
        "prev_url": _sub_url(prev_sub) if prev_sub else None,
        "next_url": _sub_url(next_sub) if next_sub else None,
        "prev_label": f"Prev #{prev_sub.school_submission_number}" if prev_sub and prev_sub.school_submission_number else ("Prev" if prev_sub else None),
        "next_label": f"Next #{next_sub.school_submission_number}" if next_sub and next_sub.school_submission_number else ("Next" if next_sub else None),
        "family_portal_enabled": family_portal_enabled,
        "family_status_url": family_status_url,
        "email_templates_json": email_templates_json,
        "template_vars_json": template_vars_json,
        "schedule_change_requested": submission.schedule_change_requested,
        "schedule_change_requested_at": submission.schedule_change_requested_at,
        "sched_fields": sched_fields,
        "playdate": playdate,
    })
    return render(request, "school_admin/submission_detail.html", ctx)


@login_required
@require_http_methods(["POST"])
def school_submission_bulk_tags_view(request, school_slug: str):
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    if not school.features.student_tags_enabled:
        raise Http404
    form = StudentTagSelectionForm(request.POST, school=school)
    try:
        if not form.is_valid():
            raise _ValidationError("Choose tags from this school only.")
        changed = bulk_update_submission_tags(
            request=request, school=school,
            submission_ids=request.POST.getlist("submission_ids"),
            selected=form.cleaned_data["tags"], operation=request.POST.get("operation"),
        )
    except _ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    messages.success(request, f"Tags updated on {changed} submission{'s' if changed != 1 else ''}.")
    return JsonResponse({"saved": True, "updated": changed})


@login_required
@require_http_methods(["POST"])
def school_submission_tags_view(request, school_slug: str, submission_id: int):
    from core.forms_tags import SubmissionTagsForm
    from core.services.student_tags import update_submission_tags

    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    if not school.features.student_tags_enabled:
        raise Http404
    submission = get_object_or_404(Submission, school=school, pk=submission_id)
    error = None
    try:
        if request.POST.get("action") == "remove":
            tag_id = request.POST.get("tag_id", "")
            if not tag_id.isascii() or not tag_id.isdigit() or len(tag_id) > 18:
                raise Http404
            tag = get_object_or_404(StudentTag, school=school, pk=tag_id)
            update_submission_tags(request=request, submission=submission, remove_id=tag.pk)
        else:
            form = SubmissionTagsForm(request.POST, school=school, submission=submission)
            if not form.is_valid():
                error = " ".join(message for errors in form.errors.values() for message in errors)
            else:
                update_submission_tags(
                    request=request, submission=submission,
                    selected=form.cleaned_data["tags"], expected=form.cleaned_data["version"],
                    new_name=form.cleaned_data["new_name"],
                )
    except _ValidationError as exc:
        error = " ".join(exc.messages)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"error": error} if error else {"saved": True}, status=400 if error else 200)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, "Tags saved.")
    return redirect("school_submission_detail", school_slug=school_slug, submission_id=submission.pk)


@login_required
@require_http_methods(["POST"])
def school_submission_update_view(request, school_slug: str, submission_id: int):
    """
    Update a submission's internal notes.
    POST /schools/<slug>/admin/submissions/<id>/update/

    Accepts:
      internal_notes — free-text string (blank clears the field)
      next           — redirect target after save (validated via _safe_redirect_url)
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(
        request, next_url,
        reverse("school_submissions", kwargs={"school_slug": school_slug}),
    )

    new_note = request.POST.get("new_note", "").strip()
    if new_note:
        ts = timezone.localtime(timezone.now()).strftime("%-m/%-d/%Y %-I:%M %p")
        notes_to_save = f"[{ts}] {new_note}"
        if submission.internal_notes:
            notes_to_save = f"[{ts}] {new_note}\n\n{submission.internal_notes}"
    else:
        notes_to_save = submission.internal_notes or ""

    if notes_to_save == (submission.internal_notes or ""):
        messages.info(request, "No changes made.")
        return redirect(redirect_url)

    submission.internal_notes = notes_to_save
    with transaction.atomic():
        submission.save(update_fields=["internal_notes", "updated_at"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "submission_update", "fields": ["internal_notes"]},
        )

    messages.success(request, "Submission updated successfully.")
    return redirect(redirect_url)


def _staff_application_forms(config):
    # Staff can enter individual forms, but cannot supply public file uploads.
    return {
        key: meta for key, meta in get_forms(config).items()
        if isinstance(meta, dict) and valid_form_structure(meta.get("form") or {})
        and has_application_fields(_strip_file_fields(meta.get("form") or {}))
    }


@login_required
@require_http_methods(["GET", "POST"])
def school_submission_create_view(request, school_slug: str):
    """
    Create a new submission manually (admin).
    GET  /schools/<slug>/admin/submissions/new/  → render submission_form.html
    POST /schools/<slug>/admin/submissions/new/  → validate → create → redirect to detail
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    if not direct_application_allowed(school):
        messages.error(request, "Start this application from its lead after admissions approval.")
        return redirect("school_leads", school_slug=school_slug)

    config = _safe_load_school_config(school_slug)
    available_forms = _staff_application_forms(config)

    requested_key = (request.GET.get("form_key") or request.POST.get("_form_key") or "").strip()
    if not available_forms or (requested_key and requested_key not in available_forms):
        raise Http404("Application form unavailable.")
    form_key = requested_key or next(iter(available_forms))
    raw_form_cfg = available_forms[form_key]["form"]
    form_cfg = _strip_file_fields(raw_form_cfg)

    submissions_url = reverse("school_submissions", kwargs={"school_slug": school_slug})
    is_multi = len(available_forms) > 1
    enrollment_booking = getattr(request, "lesson_enrollment_booking", None)
    booking_context = {"enrollment_booking": enrollment_booking}

    if request.method == "GET":
        yaml_sections = build_yaml_sections(config, existing_data={}, form=raw_form_cfg, school=school, form_key=form_key)
        for section in yaml_sections:
            for field in section.get("fields", []):
                field["error"] = ""
        ctx = _school_admin_base_context(request, school, "submissions")
        ctx.update(booking_context)
        ctx.update({
            "form_heading": "New Submission",
            "form_action": request.path,
            "cancel_url": submissions_url,
            "yaml_sections": yaml_sections,
            "available_forms": available_forms,
            "form_key": form_key,
            "is_multi": is_multi,
            "show_notes": False,
            "has_file_fields": False,
        })
        return render(request, "school_admin/submission_form.html", ctx)

    # POST
    cleaned, errors = validate_submission(form_cfg, request.POST, files_data={})
    if enrollment_booking:
        from scheduling.enrollment_links import VerificationForm
        verification = VerificationForm({"verified": request.POST.get("_booking_identity_verified", "")})
        if not verification.is_valid():
            errors["_booking_identity_verified"] = "Verify the student before creating this application."
            booking_context["booking_identity_error"] = errors["_booking_identity_verified"]
        else:
            booking_context["booking_identity_verified"] = True

    if errors:
        post_values = _plain_post_values(request.POST, raw_form_cfg)
        yaml_sections = build_yaml_sections(config, existing_data=post_values, form=raw_form_cfg, school=school, form_key=form_key)
        for section in yaml_sections:
            for field in section.get("fields", []):
                field["error"] = errors.get(field.get("key", ""), "")
        ctx = _school_admin_base_context(request, school, "submissions")
        ctx.update(booking_context)
        ctx.update({
            "form_heading": "New Submission",
            "form_action": request.path,
            "cancel_url": submissions_url,
            "yaml_sections": yaml_sections,
            "available_forms": available_forms,
            "form_key": form_key,
            "is_multi": is_multi,
            "show_notes": False,
            "has_file_fields": False,
        })
        return render(request, "school_admin/submission_form.html", ctx)

    with transaction.atomic():
        submission = Submission.objects.create(
            school=school,
            form_key=form_key,
            data=cleaned,
        )
        if enrollment_booking:
            from scheduling.enrollment_links import attach
            attach(request, request.lesson_enrollment_profile, enrollment_booking, submission)
        log_admin_audit(
            request=request,
            action="add",
            obj=submission,
            changes={},
            extra={"name": "submission_created", "form_key": form_key},
        )

    place_new_submission(submission, config_raw=getattr(config, "raw", None))

    messages.success(request, "Submission created successfully.")
    return redirect(reverse(
        "school_submission_detail",
        kwargs={"school_slug": school_slug, "submission_id": submission.id},
    ))


@login_required
@require_http_methods(["GET", "POST"])
def school_submission_edit_view(request, school_slug: str, submission_id: int):
    """
    Edit an existing submission's form data and internal notes.
    GET  /schools/<slug>/admin/submissions/<id>/edit/  → render submission_form.html (pre-filled)
    POST /schools/<slug>/admin/submissions/<id>/edit/  → validate → merge → save → redirect to detail
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}
    available_forms = get_forms(config) if config else {}

    form_key = submission.form_key or "default"
    raw_form_cfg = _get_display_form_dict(available_forms, form_key)
    form_cfg = _strip_file_fields(raw_form_cfg)

    # Check whether the original form config has any file fields (for template notice).
    original_sections = (raw_form_cfg.get("sections") or [])
    has_file_fields = any(
        f.get("type") == "file"
        for section in original_sections
        for f in (section.get("fields") or [])
    )

    detail_url = reverse(
        "school_submission_detail",
        kwargs={"school_slug": school_slug, "submission_id": submission_id},
    )

    if request.method == "GET":
        yaml_sections = build_yaml_sections(config, existing_data=submission.data, form=raw_form_cfg, school=school, form_key=form_key)
        for section in yaml_sections:
            for field in section.get("fields", []):
                field["error"] = ""
        ctx = _school_admin_base_context(request, school, "submissions")
        ctx.update({
            "form_heading": "Edit Submission",
            "form_action": request.path,
            "cancel_url": detail_url,
            "yaml_sections": yaml_sections,
            "available_forms": available_forms,
            "form_key": form_key,
            "is_multi": False,
            "show_notes": True,
            "notes_value": submission.internal_notes or "",
            "has_file_fields": has_file_fields,
        })
        return render(request, "school_admin/submission_form.html", ctx)

    # POST
    cleaned, errors = validate_submission(form_cfg, request.POST, files_data={})
    field_key = school.program_field_key
    destination = cohort = None
    if field_key and field_key in cleaned:
        old = get_program_value(submission.data, field_key)
        new = get_program_value(cleaned, field_key)
        if old.removeprefix("program:") == new.removeprefix("program:"):
            # Do not rewrite a legacy code or detach an archived program on a notes edit.
            cleaned.pop(field_key)
        elif new:
            key = catalog_form_key(school, form_key, config_raw)
            # Allow staff to finish a move if intake closed while the edit form was open.
            destination, cohort = resolve_submission_program_and_session(
                school, cleaned, strict=False, form_key=key,
            )
            if not destination or destination.is_deleted or (
                not cohort and destination.sessions.filter(is_deleted=False).exists()
            ):
                errors[field_key] = "Choose a valid program or session."

    if errors:
        post_values = _plain_post_values(request.POST, raw_form_cfg)
        yaml_sections = build_yaml_sections(config, existing_data=post_values, form=raw_form_cfg, school=school, form_key=form_key)
        for section in yaml_sections:
            for field in section.get("fields", []):
                field["error"] = errors.get(field.get("key", ""), "")
        ctx = _school_admin_base_context(request, school, "submissions")
        ctx.update({
            "form_heading": "Edit Submission",
            "form_action": request.path,
            "cancel_url": detail_url,
            "yaml_sections": yaml_sections,
            "available_forms": available_forms,
            "form_key": form_key,
            "is_multi": False,
            "show_notes": True,
            "notes_value": request.POST.get("internal_notes", ""),
            "has_file_fields": has_file_fields,
        })
        return render(request, "school_admin/submission_form.html", ctx)

    # No-op detection.
    changed_fields = [k for k, v in cleaned.items() if submission.data.get(k) != v]
    new_notes = request.POST.get("internal_notes", "")
    if (submission.internal_notes or "") != new_notes:
        changed_fields.append("internal_notes")

    if not changed_fields:
        messages.info(request, "No changes made.")
        return redirect(detail_url)

    # Capacity conflict check — only for edits that change the program field.
    # If the destination program is at capacity, re-render with a confirmation banner
    # unless the admin has already acknowledged by sending capacity_override=1.
    capacity_override = request.POST.get("capacity_override") == "1"
    capacity_override_info = None

    cap_summary = get_capacity_summary(school, config_raw)
    if cap_summary:
        field_key = get_program_field_key(config_raw, school)
        new_program = get_program_value(cleaned, field_key)
        old_program = get_program_value(submission.data, field_key)
        if school.program_field_key:
            new_program = new_program.removeprefix("program:")
            old_program = old_program.removeprefix("program:")
        if new_program and new_program != old_program and cap_summary.get(new_program, {}).get("at_capacity"):
            stats = cap_summary[new_program]
            if not capacity_override:
                post_values = _plain_post_values(request.POST, raw_form_cfg)
                yaml_sections = build_yaml_sections(config, existing_data=post_values, form=raw_form_cfg, school=school, form_key=form_key)
                for section in yaml_sections:
                    for field in section.get("fields", []):
                        field["error"] = ""
                ctx = _school_admin_base_context(request, school, "submissions")
                ctx.update({
                    "form_heading": "Edit Submission",
                    "form_action": request.path,
                    "cancel_url": detail_url,
                    "yaml_sections": yaml_sections,
                    "available_forms": available_forms,
                    "form_key": form_key,
                    "is_multi": False,
                    "show_notes": True,
                    "notes_value": request.POST.get("internal_notes", ""),
                    "has_file_fields": has_file_fields,
                    "capacity_override_pending": True,
                    "capacity_conflict_program": stats["name"] if school.program_field_key else new_program,
                    "capacity_conflict_current": stats["current"],
                    "capacity_conflict_max": stats["max"],
                })
                return render(request, "school_admin/submission_form.html", ctx)
            # Admin confirmed — capture stats for audit (pre-save counts)
            capacity_override_info = {
                "program": new_program,
                "current": stats["current"],
                "max": stats["max"],
            }

    # File fields stripped from validation — their keys absent from cleaned.
    # Merge preserves all existing file-related data from submission.data.
    new_data = {**submission.data, **cleaned}
    submission.data = new_data
    submission.internal_notes = new_notes
    extra = {"name": "submission_update", "fields": changed_fields}
    if capacity_override_info:
        extra["capacity_override"] = capacity_override_info
    with transaction.atomic():
        fields = ["data", "internal_notes", "updated_at"]
        if school.program_field_key and school.program_field_key in changed_fields:
            submission.program, submission.session = destination, cohort
            fields.extend(["program", "session"])
        submission.save(update_fields=fields)
        log_admin_audit(
            request=request,
            action="change",
            obj=submission,
            changes={},
            extra=extra,
        )

    messages.success(request, "Submission updated successfully.")
    return redirect(detail_url)


# ── School admin: mark-contacted + follow-up quick actions (submissions) ──────

@login_required
@require_http_methods(["POST"])
def school_submission_mark_contacted_view(request, school_slug: str, submission_id: int):
    """
    Mark a submission as contacted and schedule a 2-day follow-up.
    POST /schools/<slug>/admin/submissions/<id>/mark-contacted/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(
        request, next_url,
        reverse("school_submissions", kwargs={"school_slug": school_slug}),
    )

    now = timezone.now()
    if (submission.last_contacted_at is not None
            and (now - submission.last_contacted_at).total_seconds() < 30):
        messages.success(request, "Submission marked as contacted.")
        return redirect(redirect_url)

    _follow_up_days = school.default_follow_up_days or 2
    submission.last_contacted_at = now
    submission.next_follow_up_at = now + timedelta(days=_follow_up_days)
    update_fields = ["last_contacted_at", "next_follow_up_at", "updated_at"]

    # Advance status to the school's "Contacted" status if one exists and the
    # submission isn't already there or in a terminal state.
    _config_raw = getattr(_safe_load_school_config(school_slug), "raw", {}) or {}
    _allowed, _ = get_submission_status_choices(_config_raw)
    _contacted_status = next((s for s in _allowed if s.lower() == "contacted"), None)
    if _contacted_status:
        _terminal = {s for s in _allowed if s.lower() in {"enrolled", "closed", "archived"}}
        if submission.status != _contacted_status and submission.status not in _terminal:
            submission.status = _contacted_status
            update_fields.append("status")

    with transaction.atomic():
        submission.save(update_fields=update_fields)
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "mark_contacted", "follow_up_date": submission.next_follow_up_at.date().isoformat(), "status_changed": "status" in update_fields},
        )

    messages.success(request, "Submission marked as contacted.")
    return redirect(redirect_url)


@login_required
@require_http_methods(["POST"])
def school_submission_follow_up_set_view(request, school_slug: str, submission_id: int):
    """
    Set follow-up date for a submission.
    POST /schools/<slug>/admin/submissions/<id>/follow-up/

    Accepts:
      next_follow_up_at — date string YYYY-MM-DD, or blank to clear
      follow_up_delta   — int days from today (takes priority)
      next              — redirect target
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(
        request, next_url,
        reverse("school_submissions", kwargs={"school_slug": school_slug}),
    )

    follow_up_delta_raw = request.POST.get("follow_up_delta", "").strip()
    follow_up_date_raw = request.POST.get("next_follow_up_at", "").strip()

    new_follow_up = None
    if follow_up_delta_raw:
        try:
            delta = int(follow_up_delta_raw)
            target_date = timezone.now().date() + timedelta(days=delta)
            new_follow_up = timezone.make_aware(
                datetime(target_date.year, target_date.month, target_date.day)
            )
        except (ValueError, TypeError):
            messages.error(request, "Invalid follow-up offset.")
            return redirect(redirect_url)
    elif follow_up_date_raw:
        try:
            parsed = date.fromisoformat(follow_up_date_raw)
            new_follow_up = timezone.make_aware(
                datetime(parsed.year, parsed.month, parsed.day)
            )
        except ValueError:
            messages.error(request, "Invalid follow-up date. Use YYYY-MM-DD format.")
            return redirect(redirect_url)
    elif "next_follow_up_at" not in request.POST:
        messages.error(request, "No follow-up date provided.")
        return redirect(redirect_url)

    submission.next_follow_up_at = new_follow_up
    with transaction.atomic():
        submission.save(update_fields=["next_follow_up_at", "updated_at"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "follow_up_set", "date": new_follow_up.date().isoformat() if new_follow_up else None},
        )

    messages.success(request, "Follow-up date set." if new_follow_up else "Follow-up date cleared.")
    return redirect(redirect_url)


# ── School admin: bulk follow-up actions (submissions) ───────────────────────

@login_required
@require_http_methods(["POST"])
def school_submission_bulk_mark_contacted_view(request, school_slug: str):
    """
    Bulk mark submissions as contacted with 2-day follow-up scheduling.
    POST /schools/<slug>/admin/submissions/bulk-mark-contacted/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    next_url = request.POST.get("next", "").strip()
    raw_ids = request.POST.getlist("submission_ids")
    fallback = reverse("school_submissions", kwargs={"school_slug": school_slug})
    redirect_url = _safe_redirect_url(request, next_url, fallback)

    ids = []
    for sid in raw_ids:
        try:
            ids.append(int(sid))
        except (ValueError, TypeError):
            pass

    if not ids:
        messages.error(request, "No submissions selected.")
        return redirect(redirect_url)

    submissions = list(Submission.objects.filter(id__in=ids, school=school))
    if not submissions:
        messages.error(request, "No matching submissions found.")
        return redirect(redirect_url)

    _config_raw = getattr(_safe_load_school_config(school_slug), "raw", {}) or {}
    _allowed, _ = get_submission_status_choices(_config_raw)
    _contacted_status = next((s for s in _allowed if s.lower() == "contacted"), None)
    _terminal = {s for s in _allowed if s.lower() in {"enrolled", "closed", "archived"}}

    now = timezone.now()
    _follow_up_days = school.default_follow_up_days or 2
    updated = 0
    with transaction.atomic():
        for submission in submissions:
            submission.last_contacted_at = now
            submission.next_follow_up_at = now + timedelta(days=_follow_up_days)
            _fields = ["last_contacted_at", "next_follow_up_at", "updated_at"]
            if (_contacted_status
                    and submission.status != _contacted_status
                    and submission.status not in _terminal):
                submission.status = _contacted_status
                _fields.append("status")
            submission.save(update_fields=_fields)
            log_admin_audit(
                request=request,
                action="action",
                obj=submission,
                changes={},
                extra={"name": "bulk_mark_contacted", "follow_up_date": submission.next_follow_up_at.date().isoformat(), "status_changed": "status" in _fields},
            )
            updated += 1

    messages.success(request, f"{updated} submission{'s' if updated != 1 else ''} marked as contacted.")
    return redirect(redirect_url)


@login_required
@require_http_methods(["POST"])
def school_submission_bulk_follow_up_view(request, school_slug: str):
    """
    Bulk set follow-up date for submissions.
    POST /schools/<slug>/admin/submissions/bulk-follow-up/

    Accepts: submission_ids (repeated), follow_up_date (YYYY-MM-DD), next.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    next_url = request.POST.get("next", "").strip()
    raw_ids = request.POST.getlist("submission_ids")
    follow_up_date_raw = request.POST.get("follow_up_date", "").strip()
    fallback = reverse("school_submissions", kwargs={"school_slug": school_slug})
    redirect_url = _safe_redirect_url(request, next_url, fallback)

    ids = []
    for sid in raw_ids:
        try:
            ids.append(int(sid))
        except (ValueError, TypeError):
            pass

    if not ids:
        messages.error(request, "No submissions selected.")
        return redirect(redirect_url)

    if not follow_up_date_raw:
        messages.error(request, "No follow-up date provided.")
        return redirect(redirect_url)

    try:
        parsed = date.fromisoformat(follow_up_date_raw)
        follow_up_dt = timezone.make_aware(datetime(parsed.year, parsed.month, parsed.day))
    except ValueError:
        messages.error(request, "Invalid follow-up date. Use YYYY-MM-DD format.")
        return redirect(redirect_url)

    submissions = list(Submission.objects.filter(id__in=ids, school=school))
    if not submissions:
        messages.error(request, "No matching submissions found.")
        return redirect(redirect_url)

    updated = 0
    with transaction.atomic():
        for submission in submissions:
            submission.next_follow_up_at = follow_up_dt
            submission.save(update_fields=["next_follow_up_at", "updated_at"])
            log_admin_audit(
                request=request,
                action="action",
                obj=submission,
                changes={},
                extra={"name": "bulk_follow_up_set", "date": follow_up_dt.date().isoformat()},
            )
            updated += 1

    messages.success(request, f"Follow-up date set for {updated} submission{'s' if updated != 1 else ''}.")
    return redirect(redirect_url)


@login_required
@require_http_methods(["POST"])
def school_submission_bulk_download_view(request, school_slug: str):
    """
    Bulk download attached files for selected submissions as a ZIP.
    POST /schools/<slug>/admin/submissions/bulk-download/

    Accepts: submission_ids (repeated), next.
    Streams a ZIP containing all SubmissionFile rows for selected submissions.
    Submissions with no files are silently skipped.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    fallback = reverse("school_submissions", kwargs={"school_slug": school_slug})
    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(request, next_url, fallback)

    raw_ids = request.POST.getlist("submission_ids")
    ids = []
    for sid in raw_ids:
        try:
            ids.append(int(sid))
        except (ValueError, TypeError):
            pass

    if not ids:
        messages.error(request, "No submissions selected.")
        return redirect(redirect_url)

    # Enforce school scope — only files belonging to this school's submissions.
    files = list(
        SubmissionFile.objects
        .filter(submission__school=school, submission_id__in=ids)
        .select_related("submission")
        .order_by("submission_id", "id")
    )

    if not files:
        messages.error(request, "None of the selected submissions have attachments.")
        return redirect(redirect_url)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for sf in files:
            num = sf.submission.school_submission_number or sf.submission_id
            filename = sf.original_name or (sf.field_key + ".bin")
            arc_name = f"submission-{num}/{filename}"
            # Guard against duplicate names in the same submission folder.
            existing = {info.filename for info in zf.infolist()}
            base, ext = (arc_name.rsplit(".", 1) + [""])[:2] if "." in arc_name else (arc_name, "")
            counter = 1
            candidate = arc_name
            while candidate in existing:
                candidate = f"{base}_{counter}.{ext}" if ext else f"{base}_{counter}"
                counter += 1
            try:
                zf.writestr(candidate, sf.file.read())
            except Exception:
                pass  # skip unreadable files silently

    buf.seek(0)
    resp = HttpResponse(buf.read(), content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{school.slug}-attachments.zip"'
    return resp


_BULK_PRINT_LIMIT = 20


@login_required
@require_http_methods(["POST"])
def school_submission_bulk_print_view(request, school_slug: str):
    """
    Render a printable page for selected submissions, then auto-trigger window.print().
    POST /schools/<slug>/admin/submissions/bulk-print/

    Accepts: submission_ids (repeated).
    Returns an HTML page (no Django admin nav) that calls window.print() on load.
    Limit: 20 submissions max.
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    raw_ids = request.POST.getlist("submission_ids")
    ids = []
    for sid in raw_ids:
        try:
            ids.append(int(sid))
        except (ValueError, TypeError):
            pass

    if not ids:
        messages.error(request, "No submissions selected.")
        return redirect(reverse("school_submissions", kwargs={"school_slug": school_slug}))

    if len(ids) > _BULK_PRINT_LIMIT:
        messages.error(
            request,
            f"Please select 20 or fewer submissions to print. You selected {len(ids)}.",
        )
        return redirect(reverse("school_submissions", kwargs={"school_slug": school_slug}))

    submissions = list(
        Submission.objects
        .filter(id__in=ids, school=school)
        .select_related("program")
        .prefetch_related("files")
        .order_by("school_submission_number")
    )

    if not submissions:
        messages.error(request, "No matching submissions found.")
        return redirect(reverse("school_submissions", kwargs={"school_slug": school_slug}))

    config = _safe_load_school_config(school_slug)
    config_raw = getattr(config, "raw", {}) or {}
    forms = get_forms(config) if config else {}

    fixed_label = fixed_program_label(config)
    rows = []
    for submission in submissions:
        form_key = submission.form_key or "default"
        form_entry = forms.get(form_key) or forms.get("default") or {}
        form_dict = form_entry.get("form", {}) if isinstance(form_entry, dict) else {}
        yaml_sections = build_yaml_sections(config, submission.data, form=form_dict) if config else []
        rows.append({
            "submission": submission,
            "yaml_sections": yaml_sections,
            "parent_email": _extract_contact_field(submission.data, _PARENT_EMAIL_KEYS),
            "parent_phone": _extract_contact_field(submission.data, _PARENT_PHONE_KEYS),
            "program_display": submission.program_display_name(fixed_label=fixed_label),
            "files": list(submission.files.all()),
        })

    ctx = {
        "school": school,
        "rows": rows,
        "printed_at": timezone.localtime(timezone.now()),
    }
    return render(request, "school_admin/submission_bulk_print.html", ctx)


# ---------------------------------------------------------------------------
# Phase 12: admin communication actions (submissions)
# ---------------------------------------------------------------------------

@login_required
@require_http_methods(["POST"])
def school_submission_send_message_view(request, school_slug: str, submission_id: int):
    """
    Send a one-off admin-composed message to a submission contact email.
    POST /schools/<slug>/admin/submissions/<id>/send-message/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(
        request, next_url,
        reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": submission_id}),
    )

    if not school.features.email_notifications_enabled:
        messages.error(request, "Email is not enabled for this school.")
        return redirect(redirect_url)

    post_to = request.POST.get("to_email", "").strip()
    to_email = post_to if (post_to and "@" in post_to) else _extract_contact_field(submission.data, _PARENT_EMAIL_KEYS).strip()
    if not to_email or "@" not in to_email:
        messages.error(request, "No valid email address found in this submission.")
        return redirect(redirect_url)

    message = request.POST.get("message", "").strip()
    if not message:
        messages.error(request, "Message cannot be empty.")
        return redirect(redirect_url)

    is_html = request.POST.get("message_is_html") == "1"

    config = _safe_load_school_config(school_slug)
    subject = request.POST.get("subject", "").strip() or f"Message from {school.display_name}"
    from_email = _resolve_from_email(getattr(config, "raw", {}))

    sent = send_admin_message(
        staff_request=request,
        to_email=to_email,
        subject=subject,
        message=message,
        school_name=school.display_name,
        from_email=from_email,
        is_html=is_html,
        school=school,
    )

    if sent:
        messages.success(request, f"Message sent to {to_email}.")
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={
                "name": "manual_message_sent",
                "to": to_email,
                "subject": subject,
                "body": message[:500] + ("…" if len(message) > 500 else ""),
            },
        )
    else:
        messages.error(request, "Message could not be sent. Please try again.")

    return redirect(redirect_url)


@login_required
@require_http_methods(["POST"])
def school_submission_resend_confirmation_view(request, school_slug: str, submission_id: int):
    """
    Send the configured applicant confirmation for a submission, including a first manual send.
    POST /schools/<slug>/admin/submissions/<id>/resend-confirmation/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(
        request, next_url,
        reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": submission_id}),
    )

    if not school.features.email_notifications_enabled:
        messages.error(request, "Email is not enabled for this school.")
        return redirect(redirect_url)

    config = _safe_load_school_config(school_slug)

    status_url = ""
    if school.features.family_portal_enabled:
        from core.services.url_builder import request_reverse
        status_url = request_reverse(request, "family_status", kwargs={"school_slug": school_slug, "token": submission.status_token})

    sent = send_applicant_confirmation_email(
        staff_request=request,
        config_raw=getattr(config, "raw", {}),
        school_name=school.display_name,
        submission_public_id=submission.public_id,
        student_name=submission.student_display_name() or "",
        submission_data=submission.data or {},
        status_url=status_url,
        school=school,
    )

    if sent:
        messages.success(request, "Confirmation email sent.")
        _resend_to = _extract_contact_field(submission.data, _PARENT_EMAIL_KEYS).strip()
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "resend_confirmation", "to": _resend_to},
        )
    else:
        messages.error(request, "Could not send confirmation. Check email configuration.")

    return redirect(redirect_url)


@login_required
@staff_member_required
@require_http_methods(["POST"])
def school_submission_generate_summary_view(request, school_slug: str, submission_id: int):
    """
    Generate (or regenerate) the AI summary for a submission.
    POST /schools/<slug>/admin/submissions/<id>/generate-summary/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    detail_url = reverse(
        "school_submission_detail",
        kwargs={"school_slug": school_slug, "submission_id": submission_id},
    )

    if not school.features.ai_summary_enabled:
        messages.error(request, "AI summary is not available for this school's plan.")
        return redirect(detail_url)

    config = _safe_load_school_config(school_slug)
    form_cfg: dict = {}
    criteria: list = []
    school_name = school.display_name or school_slug

    if config:
        raw_cfg = getattr(config, "raw", {}) or {}
        ai_cfg = raw_cfg.get("ai_summary") or {}
        criteria = list(ai_cfg.get("criteria") or [])
        forms = get_forms(config)
        form_key = submission.form_key or "default"
        matched = forms.get(form_key) or forms.get("default") or (list(forms.values())[0] if forms else None)
        if matched:
            form_cfg = matched if isinstance(matched, dict) else getattr(matched, "raw", {}) or {}

    was_regeneration = bool(submission.ai_summary)
    result, error = generate_ai_summary(
        submission_data=submission.data or {},
        school_name=school_name,
        form_cfg=form_cfg,
        criteria=criteria,
    )

    if result is not None:
        submission.ai_summary = result
        submission.ai_summary_at = timezone.now()
        submission.save(update_fields=["ai_summary", "ai_summary_at"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "regenerate_ai_summary" if was_regeneration else "generate_ai_summary"},
        )
        messages.success(request, "AI summary generated.")
    else:
        logger.warning("AI summary generation failed for submission %s: %s", submission_id, error)
        messages.error(request, f"Could not generate summary. {error}")

    return redirect(detail_url)


# ---------------------------------------------------------------------------
# Family portal — public note from admin
# ---------------------------------------------------------------------------

@login_required
@require_http_methods(["POST"])
def school_submission_post_public_note_view(request, school_slug: str, submission_id: int):
    """
    Append a public-facing note that families can see on the status page.
    POST /schools/<slug>/admin/submissions/<id>/public-note/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    if not school.features.family_portal_enabled:
        raise Http404

    submission = get_object_or_404(Submission, id=submission_id, school=school)

    detail_url = reverse(
        "school_submission_detail",
        kwargs={"school_slug": school_slug, "submission_id": submission_id},
    )

    new_note = request.POST.get("public_note", "").strip()
    if not new_note:
        messages.info(request, "No note entered.")
        return redirect(detail_url)

    ts = timezone.localtime(timezone.now()).strftime("%-m/%-d/%Y %-I:%M %p")
    if submission.public_notes:
        submission.public_notes = f"[{ts}] {new_note}\n\n{submission.public_notes}"
    else:
        submission.public_notes = f"[{ts}] {new_note}"

    with transaction.atomic():
        submission.save(update_fields=["public_notes", "updated_at"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "post_public_note"},
        )

    messages.success(request, "Public note added.")
    return redirect(detail_url)


@login_required
@require_http_methods(["POST"])
def school_submission_resend_status_link_view(request, school_slug: str, submission_id: int):
    """
    Email the parent a link to their family status portal page.
    POST /schools/<slug>/admin/submissions/<id>/resend-status-link/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    next_url = request.POST.get("next", "").strip()
    redirect_url = _safe_redirect_url(
        request, next_url,
        reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": submission_id}),
    )

    if not school.features.family_portal_enabled:
        messages.error(request, "Family portal is not enabled for this school.")
        return redirect(redirect_url)

    if not school.features.email_notifications_enabled:
        messages.error(request, "Email is not enabled for this school.")
        return redirect(redirect_url)

    parent_email = _extract_contact_field(submission.data, _PARENT_EMAIL_KEYS).strip()
    if not parent_email:
        messages.error(request, "No parent email found on this submission.")
        return redirect(redirect_url)

    from core.services.url_builder import request_reverse
    status_url = request_reverse(request, "family_status", kwargs={"school_slug": school_slug, "token": submission.status_token})

    sent = send_status_link_email(
        staff_request=request,
        to_email=parent_email,
        status_url=status_url,
        school_name=school.display_name,
        school=school,
    )
    if sent:
        messages.success(request, f"Status link sent to {parent_email}.")
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "resend_status_link", "to": parent_email},
        )
    else:
        messages.error(request, "Failed to send email. Check email configuration.")

    return redirect(redirect_url)


@login_required
@require_http_methods(["POST"])
def school_submission_schedule_playdate_view(request, school_slug: str, submission_id: int):
    from core.services.playdates import get_playdate_config, save_playdate

    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, pk=submission_id, school=school)
    from scheduling.admissions import family_context as booking_family_context
    if booking_family_context(submission):
        messages.error(request, "Use the application's playdate booking page to reserve an available time.")
        return redirect("school_submission_detail", school_slug=school_slug, submission_id=submission.pk)
    config = _safe_load_school_config(school_slug)
    playdate_config = get_playdate_config(getattr(config, "raw", {}))
    if not playdate_config:
        raise Http404("Playdate scheduling is not enabled for this school.")
    result = save_playdate(
        request=request, school=school, submission_id=submission.pk,
        config=playdate_config, value=request.POST.get("playdate_slot", "").strip(),
    )
    if result == "invalid":
        messages.error(request, "Please choose one of the available weekday times.")
    elif result == "locked":
        messages.error(request, "This application is past playdate scheduling. Its date and status were not changed.")
    else:
        messages.success(request, "Playdate schedule saved." if result == "saved" else "Playdate schedule is unchanged.")
    return redirect(reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": submission_id}))


@login_required
@require_http_methods(["POST"])
def school_submission_acknowledge_schedule_change_view(request, school_slug: str, submission_id: int):
    """Admin acknowledges a family scheduling change request — clears the flag."""
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")
    submission = get_object_or_404(Submission, id=submission_id, school=school)

    if submission.schedule_change_requested:
        submission.schedule_change_requested = False
        submission.save(update_fields=["schedule_change_requested", "updated_at"])
        log_admin_audit(
            request=request,
            action="action",
            obj=submission,
            changes={},
            extra={"name": "acknowledge_schedule_change"},
        )
        messages.success(request, "Scheduling change request marked as acknowledged.")

    fallback = reverse(
        "school_submission_detail",
        kwargs={"school_slug": school_slug, "submission_id": submission_id},
    )
    next_url = request.POST.get("next") or fallback
    return redirect(_safe_redirect_url(request, next_url, fallback))
