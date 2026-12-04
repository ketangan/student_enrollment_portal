import copy
from core.forms_email import SchoolEmailSettingsForm, clear_delivery
import csv
import io
import json
import logging
import unicodedata
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, Exists, IntegerField, OuterRef, Q, Value, When
from django.http import Http404, HttpResponse, FileResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.contrib import messages
from django.conf import settings
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_http_methods
from django_ratelimit.decorators import ratelimit
from django_ratelimit.exceptions import Ratelimited
from django.core.validators import validate_email as _validate_email
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError as _ValidationError
from .team_forms import TeamEmailForm

from .models import (
    AdminAuditLog,
    AdminPreference,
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
    Submission,
    SubmissionFile,
)
from .services import feature_flags as ff
from .services.admin_themes import (
    ADMIN_THEMES,
    DEFAULT_THEME_KEY,
    get_themes_for_api,
)
from .services.config_loader import (
    apply_overrides,
    find_email_field_key,
    get_forms,
    get_program_options,
    load_school_config,
    PROGRAM_FIELD_KEYS,
)
from .services.form_utils import build_option_label_map
from .services.admin_submission_yaml import (
    build_yaml_sections,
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
    send_applicant_confirmation_email,
    send_resume_link_email,
    send_submission_notification_email,
    send_admin_message,
    _resolve_from_email,
)
from .services.lead_conversion import try_convert_lead
from .services.integrations import get_export_configs, normalize_csv_value, resolve_export_row
from .services.ai_summary import generate_ai_summary
from .services.school_permissions import require_school_role, get_school_membership

from .views_school_common import *  # noqa: F401,F403
from .views_school_common import (  # noqa: F401 — private names not exported by *
    _get_accessible_school_for_admin,
    _log_page_view,
    _safe_load_school_config,
    _school_admin_base_context,
    _TERMINAL_SUBMISSION_STATUSES,
    _submission_initials,
)


