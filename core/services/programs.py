"""
DB-driven program + session management service.

Functions here are called from:
  - build_yaml_sections (inject options when school.program_field_key is set)
  - inject_db_program_options (public form rendering)
  - views_public.apply_view (auto-enrollment on public submission)
  - views_school_programs (admin CRUD)
  - seed_school_programs_from_yaml management command
"""
from __future__ import annotations

import copy
import re

from django.db import transaction
from django.db.models import Count, Prefetch, Q

from .admissions_workflow import requires_enrollment_approval


# ---------------------------------------------------------------------------
# Code auto-generation helpers
# ---------------------------------------------------------------------------

def _auto_program_code(school, name: str) -> str:
    """Unique slug-like code for a program within a school."""
    from core.models import SchoolProgram
    base = re.sub(r"[^a-z0-9]+", "_", name.lower().strip()).strip("_")[:40] or "program"
    code = base
    n = 2
    while SchoolProgram.objects.filter(school=school, code=code).exists():
        code = f"{base}_{n}"
        n += 1
    return code


def _auto_session_code(program, name: str) -> str:
    """Unique slug-like code for a session within a program."""
    from core.models import SchoolSession
    base = re.sub(r"[^a-z0-9]+", "_", name.lower().strip()).strip("_")[:40] or "session"
    code = base
    n = 2
    while SchoolSession.objects.filter(program=program, code=code).exists():
        code = f"{base}_{n}"
        n += 1
    return code


# ---------------------------------------------------------------------------
# Public form option builders
# ---------------------------------------------------------------------------

def get_program_options(school, form_key: str = "default") -> list[dict]:
    """
    Return active SchoolProgram records as a flat options list.

    Used for lead capture dropdowns and "are any programs available" existence
    checks.  Values are bare program codes (no namespace prefix) for backwards
    compatibility with the lead capture form.

    For enrollment form rendering use inject_db_program_options() instead,
    which produces namespaced values and optgroup structure when sessions exist.
    """
    from core.models import SchoolProgram
    qs = SchoolProgram.objects.filter(school=school, is_active=True, is_deleted=False).order_by("display_order", "name")
    if school.unified_program_catalog:
        qs = qs.filter(public_forms_enabled=True)
    result = []
    for p in qs:
        if p.form_keys and form_key not in p.form_keys:
            continue
        result.append({"value": p.code, "label": p.name})
    return result


def has_enrollment_options(school, form_key: str = "default") -> bool:
    """
    Return True if there is at least one selectable enrollment option.

    Rule: once a program has any non-deleted sessions, it *only* contributes
    options via its active sessions.  A program with sessions but all inactive
    contributes nothing — the bare program is never shown as a fallback.
    """
    return enrollment_options_cover(school, [form_key])


def enrollment_options_cover(school, form_keys):
    """Check all required steps without loading or querying each program separately."""
    from django.db.models import Exists, OuterRef
    from core.models import SchoolProgram, SchoolSession

    sessions = SchoolSession.objects.filter(program_id=OuterRef("pk"), is_deleted=False)
    programs = SchoolProgram.objects.filter(school=school, is_active=True, is_deleted=False)
    if school.unified_program_catalog:
        programs = programs.filter(public_forms_enabled=True)
    programs = programs.filter(~Exists(sessions) | Exists(sessions.filter(is_active=True)))
    missing = set(form_keys)
    for keys in programs.values_list("form_keys", flat=True):
        if not keys:
            return True
        missing.difference_update(keys)
        if not missing:
            return True
    return False


