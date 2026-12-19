"""Explain existing access readers. This is not a second authorization policy."""
from django.core.exceptions import ValidationError
from django.db.models import Count, Q

from core.services import feature_flags as ff
from scheduling.access import ROLE_PERMISSIONS
from scheduling.calendar import calendar_available
from scheduling.capabilities import CAPABILITIES, has_capability, validate_capabilities
from scheduling.models import SchedulingProfile
from scheduling.school_navigation import INVENTORY_FLAG, school_policy
from scheduling.workshop_experience import available as workshop_available

LABELS = {
    **ff.BILLING_FEATURE_LABELS,
    "family_portal_enabled": "Family Portal",
    "broadcast_enabled": "Broadcasts",
    "enable_email_branding": "Email Branding",
    "student_tags_enabled": "Student Tags",
}


def feature_rows(plan, flags):
    defaults = ff.merge_flags(plan=plan, overrides={})
    effective = ff.merge_flags(plan=plan, overrides=flags)
    for key, label in LABELS.items():
        override = flags.get(key)
        yield {
            "key": key, "label": label, "default": defaults[key],
            "invalid": key in flags and not isinstance(override, bool),
            "override": override if isinstance(override, bool) else None,
            "enabled": effective[key],
        }


def plan_options():
    return [(label, [row["label"] for row in feature_rows(plan, {}) if row["enabled"]])
            for plan, label in ff.PLAN_CHOICES]


def schedule_summary(school):
    try:
        profile = school.scheduling_profile
    except SchedulingProfile.DoesNotExist:
        return None
    team = profile.memberships.filter(is_active=True, user__is_active=True, role__in=ROLE_PERMISSIONS)
    result = {
        "profile": profile,
        "team": team.aggregate(active=Count("pk"), restricted=Count("pk", filter=Q(all_locations=False))),
        "grants": [label for key, label in CAPABILITIES.items() if has_capability(profile, key)],
        "lessons": profile.lessons_enabled and has_capability(profile, "lessons"),
        "calendar": calendar_available(profile),
    }
    try:
        validate_capabilities(profile.capabilities)
        policy = school_policy(school)
        navigation = policy["navigation"]
        result.update(
            navigation=navigation,
            hidden=[label for key, label in CAPABILITIES.items()
                    if navigation["layout"] == "school" and has_capability(profile, key)
                    and key not in navigation["features"]],
            inventory="inventory" in policy["workflows"]["optional_features"],
            inventory_legacy=INVENTORY_FLAG not in school.feature_flags,
            inventory_invalid=not isinstance(school.feature_flags.get(INVENTORY_FLAG, False), bool),
            workshop_intake=workshop_available(profile, require_intake=True),
        )
    except ValidationError:
        result["invalid"] = True
    return result


def access_summary(school):
    return {
        "rows": list(feature_rows(school.plan, school.feature_flags)),
        "schedule": schedule_summary(school),
        "school_staff": school.admin_memberships.filter(is_active=True, user__is_active=True).count(),
    }