@login_required
def school_dashboard_view(request, school_slug: str):
    """
    Modern inbox-style dashboard for school admins.
    URL: /schools/<slug>/admin/
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    _log_page_view(request, school, "dashboard")

    from scheduling.school_workspace import school_dashboard_agenda
    agenda_context = school_dashboard_agenda(request, school)

    config = _safe_load_school_config(school_slug)
    label_map = build_option_label_map(config.form) if config else {}

    # select_related school+program avoids N+1 from program_display_name().
    all_submissions = Submission.objects.filter(school=school).select_related("school", "program")

    # Single aggregate query for all status counts (replaces 5 separate count() calls).
    counts = all_submissions.aggregate(
        total=Count("id"),
        new=Count("id", filter=Q(status=STATUS_NEW)),
        enrolled=Count("id", filter=Q(status=STATUS_ENROLLED)),
        declined=Count("id", filter=Q(status=STATUS_DECLINED)),
    )
    total_submissions = counts["total"]
    new_count = counts["new"]
    approved_count = counts["enrolled"]
    declined_count = counts["declined"]

    # Inbox: New-first then by most recent. Evaluate to list so it can be
    # sliced cheaply for the activity feed without re-running SQL.
    recent_qs = list(
        all_submissions.annotate(
            _priority=Case(
                When(status=STATUS_NEW, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        ).order_by("_priority", "-created_at")[:DASHBOARD_WORK_QUEUE_LIMIT]
    )

    def _dash_row(s):
        student = s.student_display_name() or ""
        program_label = (s.program_display_name(label_map=label_map) or "").strip() or "—"
        status = s.status or STATUS_NEW
        return {
            "id": s.id,
            "admin_url": reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": s.id}),
            "student": student,
            "initials": _submission_initials(student),
            "program": program_label,
            "status": status,
            "status_css": get_submission_status_css(status),
            "is_new": status == STATUS_NEW,
            "action_label": "Review" if status == STATUS_NEW else "Open",
            "action_primary": status == STATUS_NEW,
            "created_at": timezone.localtime(s.created_at),
        }

    inbox_submissions = []
    for s in recent_qs:
        student = s.student_display_name() or ""
        program_label = (s.program_display_name(label_map=label_map) or "").strip() or "—"
        status = s.status or STATUS_NEW
        inbox_submissions.append(
            {
                "id": s.id,
                "admin_url": reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": s.id}),
                "student": student,
                "initials": _submission_initials(student),
                "program": program_label,
                "status": status,
                "status_css": get_submission_status_css(status),
                "is_new": status == STATUS_NEW,
                "action_label": "Review" if status == STATUS_NEW else "Open",
                "action_primary": status == STATUS_NEW,
                "created_at": timezone.localtime(s.created_at),
            }
        )

    # Insights — last 30 days
    # TODO: Loads up to 500 full Submission objects for in-process aggregation.
    #       Acceptable for MVP volumes. If submission counts or dashboard traffic grow,
    #       replace with DB-level aggregation or denormalised counters to avoid
    #       pulling large result sets into memory.
    since_30 = timezone.now() - timedelta(days=30)
    insight_qs = list(all_submissions.filter(created_at__gte=since_30).order_by("-created_at")[:500])

    # Top schedule
    sched_label_map = label_map.get("preferred_time", {})
    sched_values = [
        (s.data or {}).get("preferred_time")
        for s in insight_qs
        if (s.data or {}).get("preferred_time")
    ]
    schedule_total = len(sched_values)
    sched_counts = Counter(sched_values)
    top_schedule = None
    if sched_counts:
        top_val, top_c = sched_counts.most_common(1)[0]
        top_schedule = {
            "label": sched_label_map.get(top_val, top_val),
            "count": top_c,
            "pct": round(top_c / schedule_total * 100.0) if schedule_total else 0,
            "total": schedule_total,
        }

    # Top program
    NONE_LABEL = "No program"
    prog_strings = []
    for s in insight_qs:
        p = (s.program_display_name(label_map=label_map) or "").strip()
        prog_strings.append(p if p else "(none)")
    prog_counts = Counter(prog_strings)
    top_program = None
    if prog_counts:
        top_val, top_c = prog_counts.most_common(1)[0]
        prog_total = len(prog_strings)
        top_program = {
            "label": NONE_LABEL if top_val == "(none)" else top_val,
            "count": top_c,
            "pct": round(top_c / prog_total * 100.0) if prog_total else 0,
            "total": prog_total,
        }

    # Top enrichment interest
    enrich_label_map = label_map.get("enrichment_interests", {})
    enrich_counter: Counter = Counter()
    for s in insight_qs:
        interests = (s.data or {}).get("enrichment_interests", [])
        if isinstance(interests, list):
            for v in interests:
                if v:
                    enrich_counter[v] += 1
    enrich_total = sum(enrich_counter.values())
    top_enrichment = None
    # Only show enrichment insight if the school's YAML config defines the field
    if enrich_label_map and enrich_counter:
        top_val, top_c = enrich_counter.most_common(1)[0]
        top_enrichment = {
            "label": enrich_label_map.get(top_val, top_val),
            "count": top_c,
            "pct": round(top_c / enrich_total * 100.0) if enrich_total else 0,
            "total": enrich_total,
        }

    # Activity feed — last 5 submissions
    recent_activity = []
    for s in recent_qs[:5]:
        student = s.student_display_name() or ""
        recent_activity.append(
            {
                "initials": _submission_initials(student),
                "student": student,
                "action": "New submission received",
                "created_at": timezone.localtime(s.created_at),
                "status": s.status or STATUS_NEW,
                "admin_url": reverse("school_submission_detail", kwargs={"school_slug": school_slug, "submission_id": s.id}),
            }
        )

    # Leads
    leads_enabled = school.features.leads_enabled

    # Needs Attention + Follow-ups Today — computed in 1-2 aggregate() calls,
    # not 4 separate .count() queries.
    _dashboard_now = timezone.now()
    _dashboard_today = _dashboard_now.date()
    _sub_agg = Submission.objects.filter(school=school).aggregate(
        needs_attention=Count(
            "id",
            filter=(
                Q(next_follow_up_at__lte=_dashboard_now)
                | Q(status=STATUS_NEW, created_at__lte=_dashboard_now - timedelta(hours=24))
            ),
        ),
        followups_today=Count(
            "id", filter=Q(next_follow_up_at__date=_dashboard_today)
        ),
    )
    if leads_enabled:
        _lead_agg = (
            Lead.objects.filter(school=school)
            .exclude(status__in=[LEAD_STATUS_ENROLLED, LEAD_STATUS_LOST])
            .aggregate(
                needs_attention=Count(
                    "id",
                    filter=(
                        Q(next_follow_up_at__lte=_dashboard_now)
                        | Q(
                            status=LEAD_STATUS_NEW,
                            created_at__lte=_dashboard_now - timedelta(hours=24),
                        )
                    ),
                ),
                followups_today=Count(
                    "id", filter=Q(next_follow_up_at__date=_dashboard_today)
                ),
            )
        )
        needs_attention_count = _sub_agg["needs_attention"] + _lead_agg["needs_attention"]
        followups_today_count = _sub_agg["followups_today"] + _lead_agg["followups_today"]
    else:
        needs_attention_count = _sub_agg["needs_attention"]
        followups_today_count = _sub_agg["followups_today"]

    # Work Queue tab counts — submissions only (leads not shown in queue table)
    sub_overdue_count = _sub_agg["needs_attention"]
    _5d_ago = _dashboard_now - timedelta(days=5)
    sub_stale_count = (
        Submission.objects.filter(school=school, updated_at__lte=_5d_ago)
        .exclude(status__in=_TERMINAL_SUBMISSION_STATUSES)
        .count()
    )

    # Overdue submissions list for Work Queue tab
    _overdue_qs = (
        Submission.objects.filter(school=school)
        .filter(
            Q(next_follow_up_at__lte=_dashboard_now)
            | Q(status=STATUS_NEW, created_at__lte=_dashboard_now - timedelta(hours=24))
        )
        .exclude(status__in=_TERMINAL_SUBMISSION_STATUSES)
        .select_related("school")
        .order_by("next_follow_up_at", "created_at")[:DASHBOARD_WORK_QUEUE_LIMIT]
    )
    overdue_submissions = [_dash_row(s) for s in _overdue_qs]

    # Stale submissions list for Work Queue tab
    _stale_qs = (
        Submission.objects.filter(school=school, updated_at__lte=_5d_ago)
        .exclude(status__in=_TERMINAL_SUBMISSION_STATUSES)
        .select_related("school")
        .order_by("updated_at")[:DASHBOARD_WORK_QUEUE_LIMIT]
    )
    stale_submissions = [_dash_row(s) for s in _stale_qs]

    # Active applications = total minus terminal-status items
    active_count = total_submissions - approved_count - declined_count

    # New leads count — for dashboard "New Leads" card
    new_leads_count = (
        Lead.objects.filter(school=school, status=LEAD_STATUS_NEW).count()
        if leads_enabled
        else 0
    )

    # conversion_metrics — dashboard summary card (leads_enabled schools only)
    conversion_metrics = None
    if leads_enabled:
        _d_lead = Lead.objects.filter(school=school).aggregate(
            total=Count("id"),
            converted=Count("id", filter=Q(converted_submission__isnull=False)),
            active=Count(
                "id",
                filter=Q(converted_submission__isnull=True)
                    & ~Q(status__in=[LEAD_STATUS_ENROLLED, LEAD_STATUS_LOST]),
            ),
        )
        _d_sub = Submission.objects.filter(school=school).aggregate(
            total=Count("id"),
            enrolled=Count("id", filter=Q(status=STATUS_ENROLLED)),
        )
        _dl, _dlc = _d_lead["total"], _d_lead["converted"]
        _ds, _dse = _d_sub["total"], _d_sub["enrolled"]
        # URLs computed below — define temp vars now, update after reverse() calls
        _d_leads_url = reverse("school_leads", kwargs={"school_slug": school_slug})
        _d_subs_url = reverse("school_submissions", kwargs={"school_slug": school_slug})
        conversion_metrics = {
            "lead_to_sub_rate": round(_dlc / _dl * 100) if _dl else 0,
            "sub_to_enrolled_rate": round(_dse / _ds * 100) if _ds else 0,
            "leads_not_converted": _d_lead["active"],
            "leads_not_converted_url": f"{_d_leads_url}?filter=not_converted",
            "subs_not_enrolled": Submission.objects.filter(school=school).exclude(
                status__in=_TERMINAL_SUBMISSION_STATUSES
            ).count(),
            "subs_not_enrolled_url": f"{_d_subs_url}?filter=not_enrolled",
        }

    # Apply URL and related links
    from core.services.url_builder import app_reverse
    apply_url = app_reverse("apply", kwargs={"school_slug": school_slug})
    submissions_url = reverse("school_submissions", kwargs={"school_slug": school_slug})
    leads_url = reverse("school_leads", kwargs={"school_slug": school_slug}) if leads_enabled else ""

    # Time-based greeting
    local_hour = timezone.localtime(timezone.now()).hour
    if local_hour < 12:
        greeting = "Good morning"
    else:
        greeting = "Good evening"

    user_initial = (
        request.user.get_full_name() or request.user.username
    )[0].upper()

    # Demo session tracking
    from core.views_login import DEMO_SESSION_TOKEN_KEY, DEMO_SESSION_PAGES_KEY
    is_demo_session = False
    demo_token_id = request.session.get(DEMO_SESSION_TOKEN_KEY)
    if demo_token_id:
        is_demo_session = True
        visited = request.session.get(DEMO_SESSION_PAGES_KEY, [])
        if "dashboard" not in visited:
            visited = visited + ["dashboard"]
            request.session[DEMO_SESSION_PAGES_KEY] = visited
            try:
                from core.models import DemoAccessToken
                DemoAccessToken.objects.filter(pk=demo_token_id).update(pages_visited=visited)
            except Exception:
                pass

    _dash_membership = (
        None if request.user.is_superuser
        else get_school_membership(request.user, school)
    )
    _dash_role = _dash_membership.role if _dash_membership else ("owner" if request.user.is_superuser else None)

    return render(
        request,
        "dashboard.html",
        {
            **agenda_context,
            "school": school,
            "school_slug": school_slug,
            "total_submissions": total_submissions,
            "new_count": new_count,
            "approved_count": approved_count,
            "declined_count": declined_count,
            "inbox_submissions": inbox_submissions,
            "top_schedule": top_schedule,
            "top_program": top_program,
            "top_enrichment": top_enrichment,
            "recent_activity": recent_activity,
            "leads_enabled": leads_enabled,
            "broadcast_enabled": school.features.broadcast_enabled,
            "new_leads_count": new_leads_count,
            "needs_attention_count": needs_attention_count,
            "followups_today_count": followups_today_count,
            "sub_overdue_count": sub_overdue_count,
            "sub_stale_count": sub_stale_count,
            "overdue_submissions": overdue_submissions,
            "stale_submissions": stale_submissions,
            "active_count": active_count,
            "conversion_metrics": conversion_metrics,
            "apply_url": apply_url,
            "submissions_url": submissions_url,
            "leads_url": leads_url,
            "greeting": greeting,
            "user_initial": user_initial,
            "now": timezone.localtime(timezone.now()),
            "active_nav": "dashboard",
            "is_demo_session": is_demo_session,
            "current_role": _dash_role,
            "is_owner": _dash_role == "owner",
            "is_editor": _dash_role in ("owner", "editor"),
            "can_mutate": _dash_role in ("owner", "editor"),
        },
    )


# ── Admin theme API ──────────────────────────────────────────────────────

@require_http_methods(["GET", "POST"])
def admin_theme_api(request):
    """GET: available themes + current selection.  POST: save preference."""
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({"error": "Not authorised"}, status=403)

    if request.method == "GET":
        current = DEFAULT_THEME_KEY
        try:
            current = request.user.admin_preference.theme
        except Exception:
            pass
        return JsonResponse({
            "themes": get_themes_for_api(),
            "current": current,
        })

    # POST — save preference
    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    theme_key = body.get("theme", "").strip()
    if theme_key not in ADMIN_THEMES:
        return JsonResponse({"error": f"Unknown theme: {theme_key}"}, status=400)

    old_theme = None
    pref, _created = AdminPreference.objects.get_or_create(
        user=request.user,
        defaults={"theme": theme_key},
    )
    if not _created:
        old_theme = pref.theme
        pref.theme = theme_key
        pref.save(update_fields=["theme"])

    if _created or old_theme != theme_key:
        log_admin_audit(
            request=request,
            action="action",
            obj=pref,
            changes={},
            extra={"name": "theme_change", "old": old_theme, "new": theme_key},
        )

    return JsonResponse({"ok": True, "theme": theme_key})


_FEATURE_LABELS = {
    "status_enabled":           "Application Status Tracking",
    "csv_export_enabled":       "CSV Export",
    "audit_log_enabled":        "Activity Log",
    "reports_enabled":          "Reports & Analytics",
    "email_notifications_enabled": "Email Notifications",
    "file_uploads_enabled":     "File Uploads",
    "leads_enabled":            "Leads Pipeline",
    "waiver_enabled":           "Digital Waivers",
    "custom_branding_enabled":  "Custom Branding",
    "multi_form_enabled":       "Multiple Forms",
    "custom_statuses_enabled":  "Custom Statuses",
    "leads_conversion_enabled": "Lead Conversion Tracking",
    "save_resume_enabled":      "Save & Resume Applications",
    "ai_summary_enabled":       "AI Application Summary",
}

_PLAN_DISPLAY = {
    ff.PLAN_TRIAL:   "Trial",
    ff.PLAN_STARTER: "Starter",
    ff.PLAN_PRO:     "Pro",
    ff.PLAN_GROWTH:  "Growth",
    ff.PLAN_CUSTOM:  "Custom",
}


def _settings_url(school_slug: str, tab: str = "general") -> str:
    """Return the settings URL with ?tab=<tab> so POST redirects land on the right tab."""
    return reverse("school_settings", kwargs={"school_slug": school_slug}) + f"?tab={tab}"


def _tag_management_context(school, query="", page=None):
    from core.forms_tags import TagManagementForm, tag_management_version

    query = query.strip()[:64]
    term = " ".join(unicodedata.normalize("NFKC", query).split()).casefold()
    tags = school.student_tags.all()
    if term:
        tags = tags.filter(normalized_name__contains=term)
    can_create = bool(term) and TagManagementForm({"operation": "create", "name": query}).is_valid()
    if can_create:
        can_create = not tags.filter(normalized_name=term).exists()
    tag_page = Paginator(tags.annotate(
        assignment_count=Count("submissions", filter=Q(submissions__school=school)),
    ).order_by("is_archived", "normalized_name", "pk"), 25).get_page(page)
    tags = list(tag_page.object_list)
    for tag in tags:
        tag.management_version = tag_management_version(tag)
    return dict(
        school=school, active_tags=[tag for tag in tags if not tag.is_archived],
        archived_tags=[tag for tag in tags if tag.is_archived], tag_page=tag_page,
        tag_query=query, tag_can_create=can_create,
        tag_page_url=_settings_url(school.slug, "general") + "&" + urlencode({"tag_q": query}),
    )


@login_required
def school_settings_view(request, school_slug: str):
    """
    School admin settings page.
    GET  /schools/<slug>/admin/settings/
    POST /schools/<slug>/admin/settings/  (action=update_display_name)
    """
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "editor")

    if request.method == "GET" and request.GET.get("tags_only") == "1":
        if not school.features.student_tags_enabled:
            raise Http404
        ctx = _tag_management_context(school, request.GET.get("tag_q", ""), request.GET.get("tag_page"))
        return JsonResponse({
            "html": render_to_string("school_admin/partials/tag_settings_results.html", ctx, request=request),
            "can_create": ctx["tag_can_create"], "has_matches": bool(ctx["tag_page"].paginator.count),
        })

    tag_error = ""
    tag_notice = False
    tag_form = None
    if request.method == "POST" and request.POST.get("action") == "manage_tag":
        if not school.features.student_tags_enabled:
            raise Http404
        from core.forms_tags import TagManagementForm
        from core.services.student_tags import manage_tag
        tag_form = TagManagementForm(request.POST)
        if tag_form.is_valid():
            try:
                managed_tag = manage_tag(request=request, school=school, operation=tag_form.cleaned_data["operation"],
                                         name=tag_form.cleaned_data.get("name", ""), expected=tag_form.cleaned_data.get("expected"))
                messages.success(request, "Tag saved.")
            except _ValidationError as exc:
                tag_error = "Archived tag. Restore it below." if getattr(exc, "code", "") == "archived_tag" else " ".join(exc.messages)
                tag_notice = getattr(exc, "code", "") in {"duplicate_tag", "archived_tag"}
        else:
            tag_error = " ".join(error for errors in tag_form.errors.values() for error in errors)
        if not tag_error:
            if tag_form.cleaned_data["operation"] == "create":
                return redirect(_settings_url(school_slug, "general") + "&" + urlencode({"tag_q": managed_tag.name}) + "#tags")
            return redirect(_settings_url(school_slug, "general") + "#tags")

    if school.features.enable_email_branding and request.GET.get("tab") == "email":
        if request.method == "GET" or request.POST.get("action") in {
            "save_brand_mode", "preview_brand", "save_brand", "save_delivery",
        }:
            from core.views_email_workspace import workspace
            return workspace(request, school)

    if request.method == "POST" and request.POST.get("action") == "update_trial_end_date":
        if not request.user.is_superuser:
            messages.error(request, "Only superadmins can change the trial end date.")
            return redirect(_settings_url(school_slug, "general"))
        raw = request.POST.get("trial_end_date", "").strip()
        if not raw:
            school.trial_end_date = None
            school.save(update_fields=["trial_end_date"])
            log_admin_audit(
                request=request, action="action", obj=school, changes={},
                extra={"name": "clear_trial_end_date"},
            )
            messages.success(request, "Trial end date cleared — default length applies.")
        else:
            from datetime import date as _date
            try:
                new_end = _date.fromisoformat(raw)
            except ValueError:
                messages.error(request, "Invalid date format.")
                return redirect(_settings_url(school_slug, "general"))
            if new_end < _date.today():
                messages.error(request, "Trial end date must be today or in the future.")
                return redirect(_settings_url(school_slug, "general"))
            old_end = school.trial_end_date
            school.trial_end_date = new_end
            school.save(update_fields=["trial_end_date"])
            log_admin_audit(
                request=request, action="action", obj=school, changes={},
                extra={"name": "update_trial_end_date", "old": str(old_end), "new": str(new_end)},
            )
            messages.success(request, f"Trial extended to {new_end.strftime('%B %-d, %Y')}.")
        return redirect(_settings_url(school_slug, "general"))

    if request.method == "POST" and request.POST.get("action") == "update_smtp":
        require_school_role(request, school, "owner")
        form = SchoolEmailSettingsForm(request.POST, instance=school)
        if not form.is_valid():
            messages.error(request, " ".join(f"{form.fields[key].label if key in form.fields else 'Email settings'}: {' '.join(errors)}"
                for key, errors in form.errors.items()))
            return redirect(_settings_url(school_slug, "email"))
        form.save()
        smtp_host = school.smtp_host
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={"name": "update_smtp", "host": smtp_host or "(cleared)"},
        )
        if smtp_host:
            messages.success(request, f"SMTP settings saved — emails will route via {smtp_host}.")
            return redirect(_settings_url(school_slug, "email") + "&smtp_saved=1")
        else:
            messages.success(request, "SMTP settings cleared — using default email service.")
            return redirect(_settings_url(school_slug, "email"))

    if request.method == "POST" and request.POST.get("action") == "clear_smtp":
        require_school_role(request, school, "owner")
        clear_delivery(school)
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={"name": "clear_smtp"},
        )
        messages.success(request, "SMTP settings cleared — using default email service.")
        return redirect(_settings_url(school_slug, "email"))

    if request.method == "POST" and request.POST.get("action") == "update_stripe":
        require_school_role(request, school, "owner")
        new_pub = request.POST.get("app_fee_stripe_public_key", "").strip()
        new_sec = request.POST.get("app_fee_stripe_secret_key", "").strip()
        if not new_pub:
            messages.error(request, "Publishable key is required.")
            return redirect(_settings_url(school_slug, "billing"))
        from django.core.exceptions import ValidationError
        from core.services.portal_environment import validate_deployment_stripe_key
        try:
            validate_deployment_stripe_key(new_pub, publishable=True)
            validate_deployment_stripe_key(new_sec or school.app_fee_stripe_secret_key)
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
            return redirect(_settings_url(school_slug, "billing"))
        update_fields = ["app_fee_stripe_public_key"]
        school.app_fee_stripe_public_key = new_pub
        if new_sec:
            school.app_fee_stripe_secret_key = new_sec
            update_fields.append("app_fee_stripe_secret_key")
        school.save(update_fields=update_fields)
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={"name": "update_stripe_keys", "public_key_prefix": new_pub[:8]},
        )
        messages.success(request, "Stripe keys saved — payment collection is now active.")
        return redirect(_settings_url(school_slug, "billing"))

    if request.method == "POST" and request.POST.get("action") == "clear_stripe":
        require_school_role(request, school, "owner")
        school.app_fee_stripe_public_key = ""
        school.app_fee_stripe_secret_key = ""
        school.save(update_fields=["app_fee_stripe_public_key", "app_fee_stripe_secret_key"])
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={"name": "clear_stripe_keys"},
        )
        messages.success(request, "Stripe keys removed — payment collection disabled.")
        return redirect(_settings_url(school_slug, "billing"))

    if request.method == "POST" and request.POST.get("action") == "update_display_name":
        require_school_role(request, school, "owner")
        new_name = request.POST.get("display_name", "").strip()
        if not new_name:
            messages.error(request, "Display name cannot be blank.")
        elif len(new_name) > 120:
            messages.error(request, "Display name must be 120 characters or fewer.")
        elif new_name == school.display_name:
            messages.info(request, "No change — display name is already set to that.")
        else:
            old_name = school.display_name
            school.display_name = new_name
            school.save(update_fields=["display_name"])
            log_admin_audit(
                request=request,
                action="action",
                obj=school,
                changes={},
                extra={"name": "update_display_name", "old": old_name, "new": new_name},
            )
            messages.success(request, f'Display name updated to "{new_name}".')
        return redirect(_settings_url(school_slug, "general"))

    if request.method == "POST" and request.POST.get("action") == "update_follow_up_days":
        require_school_role(request, school, "owner")
        try:
            days = int(request.POST.get("follow_up_days", ""))
            if not (1 <= days <= 30):
                raise ValueError
        except (ValueError, TypeError):
            messages.error(request, "Follow-up window must be between 1 and 30 days.")
        else:
            old_days = school.default_follow_up_days
            if days == old_days:
                messages.info(request, "No change — already set to that.")
            else:
                school.default_follow_up_days = days
                school.save(update_fields=["default_follow_up_days"])
                log_admin_audit(
                    request=request,
                    action="action",
                    obj=school,
                    changes={},
                    extra={"name": "update_follow_up_days", "old": old_days, "new": days},
                )
                messages.success(request, f"Follow-up window updated to {days} day{'s' if days != 1 else ''}.")
        return redirect(_settings_url(school_slug, "general"))

    if request.method == "POST" and request.POST.get("action") == "update_notification_emails":
        require_school_role(request, school, "owner")
        from core.services.notifications import validate_email_list

        fields = {
            "notification_to_emails": request.POST.get("notification_to_emails", "").strip(),
            "notification_cc_emails": request.POST.get("notification_cc_emails", "").strip(),
            "notification_bcc_emails": request.POST.get("notification_bcc_emails", "").strip(),
            "leads_notify_to_emails": request.POST.get("leads_notify_to_emails", "").strip(),
        }

        errors = []
        for field_name, raw in fields.items():
            _, invalid = validate_email_list(raw)
            if invalid:
                label = field_name.replace("_", " ").replace("emails", "").strip().title()
                errors.append(f"{label}: invalid address{'es' if len(invalid) > 1 else ''} — {', '.join(invalid)}")

        # "To" is required when notifications are configured (if CC or BCC are set, To must be set too).
        if not fields["notification_to_emails"] and (fields["notification_cc_emails"] or fields["notification_bcc_emails"]):
            errors.append("Submission notifications: 'To' address is required when CC or BCC is set.")

        if errors:
            for err in errors:
                messages.error(request, err)
            return redirect(_settings_url(school_slug, "email"))

        # Normalise: re-join validated addresses so they're consistently formatted.
        def _normalise(raw):
            valid, _ = validate_email_list(raw)
            return ", ".join(valid)

        school.notification_to_emails = _normalise(fields["notification_to_emails"])
        school.notification_cc_emails = _normalise(fields["notification_cc_emails"])
        school.notification_bcc_emails = _normalise(fields["notification_bcc_emails"])
        school.leads_notify_to_emails = _normalise(fields["leads_notify_to_emails"])
        school.save(update_fields=[
            "notification_to_emails",
            "notification_cc_emails",
            "notification_bcc_emails",
            "leads_notify_to_emails",
        ])
        log_admin_audit(
            request=request,
            action="action",
            obj=school,
            changes={},
            extra={"name": "update_notification_emails"},
        )
        messages.success(request, "Notification recipients saved.")
        return redirect(_settings_url(school_slug, "email"))

    if request.method == "POST" and request.POST.get("action") == "save_config_overrides":
        require_school_role(request, school, "owner")
        config = load_school_config(school_slug)
        if config is None or not config.override_slots:
            messages.error(request, "No configurable form content found for this school.")
            return redirect(_settings_url(school_slug, "forms"))

        # Collect declared slot metadata — only declared keys can be stored.
        valid_key_meta: dict[str, dict] = {}
        for _group in config.override_slots.values():
            if not isinstance(_group, dict):
                continue
            for _f in _group.get("fields") or []:
                if isinstance(_f, dict) and _f.get("key"):
                    valid_key_meta[_f["key"]] = {
                        "type": _f.get("type", "text"),
                        "default": str(_f.get("default", "")),
                    }

        new_overrides = dict(school.config_overrides or {})
        validation_errors: list[str] = []
        for key, meta in valid_key_meta.items():
            submitted = request.POST.get(f"slot_{key}")
            if submitted is None:
                continue
            stripped = submitted.strip()
            if stripped:
                if meta["type"] == "url" and not stripped.startswith(("https://", "http://")):
                    validation_errors.append(
                        f"URL fields must start with https:// or http:// (check: {key})"
                    )
                    continue
                if stripped == meta["default"]:
                    # Value matches the YAML default — store nothing; fall back to default.
                    new_overrides.pop(key, None)
                else:
                    new_overrides[key] = stripped
            else:
                new_overrides.pop(key, None)

        if validation_errors:
            for err in validation_errors:
                messages.error(request, err)
            return redirect(_settings_url(school_slug, "forms"))

        old_overrides = dict(school.config_overrides or {})
        if new_overrides == old_overrides:
            messages.info(request, "No changes to save.")
        else:
            school.config_overrides = new_overrides
            school.save(update_fields=["config_overrides"])
            log_admin_audit(
                request=request,
                action="save_overrides",
                obj=school,
                changes={},
                extra={"name": "save_config_overrides"},
            )
            messages.success(request, "Form content saved.")
        return redirect(_settings_url(school_slug, "forms"))

    from core.services.url_builder import app_reverse
    apply_url = app_reverse("apply", kwargs={"school_slug": school_slug})
    embed_snippet = (
        f'<iframe src="{apply_url}" width="100%" height="700" '
        f'frameborder="0" style="border:none;" title="Application Form"></iframe>'
    )

    # All lead/intake form links: default leads: form first, then named lead_forms: variants.
    lead_form_variants = []
    override_slots_groups = []
    _cfg = None
    try:
        from core.services.config_loader import load_school_config as _load_cfg
        _cfg = _load_cfg(school_slug)
        _raw = (_cfg.raw or {}) if _cfg else {}

        # Default lead form (/lead/) — shown if the school has a leads: section
        _leads_cfg = _raw.get("leads") or {}
        if _leads_cfg:
            _default_title = _leads_cfg.get("form_title") or "Lead Form"
            _default_url = app_reverse("school_lead_form", kwargs={"school_slug": school_slug})
            lead_form_variants.append({"key": "_default", "title": _default_title, "url": _default_url})

        # Named variants (/lead/<form_key>/) from lead_forms:
        for _key, _form_cfg in (_raw.get("lead_forms") or {}).items():
            _url = app_reverse("school_lead_form_variant", kwargs={"school_slug": school_slug, "form_key": _key})
            lead_form_variants.append({
                "key": _key,
                "title": (_form_cfg or {}).get("form_title") or _key,
                "url": _url,
            })

        # Form Content section: build groups with effective values for the template.
        if _cfg:
            _db_overrides = school.config_overrides or {}
            for _gkey, _gdata in (_cfg.override_slots or {}).items():
                if not isinstance(_gdata, dict):
                    continue
                _fields_out = []
                for _fmeta in (_gdata.get("fields") or []):
                    if not isinstance(_fmeta, dict) or not _fmeta.get("key"):
                        continue
                    _fkey = _fmeta["key"]
                    _default = str(_fmeta.get("default", ""))
                    _raw_val = _db_overrides.get(_fkey)
                    _is_modified = _fkey in _db_overrides
                    _fields_out.append({
                        "key": _fkey,
                        "label": _fmeta.get("label", _fkey),
                        "hint": _fmeta.get("hint", ""),
                        "type": _fmeta.get("type", "text"),
                        "value": str(_raw_val) if _is_modified else _default,
                        "default": _default,
                        "is_modified": _is_modified,
                    })
                if _fields_out:
                    override_slots_groups.append({
                        "key": _gkey,
                        "label": _gdata.get("label", _gkey),
                        "description": _gdata.get("description", ""),
                        "fields": _fields_out,
                    })
    except Exception:
        pass

    # Build feature list: enabled on current plan vs locked at a higher tier.
    current_flags = ff.merge_flags(plan=school.plan, overrides=school.feature_flags)
    school_plan_rank = ff.PLAN_RANK.get(school.plan, 0)
    features = []
    for flag, label in _FEATURE_LABELS.items():
        enabled = current_flags.get(flag, False)
        min_plan = ff._FEATURE_MIN_PLAN.get(flag, ff.PLAN_TRIAL)
        required_rank = ff.PLAN_RANK.get(min_plan, 0)
        features.append({
            "label": label,
            "enabled": enabled,
            "required_plan": _PLAN_DISPLAY.get(min_plan, min_plan),
            "is_upgrade": not enabled and required_rank > school_plan_rank,
        })

    # Programs section (only when school has program_field_key configured)
    programs_summary = {}
    programs_create_url = ""
    programs_no_active_warning = False
    if school.program_field_key:
        from core.services.programs import get_programs_summary as _get_programs_summary
        from core.models import SchoolProgram as _SchoolProgram
        programs_summary = _get_programs_summary(school)
        programs_create_url = reverse("school_program_create", kwargs={"school_slug": school_slug})
        programs_no_active_warning = not _SchoolProgram.objects.filter(school=school, is_active=True).exists()

    from core.models import SchoolCustomToken, SchoolEmailTemplate
    _all_templates = SchoolEmailTemplate.objects.filter(school=school, purpose="enrollment").order_by("name")
    email_templates          = [t for t in _all_templates if t.is_active]
    email_templates_inactive = [t for t in _all_templates if not t.is_active]
    custom_tokens = list(SchoolCustomToken.objects.filter(school=school))

    ctx = _school_admin_base_context(request, school, "settings")
    if school.features.student_tags_enabled:
        tag_query = request.GET.get("tag_q", "").strip()[:64]
        if tag_error and tag_form.cleaned_data.get("name"):
            tag_query = tag_form.cleaned_data["name"]
        ctx.update(_tag_management_context(school, tag_query, request.GET.get("tag_page")))
        if tag_error:
            ctx.update(tag_management_error=tag_error,
                       tag_management_notice=tag_notice,
                       tag_error_id=(tag_form.cleaned_data.get("expected") or {}).get("id"),
                       tag_error_operation=request.POST.get("operation"),
                       tag_error_name=request.POST.get("name", ""))
    _VALID_TABS = {"general", "email", "team", "billing"}
    if ctx["has_forms_settings"]:
        _VALID_TABS.add("forms")
    if ctx["scheduling_entry"]:
        _VALID_TABS.add("scheduling")
    _OWNER_ONLY_TABS = {"team", "billing"}
    active_tab = request.GET.get("tab", "general")
    if tag_error:
        active_tab = "general"
    if active_tab not in _VALID_TABS:
        active_tab = "general"
    if active_tab in _OWNER_ONLY_TABS and not ctx.get("is_owner"):
        active_tab = "general"
    ctx.update({
        "apply_url": apply_url,
        "embed_snippet": embed_snippet,
        "lead_form_variants": lead_form_variants,
        "features": features,
        "programs_summary": programs_summary,
        "programs_create_url": programs_create_url,
        "programs_no_active_warning": programs_no_active_warning,
        "program_field_key": school.program_field_key,
        "email_templates": email_templates,
        "email_templates_inactive": email_templates_inactive,
        "email_template_create_url": reverse("school_email_template_create", kwargs={"school_slug": school_slug}),
        "custom_tokens": custom_tokens,
        "email_form": SchoolEmailSettingsForm(instance=school),
        "delivery_save_action": "update_smtp",
        "delivery_clear_action": "clear_smtp",
        "delivery_test_url": reverse("school_smtp_test", kwargs={"school_slug": school_slug}),
        "custom_token_create_url": reverse("school_custom_token_create", kwargs={"school_slug": school_slug}),
        "override_slots_groups": override_slots_groups,
        "active_tab": active_tab,
        "notification_to_emails": school.notification_to_emails,
        "notification_cc_emails": school.notification_cc_emails,
        "notification_bcc_emails": school.notification_bcc_emails,
        "leads_notify_to_emails": school.leads_notify_to_emails,
    })
    return render(request, "school_admin/settings.html", ctx, status=400 if tag_error else 200)


@login_required
@require_http_methods(["POST"])
def school_smtp_test_view(request, school_slug: str):
    """POST /schools/<slug>/admin/settings/smtp-test/ — test SMTP credentials, return JSON."""
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "owner")

    from core.services.email_settings import test_delivery
    return test_delivery(request, school)

@login_required
@require_http_methods(["GET", "POST"])
def school_password_change_view(request, school_slug: str):
    """
    Custom password change page in the school admin UI.
    GET/POST /schools/<slug>/admin/password/
    """
    from django.contrib.auth.forms import PasswordChangeForm
    from django.contrib.auth import update_session_auth_hash

    school = _get_accessible_school_for_admin(request, school_slug)

    if request.method == "POST":
        form = PasswordChangeForm(user=request.user, data=request.POST)
        if form.is_valid():
            form.save()
            update_session_auth_hash(request, form.user)
            messages.success(request, "Password updated successfully.")
            return redirect(_settings_url(school_slug, "general"))
    else:
        form = PasswordChangeForm(user=request.user)

    ctx = _school_admin_base_context(request, school, "settings")
    ctx["form"] = form
    return render(request, "school_admin/password_change.html", ctx)


# ── School admin: billing ─────────────────────────────────────────────────

def _billing_route(request, name):
    namespace = getattr(request.resolver_match, "namespace", "")
    return f"scheduling:{name}" if namespace == "scheduling" else name


def _billing_school(request, school_slug):
    school = _get_accessible_school_for_admin(request, school_slug)
    if getattr(request.resolver_match, "namespace", "") == "scheduling":
        from scheduling.access import require_access
        require_access(request.user, school_slug)
    return school


def _billing_return_url(request, school_slug):
    from core.services.url_builder import app_reverse, request_reverse
    route = _billing_route(request, "school_billing")
    if route.startswith("scheduling:"):
        return request_reverse(request, route, kwargs={"school_slug": school_slug})
    return app_reverse(route, kwargs={"school_slug": school_slug})


def _billing_context(request, school):
    context = _school_admin_base_context(request, school, "billing")
    context["billing_base_template"] = "school_admin/billing_base.html"
    if getattr(request.resolver_match, "namespace", "") == "scheduling" or context["billing_only"]:
        from scheduling.access import require_access
        from scheduling.views import _context
        profile, role = require_access(request.user, school.slug)
        context.update(_context(request, profile, role, "billing"))
        context.update(billing_base_template="shared/settings_billing_base.html", booking_billing=True)
    return context


@login_required
@require_http_methods(["GET"])
def school_billing_view(request, school_slug: str):
    """Billing & plan page in the school admin UI.
    GET /schools/<slug>/admin/billing/
    """
    from core.services.billing_stripe import (
        get_founder_pricing_options,
        get_pricing_options,
        is_founder_pricing_enabled,
        is_stripe_configured,
    )
    school = _billing_school(request, school_slug)
    from core.services.billing_access import billing_role, require_billing_owner
    payment_overdue = school.is_payment_overdue
    can_manage_billing = billing_role(request.user, school) == "owner"
    if not payment_overdue:
        require_billing_owner(request, school)
    if school.subscription_checkout_paused and not payment_overdue:
        return render(request, "school_admin/billing_pending.html",
                      _billing_context(request, school))
    stripe_configured = is_stripe_configured()
    from core.services.school_pricing import current_offer, uses_school_pricing
    negotiated_pricing = uses_school_pricing(school)
    agreed_offer = current_offer(school) if negotiated_pricing else None
    future_agreement = negotiated_pricing and school.has_active_stripe_subscription
    location_change = None
    if negotiated_pricing and school.stripe_subscription_id:
        from core.models import SchoolBillingCheckout
        billed_checkout = SchoolBillingCheckout.objects.select_related("offer").filter(
            offer__school=school, offer__mode=settings.STRIPE_MODE,
            subscription_id=school.stripe_subscription_id,
        ).first()
        if billed_checkout:
            agreed_offer = billed_checkout.offer
            future_agreement = False
            from core.services.school_pricing import accepted_location_change
            location_change = accepted_location_change(billed_checkout)
            if location_change:
                agreed_offer = location_change.offer
    pricing_flat = get_pricing_options() if stripe_configured and not payment_overdue and not negotiated_pricing else []

    # Group flat list into {plan: {monthly, annual}} for clean template rendering
    pricing: dict = {}
    for opt in pricing_flat:
        plan = opt["plan"]
        interval = opt["interval"]
        if plan not in pricing:
            pricing[plan] = {}
        pricing[plan][interval] = opt

    has_subscription = school.has_active_stripe_subscription
    status = school.stripe_subscription_status
    scheduled_cancel = bool(school.stripe_cancel_at or school.stripe_cancel_at_period_end)
    is_locked = not school.is_active

    from django.utils import timezone as djtz
    cancel_overdue = False
    if school.is_active and scheduled_cancel:
        end_date = school.stripe_cancel_at or school.stripe_current_period_end
        if end_date and end_date < djtz.now():
            cancel_overdue = True

    if payment_overdue:
        billing_state = "payment_overdue"
    elif is_locked:
        billing_state = "ended_locked"
    elif school.plan == ff.PLAN_CUSTOM and school.is_active:
        billing_state = "custom"
    elif not has_subscription and school.plan == "trial" and school.is_active:
        billing_state = "trial"
    elif has_subscription and status in ("active", "trialing", "past_due", "unpaid"):
        billing_state = "scheduled_cancel" if scheduled_cancel else "active"
    else:
        billing_state = "trial"

    founder_pricing_options = []
    if (
        stripe_configured
        and not negotiated_pricing
        and not payment_overdue
        and is_founder_pricing_enabled(school)
        and school.plan not in ff.MANUALLY_MANAGED_PLANS
        and not school.has_active_stripe_subscription
    ):
        founder_pricing_options = get_founder_pricing_options()

    plan_display = dict(ff.PLAN_CHOICES).get(school.plan, school.plan)

    billing_url = reverse(_billing_route(request, "school_billing"), kwargs={"school_slug": school_slug})
    ctx = _billing_context(request, school)
    ctx.update({
        "plan_display": plan_display,
        "pricing": pricing,
        "founder_pricing_options": founder_pricing_options,
        "billing_state": billing_state,
        "can_manage_billing": can_manage_billing,
        "can_open_portal": can_manage_billing and bool(school.stripe_customer_id)
            and (has_subscription or payment_overdue),
        "has_subscription": has_subscription,
        "cancel_at": school.stripe_cancel_at,
        "current_period_end": school.stripe_current_period_end,
        "scheduled_cancel": scheduled_cancel,
        "cancel_overdue": cancel_overdue,
        "stripe_configured": stripe_configured,
        "subscription_status": status if billing_state in ("active", "scheduled_cancel", "custom") else "",
        "billing_url": billing_url,
        "checkout_url": reverse(_billing_route(request, "school_billing_checkout"), kwargs={"school_slug": school_slug}),
        "portal_url": reverse(_billing_route(request, "school_billing_portal"), kwargs={"school_slug": school_slug}),
        "trial_length_days": school.trial_duration_days,
        "negotiated_pricing": negotiated_pricing,
        "agreed_offer": agreed_offer,
        "future_agreement": future_agreement,
        "location_change": location_change if location_change and location_change.effective_at > timezone.now() else None,
    })
    return render(request, "school_admin/billing.html", ctx)


@login_required
@require_http_methods(["POST"])
def school_billing_checkout_view(request, school_slug: str):
    """Initiate Stripe Checkout.
    POST /schools/<slug>/admin/billing/checkout/
    """
    from core.services.billing_stripe import (
        create_checkout_session,
        get_founder_pricing_options,
        get_pricing_options,
        is_founder_pricing_enabled,
        is_stripe_configured,
    )
    school = _billing_school(request, school_slug)
    from core.services.billing_access import require_billing_owner
    require_billing_owner(request, school)
    billing_url = _billing_return_url(request, school_slug)

    if school.subscription_checkout_paused:
        return redirect(billing_url)

    if school.is_payment_overdue or school.has_active_stripe_subscription:
        messages.error(request, "Manage your existing subscription in Billing instead of starting another one.")
        return redirect(billing_url)

    if not is_stripe_configured():
        messages.error(request, "Billing is not configured.")
        return redirect(billing_url)

    from core.services.school_pricing import uses_school_pricing
    if uses_school_pricing(school):
        from core.views_school_pricing import negotiated_checkout_response
        return negotiated_checkout_response(request, school, billing_url)

    # Guard 1: manually-managed plans cannot self-serve via Stripe checkout.
    if school.plan in ff.MANUALLY_MANAGED_PLANS:
        messages.error(request, "Your plan is managed by Pontora. Contact us to make changes.")
        return redirect(billing_url)

    price_id = request.POST.get("price_id", "").strip()
    if not price_id:
        messages.error(request, "Missing price selection.")
        return redirect(billing_url)

    # Guard 2: exclude manually-managed price IDs from the valid set so they cannot
    # be selected by any school, regardless of their current plan.
    valid_price_ids = {
        opt["price_id"] for opt in get_pricing_options()
        if opt["plan"] not in ff.MANUALLY_MANAGED_PLANS
    }
    if is_founder_pricing_enabled(school) and not school.has_active_stripe_subscription:
        valid_price_ids.update(opt["price_id"] for opt in get_founder_pricing_options())

    if price_id not in valid_price_ids:
        messages.error(request, "Invalid price selection.")
        return redirect(billing_url)

    sep = "&" if "?" in billing_url else "?"
    success_url = billing_url + sep + "status=success"
    cancel_url = billing_url + sep + "status=canceled"

    user_email = getattr(request.user, "email", None) or None
    checkout_url = create_checkout_session(
        school=school,
        price_id=price_id,
        success_url=success_url,
        cancel_url=cancel_url,
        customer_email=user_email,
    )

    if not checkout_url:
        messages.error(request, "Could not start checkout. Please try again or contact support.")
        return redirect(billing_url)

    return redirect(checkout_url)


@login_required
@require_http_methods(["POST"])
def school_billing_portal_view(request, school_slug: str):
    """Redirect to Stripe Customer Portal.
    POST /schools/<slug>/admin/billing/portal/
    """
    from core.services.billing_stripe import create_portal_session
    school = _billing_school(request, school_slug)
    from core.services.billing_access import require_billing_owner
    require_billing_owner(request, school)
    billing_url = _billing_return_url(request, school_slug)

    if school.subscription_checkout_paused:
        return redirect(billing_url)

    if school.plan in ff.MANUALLY_MANAGED_PLANS and not school.has_active_stripe_subscription and not school.is_payment_overdue:
        messages.error(request, "Your plan is managed by Pontora. Contact us to make changes.")
        return redirect(billing_url)
    if not school.has_active_stripe_subscription and not (school.is_payment_overdue and school.stripe_customer_id):
        messages.error(request, "No active Stripe subscription is available to manage yet.")
        return redirect(billing_url)

    portal_url = create_portal_session(school=school, return_url=billing_url)
    if not portal_url:
        messages.error(request, "Could not open billing portal. Please try again.")
        return redirect(billing_url)
    return redirect(portal_url)


# ── Team management ───────────────────────────────────────────────────────────

from .models import SchoolAdminMembership as _Membership


@login_required
@require_http_methods(["POST"])
def school_team_add_view(request, school_slug: str):
    """POST /schools/<slug>/admin/team/add/ — create a new user account and add to team."""
    from django.contrib.auth.models import User as _User
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "owner")
    settings_url = _settings_url(school_slug, "team")

    username   = request.POST.get("username", "").strip()
    first_name = request.POST.get("first_name", "").strip()
    last_name  = request.POST.get("last_name", "").strip()
    password   = request.POST.get("password", "").strip()
    role       = request.POST.get("role", "").strip()

    if role not in _Membership.Role.values:
        messages.error(request, "Invalid role.")
        return redirect(settings_url)
    if not username:
        messages.error(request, "Username is required.")
        return redirect(settings_url)
    if not password:
        messages.error(request, "Password is required.")
        return redirect(settings_url)
    if len(password) < 8:
        messages.error(request, "Password must be at least 8 characters.")
        return redirect(settings_url)
    if _User.objects.filter(username__iexact=username).exists():
        messages.error(request, f'Username "{username}" is already taken.')
        return redirect(settings_url)

    email_form = TeamEmailForm(request.POST)
    if not email_form.is_valid():
        messages.error(request, "Enter a valid email address.")
        return redirect(settings_url)

    with transaction.atomic():
        user = _User.objects.create_user(
            username=username,
            email=email_form.cleaned_data["email"],
            password=password,
            first_name=first_name,
            last_name=last_name,
            is_staff=True,
        )
        _Membership.objects.create(
            school=school, user=user, role=role, created_by=request.user,
        )
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={"name": "member_created", "username": username, "role": role},
        )
    display = user.get_full_name() or username
    messages.success(request, f"{display} added as {role}.")
    return redirect(settings_url)


@login_required
@require_http_methods(["POST"])
def school_team_role_view(request, school_slug: str, membership_id: int):
    """POST /schools/<slug>/admin/team/<id>/role/ — change a member's role."""
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "owner")
    settings_url = _settings_url(school_slug, "team")

    membership = get_object_or_404(_Membership, id=membership_id, school=school, is_active=True)
    new_role = request.POST.get("role", "").strip()

    if new_role not in _Membership.Role.values:
        messages.error(request, "Invalid role.")
        return redirect(settings_url)

    # Prevent demoting the last owner.
    if membership.role == "owner" and new_role != "owner":
        owner_count = _Membership.objects.filter(
            school=school, role="owner", is_active=True
        ).count()
        if owner_count <= 1:
            messages.error(request, "Cannot demote the last owner. Promote another member first.")
            return redirect(settings_url)

    old_role = membership.role
    membership.role = new_role
    with transaction.atomic():
        membership.save(update_fields=["role"])
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={
                "name": "role_changed",
                "email": membership.user.email,
                "old_role": old_role,
                "new_role": new_role,
            },
        )
    messages.success(
        request,
        f"{membership.user.get_full_name() or membership.user.email} role changed to {new_role}.",
    )
    return redirect(settings_url)