def _get_enrollment_option_groups(school, form_key: str = "default") -> list[dict]:
    """
    Build option groups for the enrollment dropdown.

    Return value is a list of group dicts:
      {"label": "Ballet", "options": [{"value": "session:7", "label": "..."}, ...]}

    Programs without sessions appear in a sentinel group with label="" (ungrouped).
    Programs with active sessions appear as an optgroup; bare program option is
    suppressed for those programs.
    """
    from core.models import SchoolProgram, SchoolSession

    programs = SchoolProgram.objects.filter(
        school=school, is_active=True, is_deleted=False,
    ).order_by("display_order", "name").prefetch_related("sessions")

    grouped: list[dict] = []   # programs with sessions → optgroups
    ungrouped: list[dict] = [] # programs without sessions → flat options

    for p in programs:
        if school.unified_program_catalog and not p.public_forms_enabled:
            continue
        if p.form_keys and form_key not in p.form_keys:
            continue

        all_sessions = [s for s in p.sessions.all() if not s.is_deleted]
        active_sessions = [s for s in all_sessions if s.is_active]
        active_sessions.sort(key=lambda s: (s.display_order, s.name))

        has_any_sessions = bool(all_sessions)

        if has_any_sessions:
            # Program uses sessions — only show active ones; never fall back to bare program.
            if active_sessions:
                options = [
                    {"value": f"session:{s.pk}", "label": f"{p.name} — {s.name}"}
                    for s in active_sessions
                ]
                grouped.append({"label": p.name, "options": options})
            # else: all sessions inactive → contributes nothing
        else:
            ungrouped.append({"value": f"program:{p.code}", "label": p.name})

    # Ungrouped items go into a sentinel group at the end (no optgroup wrapping).
    result = grouped[:]
    if ungrouped:
        result.append({"label": "", "options": ungrouped})
    return result


def inject_db_program_options(form_cfg: dict, school, form_key: str = "default") -> dict:
    """
    Return a deep-copy of form_cfg with DB program options injected for the
    field matching school.program_field_key.

    When any program for this school has active sessions, the field gets
    option_groups (optgroup rendering) instead of a flat options list.

    If no enrollment options exist, the field gets no_programs_warning=True.
    """
    field_key = getattr(school, "program_field_key", "") or ""
    if not form_cfg or not field_key:
        return form_cfg

    form_cfg = copy.deepcopy(form_cfg)
    has_options = has_enrollment_options(school, form_key=form_key)

    for section in form_cfg.get("sections", []):
        for field in section.get("fields", []):
            if field.get("key") != field_key:
                continue
            if not has_options:
                field["options"] = []
                field.pop("option_groups", None)
                field["no_programs_warning"] = True
            else:
                groups = _get_enrollment_option_groups(school, form_key=form_key)
                # Determine whether optgroups are needed (any named group).
                has_named_group = any(g["label"] for g in groups)
                if has_named_group:
                    field["option_groups"] = groups
                    field.pop("options", None)
                else:
                    # All ungrouped — flatten into a simple options list.
                    flat = []
                    for g in groups:
                        flat.extend(g["options"])
                    field["options"] = flat
                    field.pop("option_groups", None)
    return form_cfg


def inject_db_opts_into_lead_fields(fields: list, school) -> list:
    """
    Return a copy of a lead form fields list with DB program options injected
    for the field matching school.program_field_key.

    Used by the admin lead views (New Lead form, lead detail edit card, inline
    edit POST) so that newly added programs appear without YAML changes.
    """
    field_key = getattr(school, "program_field_key", "") or ""
    if not field_key or not fields:
        return fields
    db_opts = get_program_options(school)
    if not db_opts and not school.unified_program_catalog:
        return fields
    result = copy.deepcopy(fields)
    for field in result:
        if isinstance(field, dict) and field.get("key") == field_key:
            field["options"] = db_opts
    return result


# ---------------------------------------------------------------------------
# Submission resolver
# ---------------------------------------------------------------------------

def catalog_form_key(school, form_key, raw):
    """Draft completion records 'multi', not the step whose answer was saved."""
    if form_key != "multi" or not school.program_field_key:
        return form_key or "default"
    from .config_loader import program_select
    # Step values are merged in order. The last occurrence supplies the stored answer.
    forms = (raw or {}).get("forms") or {}
    for step, meta in reversed(forms.items()):
        if isinstance(meta, dict) and program_select(meta, key=school.program_field_key):
            return step
    return form_key


