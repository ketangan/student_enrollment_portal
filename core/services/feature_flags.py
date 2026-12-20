# core/services/feature_flags.py
from __future__ import annotations

from typing import Any


# ── Plan constants (single source of truth) ──────────────────────────────
PLAN_TRIAL = "trial"
PLAN_STARTER = "starter"
PLAN_PRO = "pro"
PLAN_GROWTH = "growth"
PLAN_CUSTOM = "custom"

PLAN_RANK: dict[str, int] = {
    PLAN_TRIAL: 0,
    PLAN_STARTER: 1,
    PLAN_PRO: 2,
    PLAN_GROWTH: 3,
    PLAN_CUSTOM: 3,
}

ALL_PLANS = list(PLAN_RANK.keys())

# Plans that are manually assigned by operators and must not be self-served via Stripe checkout.
# Add new operator-managed plans here; both the checkout and portal guards derive from this set.
MANUALLY_MANAGED_PLANS = frozenset({PLAN_CUSTOM})

PLAN_CHOICES = [
    (PLAN_TRIAL, "Trial"),
    (PLAN_STARTER, "Starter"),
    (PLAN_PRO, "Pro"),
    (PLAN_GROWTH, "Growth"),
    (PLAN_CUSTOM, "Custom"),
]


# ── Feature flags: minimum plan required ─────────────────────────────────
SCHOOL_EMAIL_FLAG = "email_notifications_enabled"

BILLING_FEATURE_LABELS = {
    "status_enabled":           "Application Status Tracking",
    "csv_export_enabled":       "CSV Export",
    "audit_log_enabled":        "Activity Log",
    "reports_enabled":          "Reports & Analytics",
    SCHOOL_EMAIL_FLAG: "School Email Delivery",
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

# Adding a new flag = one line here.  The plan name is the *lowest* tier
# where the feature is enabled by default.
_FEATURE_MIN_PLAN: dict[str, str] = {
    # trial tier (everyone gets these)
    "status_enabled": PLAN_TRIAL,
    "csv_export_enabled": PLAN_TRIAL,
    "audit_log_enabled": PLAN_TRIAL,
    # starter tier
    "reports_enabled": PLAN_STARTER,
    "file_uploads_enabled": PLAN_STARTER,
    "leads_enabled": PLAN_STARTER,
    "waiver_enabled": PLAN_STARTER,
    "family_portal_enabled": PLAN_STARTER,
    # pro tier
    "custom_branding_enabled": PLAN_PRO,
    "multi_form_enabled": PLAN_PRO,
    "custom_statuses_enabled": PLAN_PRO,
    "leads_conversion_enabled": PLAN_PRO,
    "save_resume_enabled": PLAN_PRO,
    "ai_summary_enabled": PLAN_GROWTH,
}

# ── Operator-only flags: off by default for ALL plans including trial ─────
# Enable per-school via school.feature_flags = {"broadcast_enabled": true}
_OPERATOR_ONLY_FLAGS: frozenset[str] = frozenset({
    "broadcast_enabled",
    "enable_email_branding",
    "student_tags_enabled",
})

ALL_FLAGS = list(_FEATURE_MIN_PLAN) + list(_OPERATOR_ONLY_FLAGS) + [SCHOOL_EMAIL_FLAG]


def default_flags_for_plan(plan: str) -> dict[str, bool]:
    """Compute default flag values for a plan based on cumulative tier ranks.

    Trial previews plan features except AI summaries, which require an override.
    Unrecognised plan strings fall back to rank-0 (trial-tier subset only).
    """
    resolved = plan or PLAN_TRIAL
    if resolved == PLAN_TRIAL:
        return {flag: flag != "ai_summary_enabled" for flag in _FEATURE_MIN_PLAN}
    rank = PLAN_RANK.get(resolved, PLAN_RANK[PLAN_TRIAL])
    return {
        flag: rank >= PLAN_RANK.get(min_plan, 0)
        for flag, min_plan in _FEATURE_MIN_PLAN.items()
    }


def merge_flags(*, plan: str, overrides: dict[str, Any] | None) -> dict[str, bool]:
    """
    Defaults (by plan) + admin overrides.
    Only accepts boolean overrides; ignores junk to avoid breakage.
    Operator-only flags are forced to False after plan defaults so they
    cannot be unlocked by plan tier — only by per-school JSON override.
    """
    merged = default_flags_for_plan(plan)
    # Operational pause, not a plan entitlement. Preserve fail-closed unknown plans.
    merged[SCHOOL_EMAIL_FLAG] = (plan or PLAN_TRIAL) in ALL_PLANS
    for flag in _OPERATOR_ONLY_FLAGS:
        merged[flag] = False
    if overrides:
        for k, v in overrides.items():
            if isinstance(v, bool):
                merged[k] = v
    return merged

