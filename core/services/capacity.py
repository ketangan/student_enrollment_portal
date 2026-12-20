# core/services/capacity.py
"""Bound catalogs use enrolled seats. YAML-only soft caps retain their legacy policy."""
from __future__ import annotations

from typing import Optional

from django.db.models import Q

from core.services.config_loader import PROGRAM_FIELD_KEYS, program_select

_DEFAULT_EXCLUDED_STATUSES = ["Declined", "Archived"]
_DEFAULT_WAITLIST_MESSAGE = (
    "Our primary enrollment is currently full. "
    "You've been added to our waitlist and we'll be in touch."
)


# ── Config parsing ─────────────────────────────────────────────────────────────


def get_capacity_config(config_raw: dict) -> Optional[dict]:
    """
    Return the parsed capacity config or None if not configured.
    Requires `capacity.programs` to be a non-empty dict of {program_value: int}.
    """
    cap = (config_raw or {}).get("capacity")
    if not isinstance(cap, dict):
        return None
    programs = cap.get("programs")
    if not isinstance(programs, dict) or not programs:
        return None
    return cap


def get_excluded_statuses(capacity_cfg: dict) -> list[str]:
    excl = capacity_cfg.get("excluded_statuses")
    if isinstance(excl, list):
        return [str(s) for s in excl if str(s).strip()]
    return list(_DEFAULT_EXCLUDED_STATUSES)


def get_waitlist_message(capacity_cfg: dict) -> str:
    msg = (capacity_cfg.get("waitlist_message") or "").strip()
    return msg or _DEFAULT_WAITLIST_MESSAGE


# ── Program field resolution ───────────────────────────────────────────────────


def get_program_field_key(config_raw: dict, school=None) -> Optional[str]:
    if getattr(school, "program_field_key", ""):
        return school.program_field_key
    # Family and YAML-only soft caps never used the top-level catalog binding.
    # Keep that distinction for unresolved historical or stale public selections.
    raw = config_raw or {}
    return program_select({k: v for k, v in raw.items() if k != "program_field_key"}).get("key")


def get_program_value(submission_data: dict, field_key: Optional[str]) -> str:
    """Return the program field value from submission data, or ''."""
    if not field_key:
        for k in PROGRAM_FIELD_KEYS:
            val = (submission_data or {}).get(k)
            if val:
                return str(val).strip()
        return ""
    return str((submission_data or {}).get(field_key, "")).strip()


# ── Counting ───────────────────────────────────────────────────────────────────


def count_active_submissions(school, program_value: str, field_key: Optional[str], excluded_statuses: list[str]) -> int:
    """
    Count submissions for `school` that occupy a capacity slot:
      - Belong to the given program (if field_key + program_value are known)
      - Are NOT in excluded_statuses
    """
    from core.models import Submission

    qs = Submission.objects.filter(school=school)
    if excluded_statuses:
        qs = qs.exclude(status__in=excluded_statuses)

    if program_value and field_key:
        # Match bare value ("mini_tots") OR the "program:"-prefixed form ("program:mini_tots").
        qs = qs.filter(
            Q(**{f"data__{field_key}": program_value}) |
            Q(**{f"data__{field_key}": f"program:{program_value}"})
        )
    elif program_value:
        # No explicit key — try all PROGRAM_FIELD_KEYS with both formats.
        q = Q()
        for k in PROGRAM_FIELD_KEYS:
            q |= Q(**{f"data__{k}": program_value})
            q |= Q(**{f"data__{k}": f"program:{program_value}"})
        qs = qs.filter(q)

    return qs.count()


# ── Public API ─────────────────────────────────────────────────────────────────


def check_waitlist(school, submission_data: dict, config_raw: dict) -> bool:
    """
    Return True if the program chosen in submission_data is at or over its
    configured capacity limit (checked AFTER the submission has been saved).
    Returns False if capacity is not configured or program is not recognised.
    """
    cap_cfg = get_capacity_config(config_raw)
    if not cap_cfg:
        return False

    programs = cap_cfg["programs"]
    field_key = get_program_field_key(config_raw)
    program_value = get_program_value(submission_data, field_key)
    if not program_value:
        return False

    max_cap = programs.get(program_value)
    if not isinstance(max_cap, int) or max_cap <= 0:
        return False

    excluded = get_excluded_statuses(cap_cfg)
    current = count_active_submissions(school, program_value, field_key, excluded)
    return current >= max_cap


def _capacity_row(name, current, limit):
    return {
        "name": name, "max": limit, "current": current,
        "at_capacity": current >= limit, "near_capacity": current * 5 >= limit * 4,
    }


def get_capacity_summary(school, config_raw: dict) -> dict[str, dict]:
    """Bound catalogs count enrolled seats, not the number of incoming forms."""
    if not school.program_field_key:
        return legacy_capacity_summary(school, config_raw)

    from .programs import get_programs_summary
    result = {}
    for code, program in get_programs_summary(school).items():
        options = program["sessions"] or [program]
        for option in options:
            limit = option["capacity"]
            if limit is None:
                continue
            current = option["enrolled_count"]
            key = f"session:{option['id']}" if program["has_sessions"] else code
            result[key] = _capacity_row(option["name"], current, limit)
    return result


def legacy_capacity_summary(school, config_raw: dict) -> dict[str, dict]:
    """
    Return a dict of {program_value: {max, current, at_capacity, near_capacity}}
    for every program that has a configured capacity limit.
    Returns {} if capacity is not configured.

    `near_capacity` is True when current >= 80% of max.
    Retained for YAML-only schools and the pre-release comparison.
    """
    cap_cfg = get_capacity_config(config_raw)
    if not cap_cfg:
        return {}

    programs = cap_cfg["programs"]
    excluded = get_excluded_statuses(cap_cfg)
    field_key = get_program_field_key(config_raw)

    # Build a code→name lookup from DB programs (falls back to the code itself).
    from core.models import SchoolProgram
    name_map = {
        p.code: p.name
        for p in SchoolProgram.objects.filter(school=school, is_deleted=False).only("code", "name")
    }

    result: dict[str, dict] = {}
    for program_value, max_cap in programs.items():
        if not isinstance(max_cap, int) or max_cap <= 0:
            continue
        pv = str(program_value)
        current = count_active_submissions(school, pv, field_key, excluded)
        result[pv] = _capacity_row(name_map.get(pv, pv), current, max_cap)
    return result
