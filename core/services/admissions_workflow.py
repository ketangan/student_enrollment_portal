"""Admissions status and continuity for lead-linked applications."""
from django.db.models import Case, CharField, F, Value, When


APPLICATION_SUBMITTED = "application_submitted"


def resumable_application(school, lead, config):
    """Closed intake: reuse only an unexpired link with somewhere to go."""
    from django.utils import timezone
    from core.models import DraftSubmission
    from .config_loader import application_entry, apply_overrides

    if not config or not school.is_active or school.is_access_expired or lead.school_id != school.pk:
        return None
    draft = DraftSubmission.objects.filter(
        school=school, lead=lead, submitted_at__isnull=True, token_expires_at__gt=timezone.now(),
    ).order_by("-created_at").first()
    if not draft or draft.payment_quote:
        return draft
    first, _ = application_entry(apply_overrides(config, school.config_overrides), school)
    return draft if first is not None and draft.data else None


def requires_enrollment_approval(raw):
    admin = (raw or {}).get("admin", {})
    return isinstance(admin, dict) and admin.get("require_enrollment_approval") is True


def with_admissions_status(queryset, raw):
    if not requires_enrollment_approval(raw):
        return queryset
    # Legacy conversion stores "enrolled" on the lead. For approval workflows,
    # the linked, same-school application owns the actual enrollment decision.
    return queryset.annotate(admissions_status=Case(
        When(status="lost", then=F("status")),
        When(converted_submission__school_id=F("school_id"),
             converted_submission__status="Enrolled", then=Value("enrolled")),
        When(converted_submission__school_id=F("school_id"),
             then=Value(APPLICATION_SUBMITTED)),
        default=F("status"),
        output_field=CharField(),
    ))


def lead_status_field(queryset):
    return "admissions_status" if "admissions_status" in queryset.query.annotations else "status"


def displayed_lead_status(lead):
    return getattr(lead, "admissions_status", lead.status)