@login_required
@require_http_methods(["POST"])
def school_team_remove_view(request, school_slug: str, membership_id: int):
    """POST /schools/<slug>/admin/team/<id>/remove/ — deactivate a team member."""
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "owner")
    settings_url = _settings_url(school_slug, "team")

    membership = get_object_or_404(_Membership, id=membership_id, school=school, is_active=True)

    # Prevent removing the last owner.
    if membership.role == "owner":
        owner_count = _Membership.objects.filter(
            school=school, role="owner", is_active=True
        ).count()
        if owner_count <= 1:
            messages.error(request, "Cannot remove the last owner.")
            return redirect(settings_url)

    username = membership.user.username
    with transaction.atomic():
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={"name": "member_removed", "username": username},
        )
    messages.success(request, f"{membership.user.get_full_name() or username} has been removed from the team.")
    return redirect(settings_url)


@login_required
@require_http_methods(["POST"])
def school_team_update_name_view(request, school_slug: str, membership_id: int):
    """POST /schools/<slug>/admin/team/<id>/name/ — owner edits a member's display name."""
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "owner")
    settings_url = _settings_url(school_slug, "team")

    membership = get_object_or_404(_Membership, id=membership_id, school=school, is_active=True)
    first_name = request.POST.get("first_name", "").strip()
    last_name  = request.POST.get("last_name", "").strip()

    user = membership.user
    old_first, old_last = user.first_name, user.last_name
    user.first_name = first_name
    user.last_name  = last_name
    with transaction.atomic():
        user.save(update_fields=["first_name", "last_name"])
        log_admin_audit(
            request=request, action="action", obj=school, changes={},
            extra={
                "name": "member_name_updated",
                "username": user.username,
                "old": f"{old_first} {old_last}".strip(),
                "new": f"{first_name} {last_name}".strip(),
            },
        )
    messages.success(request, f"Name updated for {user.username}.")
    return redirect(settings_url)


@login_required
@require_http_methods(["POST"])
def school_team_update_email_view(request, school_slug: str, membership_id: int):
    school = _get_accessible_school_for_admin(request, school_slug)
    require_school_role(request, school, "owner")
    membership = get_object_or_404(_Membership, id=membership_id, school=school, is_active=True)
    with transaction.atomic():
        user = type(membership.user).objects.select_for_update().get(pk=membership.user_id)
        if user.is_superuser and not request.user.is_superuser:
            raise Http404
        old_email = user.email
        form = TeamEmailForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            if old_email != user.email:
                log_admin_audit(request=request, action="action", obj=school, changes={},
                    extra={"name": "member_email_updated", "username": user.username,
                           "old": old_email, "new": user.email})
            messages.success(request, f"Email updated for {user.username}.")
        else:
            messages.error(request, "Enter a valid email address.")
    return redirect(_settings_url(school_slug, "team"))
