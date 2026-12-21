# core/services/lead_conversion.py
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

from core.models import Lead, LEAD_STATUS_ENROLLED, LEAD_STATUS_LOST
from core.services.notifications import _find_applicant_email

logger = logging.getLogger(__name__)


def try_convert_lead(
    *, school, submission, config_raw: dict, lead: Lead | None = None
) -> Lead | None:
    """
    Links an unconverted Lead to a Submission.

    Two lookup paths:
    - Direct: the caller provides the selected inquiry from Admin or a
      Start Enrollment draft. Recheck its school and conversion under lock.
    - Email-match (self-service): the school's only inquiry for that email
      must be unconverted. Count past matches too: siblings can share an email.

    Shared guarantees:
    - Requires school.features.leads_conversion_enabled (Pro+)
    - Idempotent: already-converted leads are never overwritten
    - Race-safe: select_for_update() inside transaction.atomic()
    - Returns the Lead if converted, else None
    """
    if submission.school_id != school.pk:
        return None
    if not (school.features.leads_enabled and school.features.leads_conversion_enabled):
        return None

    with transaction.atomic():
        if lead is not None:
            # Fast path: admin-initiated enrollment — lead FK known directly.
            # Re-fetch with lock; verify school scoping and unconverted status.
            lead = (
                Lead.objects
                .select_for_update()
                .filter(id=lead.id, school=school, converted_submission__isnull=True)
                .first()
            )
            if not lead:
                return None
        else:
            # Email-match path: self-service form submission.
            from scheduling.admissions import direct_enrollment
            if direct_enrollment(school):
                return None
            applicant_email = _find_applicant_email(submission.data or {}, config_raw or {})
            if not applicant_email:
                logger.info("No applicant email found for submission %s", submission.public_id)
                return None

            normalized = applicant_email.lower().strip()
            # Two matches already prove ambiguity; never guess by recency.
            candidates = list(
                Lead.objects
                .select_for_update()
                .filter(school=school, normalized_email=normalized)
                .order_by("pk")[:2]
            )
            if len(candidates) != 1:
                return None
            lead = candidates[0]
            if lead.converted_submission_id or lead.converted_at:
                return None

        # A retry must not consume the next sibling after the first link.
        if Lead.objects.filter(converted_submission=submission).exists():
            return None
        lead.converted_submission = submission
        lead.converted_at = timezone.now()
        # Advance pipeline status to enrolled — but do not overwrite a lost lead.
        # A lead may have been marked lost intentionally; respect that designation
        # while still recording the conversion link.
        if lead.status not in (LEAD_STATUS_ENROLLED, LEAD_STATUS_LOST):
            lead.status = LEAD_STATUS_ENROLLED
        # updated_at is auto_now=True; must be listed explicitly in update_fields
        # because Django bypasses auto_now when update_fields is provided.
        lead.save(update_fields=["converted_submission", "converted_at", "status", "updated_at"])

    logger.info("Lead %s converted by submission %s", lead.public_id, submission.public_id)
    return lead