def resolve_submission_program_and_session(school, data: dict, strict: bool = True, *, form_key=None):
    """
    Parse Submission.data[program_field_key] and return (program, session).

    Handles three value formats:
      "session:<pk>"      — session-namespaced (new; sets both program and session)
      "program:<code>"    — program-namespaced (new; session=None)
      "<bare code>"       — legacy (pre-sessions; session=None)

    strict=True (default, used for public form submissions):
      - Rejects inactive or deleted sessions and programs.
      - A crafted POST with an inactive option returns (None, None).

    strict=False (admin/historical context):
      - Resolves inactive/deleted records for display purposes.

    Returns (SchoolProgram | None, SchoolSession | None).
    """
    from core.models import SchoolProgram, SchoolSession

    key = getattr(school, "program_field_key", "") or ""
    if not key:
        return None, None

    raw = (data or {}).get(key, "")
    if not isinstance(raw, str) or not raw:
        return None, None

    if raw.startswith("session:"):
        try:
            session_pk = int(raw.split(":", 1)[1])
            if not 0 < session_pk < 2**63:
                return None, None
        except (ValueError, IndexError):
            return None, None
        filters = {"pk": session_pk, "program__school": school, "is_deleted": False}
        if strict:
            filters["is_active"] = True
            filters["program__is_active"] = True
            filters["program__is_deleted"] = False
            if school.unified_program_catalog:
                filters["program__public_forms_enabled"] = True
        try:
            session = SchoolSession.objects.select_related("program").get(**filters)
            if form_key and session.program.form_keys and form_key not in session.program.form_keys:
                return None, None
            return session.program, session
        except SchoolSession.DoesNotExist:
            return None, None

    if raw.startswith("program:"):
        code = raw.split(":", 1)[1]
    else:
        code = raw  # legacy bare code

    filters = {"school": school, "code": code}
    if strict:
        filters["is_active"] = True
        filters["is_deleted"] = False
        if school.unified_program_catalog:
            filters["public_forms_enabled"] = True
    try:
        program = SchoolProgram.objects.get(**filters)
        if form_key and program.form_keys and form_key not in program.form_keys:
            return None, None
        return program, None
    except SchoolProgram.DoesNotExist:
        return None, None


def resolve_submission_program(school, data: dict):
    """Backwards-compat wrapper — returns only the program."""
    program, _ = resolve_submission_program_and_session(school, data)
    return program


# ---------------------------------------------------------------------------
# Auto-enrollment
# ---------------------------------------------------------------------------

def place_new_submission(submission, *, config_raw):
    """Resolve new intake consistently. Historical edits do not run placement."""
    school = submission.school
    if not school.program_field_key or config_raw is None:
        return
    program, session = resolve_submission_program_and_session(
        school, submission.data or {}, form_key=catalog_form_key(school, submission.form_key, config_raw),
    )
    if program is None:
        return
    submission.program = program
    submission.session = session
    submission.save(update_fields=["program", "session"])
    apply_auto_enrollment(school, submission, program, session=session, config_raw=config_raw)


def enrolled_seats(school):
    """One occupancy rule for placement (under lock) and staff summaries."""
    from core.views_school_common import STATUS_ENROLLED
    return Q(submissions__school=school, submissions__status=STATUS_ENROLLED)


def with_seat_counts(options, school):
    from core.views_school_common import STATUS_WAITLISTED
    return options.annotate(
        enrolled_count=Count("submissions", filter=enrolled_seats(school)),
        waitlisted_count=Count("submissions", filter=Q(
            submissions__school=school, submissions__status=STATUS_WAITLISTED,
        )),
        total_count=Count("submissions", filter=Q(submissions__school=school)),
    )


