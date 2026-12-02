from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import School
from core.services.billing_stripe import construct_application_fee_event
from core.services.parent_payment_events import notify_application_payment


@csrf_exempt
@require_POST
def application_payment_webhook(request, school_slug):
    school = get_object_or_404(School, slug=school_slug)
    if len(request.body) > 262144:
        return HttpResponse(status=400)
    try:
        event = construct_application_fee_event(school, request.body, request.headers.get("Stripe-Signature", ""))
        notify_application_payment(school, event)
        complete_application_payment(request, school, event)
    except ValidationError:
        return HttpResponse(status=400)
    return HttpResponse(status=200)


def complete_application_payment(request, school, event):
    """Finish tracked application payments through the same path as the browser."""
    if event.get("type") != "payment_intent.succeeded":
        return
    from core.models import DraftSubmission
    from core.services.application_fee_validation import matches_application_fee
    from core.services.billing_stripe import retrieve_application_fee_intent
    from core.views_public import (
        _complete_submission_from_draft, load_school_config, apply_overrides,
    )

    event_intent = event["data"]["object"]
    metadata = event_intent.get("metadata") or {}
    draft = DraftSubmission.objects.filter(
        school=school, token=metadata.get("draft_token"), submitted_at__isnull=True,
    ).first() if event_intent.get("id") else None
    # Legacy, untracked payments retain their existing confirmation behavior.
    if not draft or not draft.payment_quote:
        return
    intent_id = event_intent["id"]
    if draft.payment_intent_id and draft.payment_intent_id != intent_id:
        raise ValidationError("Application payment identity changed")
    intent = retrieve_application_fee_intent(school=school, payment_intent_id=intent_id)
    if not (matches_application_fee(intent, payment_intent_id=intent_id,
            school_slug=school.slug, draft_token=draft.token,
            legacy_amount_cents=draft.payment_quote["amount_cents"])
            and intent.amount == draft.payment_quote["amount_cents"]):
        raise ValidationError("Application payment does not match the draft")
    # The provider can send its webhook before the creation response reaches us.
    DraftSubmission.objects.filter(pk=draft.pk, payment_intent_id__isnull=True).update(payment_intent_id=intent_id)
    draft.refresh_from_db(fields=["payment_intent_id"])
    if draft.payment_intent_id != intent_id:
        raise ValidationError("Application payment identity changed")
    config = load_school_config(school.slug)
    if config is None:
        raise ValidationError("Application configuration unavailable")
    config = apply_overrides(config, school.config_overrides)
    from scheduling.admission_gates import application_gate

    @application_gate
    def finish(request, school_slug, draft_token):
        return _complete_submission_from_draft(
            request=request, school=school, school_slug=school_slug, draft=draft,
            raw_config=config.raw, config=config, form_cfg=getattr(config, "form", {}),
            payment_intent_id=draft.payment_intent_id, payment_status="paid",
        )

    response = finish(request, school.slug, draft_token=draft.token)
    if response.status_code >= 400:
        raise ValidationError("Application eligibility requires school review")