def apply_auto_enrollment(school, submission, program, session=None, *, config_raw) -> None:
    """
    Concurrency-safe auto-enrollment logic.

    When a session is provided, session-level flags and capacity take precedence
    over the program-level values.

    Behavior matrix:
      auto_enroll=True,  slots available               → STATUS_ENROLLED
      auto_enroll=True,  full, waitlist_enabled=True   → STATUS_WAITLISTED
      auto_enroll=True,  full, waitlist_enabled=False  → STATUS_NEW (no audit)
      auto_enroll=False, any                           → no-op
    """
    from core.models import SchoolProgram, SchoolSession, Submission
    from core.views_school_common import STATUS_ENROLLED, STATUS_NEW, STATUS_WAITLISTED

    # Admissions-review schools must not enroll before their approval/payment steps.
    if config_raw is None or requires_enrollment_approval(config_raw):
        return

    if not program or program.school_id != school.pk or submission.school_id != school.pk:
        return

    with transaction.atomic():
        # Check eligibility and capacity on the same locked version of the option.
        locked_session = None
        if session is not None:
            locked_session = SchoolSession.objects.select_for_update().filter(
                pk=session.pk, program=program, is_active=True, is_deleted=False,
            ).first()
            if not locked_session:
                return
        locked_program = SchoolProgram.objects.select_for_update().filter(
            pk=program.pk, school=school, is_active=True, is_deleted=False,
        ).first()
        if not locked_program or (school.unified_program_catalog and not locked_program.public_forms_enabled):
            return
        if (locked_program.form_keys
                and catalog_form_key(school, submission.form_key, config_raw) not in locked_program.form_keys):
            return
        option = locked_session or locked_program
        if not option.auto_enroll:
            return
        if not locked_session and locked_program.sessions.filter(is_deleted=False).exists():
            return  # A bare program code cannot bypass session capacity.
        capacity = option.capacity
        waitlist_enabled = option.waitlist_enabled
        enrolled_count_before = type(option).objects.filter(
            enrolled_seats(school), pk=option.pk,
        ).count()

        slots_available = capacity is None or enrolled_count_before < capacity

        if slots_available:
            new_status = STATUS_ENROLLED
            audit_name = "auto_enrolled"
        elif waitlist_enabled:
            new_status = STATUS_WAITLISTED
            audit_name = "auto_waitlisted"
        else:
            return

        # A stale retry must not overwrite a review decision or repeat its audit.
        pending = Submission.objects.filter(pk=submission.pk, school=school, status=STATUS_NEW)
        if not pending.update(status=new_status):
            submission.refresh_from_db(fields=["status"])
            return
        submission.status = new_status

        enrolled_count_after = enrolled_count_before + (1 if new_status == STATUS_ENROLLED else 0)

        from core.admin.audit import log_admin_audit
        log_admin_audit(
            request=None,
            actor_type="system",
            action="action",
            obj=submission,
            changes={},
            extra={
                "name": audit_name,
                "submission_id": submission.pk,
                "public_id": getattr(submission, "public_id", None),
                "school_slug": getattr(school, "slug", None),
                "program_code": locked_program.code,
                "program_name": locked_program.name,
                "session_code": (option.code or str(option.pk)) if locked_session else None,
                "session_name": option.name if locked_session else None,
                "enrolled_count_before": enrolled_count_before,
                "enrolled_count_after": enrolled_count_after,
                "capacity": capacity,
                "waitlist_enabled": waitlist_enabled,
                "old_status": STATUS_NEW,
                "new_status": new_status,
            },
        )


# ---------------------------------------------------------------------------
# Admin summary helpers
# ---------------------------------------------------------------------------

def get_programs_summary(school) -> dict:
    """
    Returns per-program summary for admin program list.
    {code: {name, capacity, enrolled_count, waitlisted_count, is_active,
            display_order, has_sessions, sessions: [...]}}
    """
    from core.models import SchoolProgram, SchoolSession

    from core.views_school_common import STATUS_WAITLISTED

    sessions = with_seat_counts(
        SchoolSession.objects.filter(is_deleted=False).order_by("display_order", "name"), school,
    )
    programs = with_seat_counts(
        SchoolProgram.objects.filter(school=school, is_deleted=False), school,
    ).annotate(
        direct_enrolled=Count("submissions", filter=enrolled_seats(school) & Q(submissions__session=None)),
        direct_waitlisted=Count("submissions", filter=Q(
            submissions__school=school, submissions__session=None, submissions__status=STATUS_WAITLISTED,
        )),
    ).order_by("display_order", "name").prefetch_related(Prefetch("sessions", queryset=sessions))

    result = {}
    for p in programs:
        session_rows = []
        for s in p.sessions.all():
            session_rows.append({
                "id": s.pk,
                "name": s.name,
                "code": s.code,
                "capacity": s.capacity,
                "enrolled_count": s.enrolled_count,
                "waitlisted_count": s.waitlisted_count,
                "is_active": s.is_active,
                "auto_enroll": s.auto_enroll,
                "waitlist_enabled": s.waitlist_enabled,
                "has_submissions": s.total_count > 0,
                "start_date": s.start_date,
                "end_date": s.end_date,
            })

        result[p.code] = {
            "id": p.pk,
            "name": p.name,
            "code": p.code,
            "capacity": p.capacity,
            "enrolled_count": p.enrolled_count,
            "waitlisted_count": p.waitlisted_count,
            # Submissions with no session FK (program-level or pre-sessions).
            "program_level_enrolled": p.direct_enrolled,
            "program_level_waitlisted": p.direct_waitlisted,
            "is_active": p.is_active,
            "display_order": p.display_order,
            "auto_enroll": p.auto_enroll,
            "waitlist_enabled": p.waitlist_enabled,
            "has_submissions": p.total_count > 0,
            "has_sessions": len(session_rows) > 0,
            "sessions": session_rows,
        }
    return result
