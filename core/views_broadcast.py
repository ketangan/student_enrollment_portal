import json
import logging
import hashlib
import uuid

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.models import (
    BroadcastMessage,
    BroadcastRecipient,
    Lead,
    LEAD_STATUS_CHOICES,
    SchoolCustomToken,
    Submission,
)
from core.admin.audit import log_admin_audit
from core.forms_tags import BroadcastTagFilterForm
from core.services.notifications import delivery_allowed, send_admin_message, _render_template, admin_message_bodies
from core.services.school_permissions import require_school_role
from core.views_school_common import _get_accessible_school_for_admin, _school_admin_base_context
from core.views_school_email_templates import _TOKENS as _AUTO_TOKENS

logger = logging.getLogger(__name__)

# Tokens shown as inline pills (subset of _AUTO_TOKENS — the broadly applicable ones).
_PILL_TOKEN_KEYS = {"full_name", "first_name", "email", "program", "school_name"}

# Broadcast personalizes the destination contact, unlike enrollment templates.
_CONTACT_TOKEN_LABELS = {
    "full_name": "Contact full name", "first_name": "Contact first name", "email": "Recipient email",
}

# Extra tokens available in broadcast but not in the shared _AUTO_TOKENS list.
_BROADCAST_EXTRA_TOKENS = [
    ("last_name",    "Contact last name"),
    ("program_name", "Program name (alias)"),
]


def _merge_field_context(school):
    """
    Returns dict with merge_pill_fields, merge_extra_auto, merge_custom.
    Derives from _AUTO_TOKENS (single source of truth) + SchoolCustomToken.
    """
    pill_fields = []
    extra_auto_fields = []
    for key, label in _AUTO_TOKENS:
        label = _CONTACT_TOKEN_LABELS.get(key, label)
        entry = {"key": "{{" + key + "}}", "token_key": key, "label": label, "display": "{{" + key + "}}"}
        if key in _PILL_TOKEN_KEYS:
            pill_fields.append(entry)
        else:
            extra_auto_fields.append(entry)
    # Broadcast-specific extras go in the dropdown alongside status
    for key, label in _BROADCAST_EXTRA_TOKENS:
        extra_auto_fields.append({"key": "{{" + key + "}}", "token_key": key, "label": label, "display": "{{" + key + "}}"})
    if school.features.student_tags_enabled:
        extra_auto_fields.append({"key": "{{student_names}}", "token_key": "student_names", "label": "Matching students", "display": "{{student_names}}"})
    custom_fields = [
        {"key": "{{" + t.key + "}}", "token_key": t.key, "label": t.label, "display": "{{" + t.key + "}}"}
        for t in SchoolCustomToken.objects.filter(school=school).order_by("key")
    ]
    return {
        "student_tags": school.student_tags.filter(is_archived=False) if school.features.student_tags_enabled else [],
        "merge_pill_fields": pill_fields,
        "merge_extra_auto": extra_auto_fields,
        "merge_custom": custom_fields,
    }

# Email keys to try, in priority order, when extracting contact email from a Submission.
_SUB_EMAIL_KEYS = ("contact_email", "guardian_email", "parent_email", "email", "applicant_email")
_SUB_NAME_KEYS = ("parent_name", "guardian_name", "applicant_name", "name")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _lead_programs_for_school(school):
    """Distinct interested_in_value values that have at least one lead."""
    return list(
        Lead.objects.filter(school=school)
        .exclude(interested_in_value="")
        .values_list("interested_in_value", flat=True)
        .distinct()
        .order_by("interested_in_value")
    )


def _submission_programs_for_school(school):
    """Distinct program names from SchoolProgram or Submission.program FK."""
    from core.models import SchoolProgram
    pqs = SchoolProgram.objects.filter(school=school).order_by("name").values_list("name", flat=True)
    if pqs.exists():
        return list(pqs)
    # Fallback: collect from FK on submissions
    return list(
        Submission.objects.filter(school=school, program__isnull=False)
        .values_list("program__name", flat=True)
        .distinct()
        .order_by("program__name")
    )


def _merge_data_for(name, email, program, school_name, status="", extra=None):
    """Build the merge context dict used by _render_template for one recipient."""
    parts = (name or "").split()
    first = parts[0] if parts else ""
    last = parts[-1] if len(parts) > 1 else ""
    data = {
        "first_name": first,
        "last_name": last,
        "full_name": name or "",
        "email": email,
        "program": program or "",
        "program_name": program or "",   # alias so {{program_name}} also works
        "status": status or "",
        "school_name": school_name,
    }
    if extra:
        data.update(extra)
    return data


def _visible_broadcasts(school):
    messages = BroadcastMessage.objects.filter(school=school)
    if not school.features.leads_enabled:
        # Resends and added contacts can contain leads without the source checkbox.
        messages = messages.exclude(include_leads=True).exclude(recipients__source=BroadcastRecipient.SOURCE_LEAD)
    return messages


def _build_audience(school, include_leads, include_submissions, leads_filter, submissions_filter, *, search=None, emails=None):
    """
    Return (recipients, skipped) where recipients is a list of dicts:
      {email, name, source, source_id, merge_data}
    Deduplicates by lower-cased email; first source seen wins.
    skipped counts empty/invalid emails.
    merge_data includes auto-filled tokens + custom token values from form data.
    """
    if include_leads and not school.features.leads_enabled:
        raise ValidationError("Lead Management is off. Choose a different audience.")
    tag_filter = _validated_tag_filter(school, include_leads, include_submissions, submissions_filter)
    tag_ids = tag_filter.get("tags", [])
    edits = _recipient_edits(school, submissions_filter)
    if edits.get("resend_id"):
        original = get_object_or_404(_visible_broadcasts(school), pk=edits["resend_id"])
        recipients = [dict(email=r.email, name=r.name, source=r.source, source_id=r.source_id,
                           merge_data=r.merge_data, student_names=r.merge_data.get("student_names", ""))
                      for r in original.recipients.order_by("pk")]
        if include_leads or include_submissions:
            additional, _ = _build_audience(school, include_leads, include_submissions, leads_filter,
                                            {"tags": tag_ids, "programs": submissions_filter.get("programs", [])})
            existing = {r["email"].lower() for r in recipients}
            recipients.extend(r for r in additional if r["email"].lower() not in existing)
        return _adjust_recipients(school, recipients, edits), 0
    seen = {}   # normalized email → dict
    skipped = 0
    school_name = school.display_name or school.slug
    custom_token_keys = list(
        SchoolCustomToken.objects.filter(school=school).values_list("key", flat=True)
    )
    # code → display name lookup so lead.interested_in_value renders as a human label.
    from core.models import SchoolProgram
    program_name_map = dict(
        SchoolProgram.objects.filter(school=school).values_list("code", "name")
    )

    if include_leads:
        # Newest lead first (Lead's default order), with a tie-break for leads imported together:
        # the order decides which duplicate address wins and feeds the preview fingerprint.
        qs = Lead.objects.filter(school=school).order_by("-created_at", "-pk")
        statuses = leads_filter.get("statuses") or []
        programs = leads_filter.get("programs") or []
        if statuses:
            qs = qs.filter(status__in=statuses)
        if programs:
            qs = qs.filter(interested_in_value__in=programs)
        if emails is not None:
            match = Q(pk__in=[])
            for email in emails:
                match |= Q(email__iexact=email)
            qs = qs.filter(match)
        if search is not None:
            for word in search.split():
                qs = qs.filter(Q(name__icontains=word) | Q(email__icontains=word))
            qs = qs.order_by("pk")[:20]
        for lead in qs.values("id", "name", "email", "interested_in_value", "interested_in_label", "status"):
            email = (lead["email"] or "").strip()
            if not email:
                skipped += 1
                continue
            key = email.lower()
            if key not in seen:
                name = lead["name"] or ""
                raw_program = lead["interested_in_value"] or ""
                # Prefer the stored human label; fall back to SchoolProgram lookup for
                # legacy leads created before interested_in_label was populated.
                program_display = (
                    lead["interested_in_label"]
                    or program_name_map.get(raw_program, raw_program)
                )
                seen[key] = {
                    "email": email,
                    "name": name,
                    "source": BroadcastRecipient.SOURCE_LEAD,
                    "source_id": lead["id"],
                    "merge_data": _merge_data_for(
                        name, email, program_display, school_name,
                        status=lead["status"] or "",
                    ),
                }

    if include_submissions:
        # Creation order, as the tag filter below and resends use: without it PostgreSQL returns
        # storage order, so the previewed family and a shared address's winner would vary.
        qs = Submission.objects.filter(school=school).select_related("program").order_by("pk")
        programs = submissions_filter.get("programs") or []
        if programs:
            qs = qs.filter(program__name__in=programs)
        if tag_ids:
            qs = qs.filter(tags__in=tag_ids).distinct().order_by("pk")
        if emails is not None:
            match = Q(pk__in=[])
            for email in emails:
                for key in _SUB_EMAIL_KEYS:
                    match |= Q(**{f"data__{key}__iexact": email})
            qs = qs.filter(match)
        if search is not None:
            keys = (*_SUB_EMAIL_KEYS, *_SUB_NAME_KEYS, "student_name", "student_first_name",
                    "student_last_name", "first_name", "last_name", "child_first_name", "child_last_name")
            for word in search.split():
                match = Q(pk__in=[])
                for key in keys:
                    match |= Q(**{f"data__{key}__icontains": word})
                qs = qs.filter(match)
            qs = qs.order_by("pk")[:20]
        for sub in qs:
            email = None
            for k in _SUB_EMAIL_KEYS:
                v = sub.data.get(k, "")
                if v and isinstance(v, str):
                    email = v.strip()
                    break
            if not email:
                skipped += 1
                continue
            if tag_ids or emails is not None:
                try:
                    validate_email(email)
                except ValidationError:
                    skipped += 1
                    continue
            key = email.lower()
            if key not in seen:
                name = ""
                for k in _SUB_NAME_KEYS:
                    v = sub.data.get(k, "")
                    if v and isinstance(v, str):
                        name = v.strip()
                        break
                program_name = sub.program.name if sub.program else ""
                # Pull custom token values from form data where available.
                custom_vals = {
                    tk: str(sub.data[tk])
                    for tk in custom_token_keys
                    if tk in sub.data and sub.data[tk]
                }
                seen[key] = {
                    "email": email,
                    "name": name,
                    "source": BroadcastRecipient.SOURCE_SUBMISSION,
                    "source_id": sub.id,
                    "merge_data": _merge_data_for(
                        name, email, program_name, school_name,
                        status=sub.status or "",
                        extra=custom_vals,
                    ),
                }
            # Display identity is separate from personalization and delivery identity.
            # Include every matched application even when addresses are deduplicated.
            student_name = sub.student_display_name()
            if student_name:
                seen[key].setdefault("students", []).append(student_name)
            if tag_ids or emails is not None:
                recipient = seen[key]
                merge = recipient["merge_data"]
                matched = merge.setdefault("_matched_students", [])
                if matched:
                    # A household receives one copy; never silently personalize it
                    # with an arbitrary child's program or custom field.
                    current = _merge_data_for(
                        next((sub.data[k].strip() for k in _SUB_NAME_KEYS if isinstance(sub.data.get(k), str) and sub.data[k].strip()), ""),
                        recipient["email"], sub.program.name if sub.program else "", school_name,
                        status=sub.status or "",
                        extra={tk: str(sub.data[tk]) for tk in custom_token_keys if sub.data.get(tk)},
                    )
                    for field in set(merge) | set(current):
                        if field not in {"_matched_students", "student_names"} and merge.get(field) != current.get(field):
                            merge[field] = ""
                    if not merge.get("first_name"):
                        merge["first_name"] = "there"
                    recipient["name"] = merge.get("full_name", "")
                matched.append({"id": sub.pk, "name": sub.student_display_name()})
                merge["student_names"] = ", ".join(item["name"] for item in matched)

    for recipient in seen.values():
        recipient["student_names"] = ", ".join(recipient.pop("students", []))
    return _adjust_recipients(school, list(seen.values()), edits), skipped


def _recipient_edits(school, filters):
    edits = {key: filters.get(key) or [] for key in ("extra_emails", "excluded_emails")}
    resend_id = filters.get("resend_id")
    if not any(edits.values()) and not resend_id:
        return {}
    if not school.features.student_tags_enabled:
        raise ValidationError("Recipient editing is not enabled for this school.")
    for key, values in edits.items():
        if not isinstance(values, list) or len(values) > 500:
            raise ValidationError("Choose at most 500 individual email addresses.")
        normalized = []
        for value in values:
            if not isinstance(value, str):
                raise ValidationError("Enter a valid email address.")
            value = value.strip().lower()
            validate_email(value)
            if value not in normalized:
                normalized.append(value)
        edits[key] = normalized
    if resend_id:
        try:
            edits["resend_id"] = int(resend_id)
        except (TypeError, ValueError):
            raise ValidationError("Choose a saved broadcast to resend.")
        original = get_object_or_404(_visible_broadcasts(school), pk=edits["resend_id"])
        if original.delivery_state != "complete":
            raise ValidationError("Check unresolved delivery results before sending another copy.")
    return edits


def _adjust_recipients(school, recipients, edits):
    if not edits:
        return recipients
    seen = {r["email"].strip().lower(): r for r in recipients}
    extras = edits.get("extra_emails", [])
    if extras:
        contacts, _ = _build_audience(school, school.features.leads_enabled, True, {}, {}, emails=extras)
        known = {r["email"].strip().lower(): r for r in contacts}
        for email in extras:
            seen.setdefault(email, known.get(email) or dict(
                email=email, name="", source="manual", source_id=None, student_names="",
                merge_data=_merge_data_for("", email, "", school.display_name or school.slug),
            ))
    excluded = set(edits.get("excluded_emails", []))
    return [r for key, r in seen.items() if key not in excluded]


def _validated_tag_filter(school, include_leads, include_submissions, filters):
    ids = filters.get("tags") or []
    if not ids:
        return {}
    form = BroadcastTagFilterForm({"tags": ids}, school=school)
    if not form.is_valid():
        raise ValidationError("A selected tag is unavailable. Select your audience again.")
    if include_leads or not include_submissions:
        raise ValidationError("Student tags apply to Submissions only. Deselect Leads to use tags.")
    tags = list(form.cleaned_data["tags"])
    # Keep the fixed matching rule in the historical snapshot and invalidate
    # previews of older drafts that used intersection matching.
    return {"tags": sorted(tag.pk for tag in tags), "tag_match": "any", "tag_labels": [tag.name for tag in tags]}


def _needs_leads(draft, source=None):
    if source == BroadcastRecipient.SOURCE_LEAD:
        return True
    filters = draft.get("submissions_filter") or {}
    return bool(draft.get("include_leads") or (draft.get("had_lead_access", True) and (
        filters.get("extra_emails") or filters.get("excluded_emails") or filters.get("resend_id"))))


def _school_draft(request, school):
    draft = request.session.get("broadcast_draft") or {}
    if draft.get("school_id") != school.pk:
        return {}
    if not school.features.leads_enabled and _needs_leads(draft):
        request.session.pop("broadcast_draft", None)
        return {}
    return draft


def _preview_fingerprint(draft, recipients):
    payload = json.dumps([draft, recipients], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _gate(request, school_slug):
    """Check access: feature flag + editor role. Returns school or raises."""
    school = _get_accessible_school_for_admin(request, school_slug)
    if not school.features.broadcast_enabled:
        raise Http404("Broadcast not available for this school")
    require_school_role(request, school, "editor")
    return school


# ── Views ─────────────────────────────────────────────────────────────────────

@login_required
@require_http_methods(["GET", "POST"])
def school_broadcast_view(request, school_slug):
    """Compose form + sent history."""
    school = _gate(request, school_slug)

    lead_statuses = LEAD_STATUS_CHOICES if school.features.leads_enabled else []
    lead_programs = _lead_programs_for_school(school) if school.features.leads_enabled else []
    sub_programs = _submission_programs_for_school(school)

    if request.method == "POST":
        # Stash form data in session and redirect to preview
        subject = request.POST.get("subject", "").strip()
        body = request.POST.get("body", "").strip()
        cc_email = request.POST.get("cc_email", "").strip()
        bcc_email = request.POST.get("bcc_email", "").strip()
        include_leads = "include_leads" in request.POST
        if include_leads and not school.features.leads_enabled:
            raise Http404
        include_submissions = "include_submissions" in request.POST
        leads_statuses = request.POST.getlist("leads_statuses")
        leads_programs = request.POST.getlist("leads_programs")
        sub_programs_sel = request.POST.getlist("sub_programs")

        errors = []
        submissions_filter = {"programs": sub_programs_sel, "tags": request.POST.getlist("sub_tags"),
                              "extra_emails": request.POST.getlist("extra_emails"),
                              "excluded_emails": request.POST.getlist("excluded_emails"),
                              "resend_id": request.POST.get("resend_id")}
        try:
            submissions_filter.update(_recipient_edits(school, submissions_filter))
            if any(email.lower() in submissions_filter.get("excluded_emails", []) for email in (cc_email, bcc_email) if email):
                raise ValidationError("An excluded address is still in CC or BCC. Remove it there before continuing.")
            submissions_filter.update(_validated_tag_filter(school, include_leads, include_submissions, submissions_filter))
        except ValidationError as exc:
            errors.extend(exc.messages)
        if not subject:
            errors.append("Subject is required.")
        if not body:
            errors.append("Message body is required.")
        if not include_leads and not include_submissions and not submissions_filter.get("extra_emails") and not submissions_filter.get("resend_id"):
            errors.append("Select at least one audience source (Leads or Submissions).")

        if errors:
            ctx = _school_admin_base_context(request, school, "broadcast")
            ctx.update(_merge_field_context(school))
            ctx.update({
                "lead_statuses": lead_statuses,
                "lead_programs": lead_programs,
                "sub_programs": sub_programs,
                "sent_broadcasts": _sent_broadcasts(school),
                "active_tab": "compose",
                "errors": errors,
                "form": {
                    "subject": subject, "body": body, "cc_email": cc_email, "bcc_email": bcc_email,
                    "include_leads": include_leads, "include_submissions": include_submissions,
                    "leads_statuses": leads_statuses, "leads_programs": leads_programs,
                    "sub_programs": sub_programs_sel,
                    "sub_tags": request.POST.getlist("sub_tags"),
                    "recipient_edits": {key: submissions_filter.get(key) for key in ("extra_emails", "excluded_emails", "resend_id")},
                    "leads_statuses_json": json.dumps(leads_statuses),
                    "leads_programs_json": json.dumps(leads_programs),
                    "sub_programs_json": json.dumps(sub_programs_sel),
                },
            })
            return render(request, "school_admin/broadcast.html", ctx)

        leads_filter = {"statuses": leads_statuses, "programs": leads_programs}
        request.session["broadcast_draft"] = {
            "school_id": school.pk,
            "had_lead_access": school.features.leads_enabled,
            "subject": subject,
            "body": body,
            "cc_email": cc_email,
            "bcc_email": bcc_email,
            "include_leads": include_leads,
            "include_submissions": include_submissions,
            "leads_filter": leads_filter,
            "submissions_filter": submissions_filter,
        }
        if submissions_filter.get("tags") or _recipient_edits(school, submissions_filter):
            request.session["broadcast_draft"]["send_key"] = str(uuid.uuid4())
        return redirect("school_broadcast_preview", school_slug=school_slug)

    active_tab = request.GET.get("tab", "compose")
    if active_tab not in ("compose", "sent"):
        active_tab = "compose"

    # Restore in-progress draft so "Edit message ← " repopulates the form.
    draft = _school_draft(request, school)
    lf = draft.get("leads_filter") or {}
    sf = draft.get("submissions_filter") or {}
    ls = lf.get("statuses") or []
    lp = lf.get("programs") or []
    sp = sf.get("programs") or []
    form_ctx = {
        "subject": draft.get("subject", ""),
        "body": draft.get("body", ""),
        "cc_email": draft.get("cc_email", ""),
        "bcc_email": draft.get("bcc_email", ""),
        "include_leads": draft.get("include_leads", False),
        "include_submissions": draft.get("include_submissions", False),
        "leads_statuses": ls,
        "leads_programs": lp,
        "sub_programs": sp,
        "sub_tags": [str(pk) for pk in sf.get("tags", [])],
        "recipient_edits": {key: sf.get(key) for key in ("extra_emails", "excluded_emails", "resend_id")},
        "leads_statuses_json": json.dumps(ls),
        "leads_programs_json": json.dumps(lp),
        "sub_programs_json": json.dumps(sp),
    }

    ctx = _school_admin_base_context(request, school, "broadcast")
    ctx.update(_merge_field_context(school))
    ctx.update({
        "lead_statuses": lead_statuses,
        "lead_programs": lead_programs,
        "sub_programs": sub_programs,
        "sent_broadcasts": _sent_broadcasts(school),
        "active_tab": active_tab,
        "errors": [],
        "form": form_ctx,
    })
    return render(request, "school_admin/broadcast.html", ctx)


@login_required
@require_http_methods(["GET", "POST"])
def school_broadcast_preview_view(request, school_slug):
    """Preview screen: shows recipient count + email body before sending."""
    school = _gate(request, school_slug)
    draft = _school_draft(request, school)

    if not draft:
        return redirect("school_broadcast", school_slug=school_slug)

    if draft.get("submissions_filter", {}).get("tags") and not draft.get("send_key"):
        draft["send_key"] = str(uuid.uuid4())
        request.session["broadcast_draft"] = draft

    try:
        # Revalidate at preview and send, including tags deleted since compose.
        draft["submissions_filter"].update(_validated_tag_filter(school, draft["include_leads"], draft["include_submissions"], draft["submissions_filter"]))
        recipients, skipped = _build_audience(school, draft["include_leads"], draft["include_submissions"], draft["leads_filter"], draft["submissions_filter"])
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("school_broadcast", school_slug=school_slug)

    fingerprint = _preview_fingerprint(draft, recipients)
    if request.method == "POST":
        if draft.get("send_key"):
            try:
                reviewed = signing.loads(request.POST.get("preview_token", ""), salt="broadcast-tags-preview", max_age=1800)
            except signing.BadSignature:
                reviewed = None
            if reviewed != fingerprint:
                messages.error(request, "The message or tagged audience changed. Review this preview again before sending.")
                return redirect("school_broadcast_preview", school_slug=school_slug)
        return _do_send(request, school, draft, school_slug, recipients, skipped)

    # Render preview using first recipient's merge data so tokens are substituted.
    preview_merge = recipients[0]["merge_data"] if recipients else {}
    preview_subject = _render_template(draft["subject"], preview_merge)
    preview_body = _render_template(draft["body"], preview_merge)

    # Pass merge data for up to 50 recipients so JS can re-render on dropdown change.
    preview_recipients = [
        {
            "name": r["name"],
            "email": r["email"],
            "merge_data": r.get("merge_data") or {},
            "subject": _render_template(draft["subject"], r["merge_data"]),
            "body": _render_template(draft["body"], r["merge_data"]),
        }
        for r in recipients[:50]
    ]

    ctx = _school_admin_base_context(request, school, "broadcast")
    ctx.update({
        "draft": draft,
        "recipients": recipients,
        "recipient_count": len(recipients),
        "skipped_count": skipped,
        "preview_subject": preview_subject,
        "preview_body": preview_body,
        "preview_recipient_name": recipients[0]["name"] if recipients else "",
        "preview_recipient_email": recipients[0]["email"] if recipients else "",
        "preview_recipients": preview_recipients,
        "preview_token": signing.dumps(fingerprint, salt="broadcast-tags-preview"),
    })
    return render(request, "school_admin/broadcast_preview.html", ctx)


def _do_send(request, school, draft, school_slug, recipients, skipped):

    if not school.allows_email():
        messages.error(request, "Email is disabled for this school. Nothing was sent.")
        return redirect("school_broadcast_preview", school_slug=school_slug)

    if not recipients:
        messages.error(request, "No recipients matched. Nothing was sent.")
        return redirect("school_broadcast_preview", school_slug=school_slug)

    if draft.get("send_key"):
        return _do_protected_send(request, school, draft, school_slug, recipients, skipped)

    sent_count = 0
    failed_count = 0
    recipient_rows = []

    started = timezone.now()
    for r in recipients:
        needs_leads = _needs_leads(draft, r["source"])
        if not delivery_allowed(school, event_at=started, broadcast=True, leads=needs_leads):
            recipient_rows.append({**r, "status": BroadcastRecipient.STATUS_SKIPPED})
            skipped += 1
            continue
        ok = _deliver_broadcast_recipient(request, school, draft, r["email"], r.get("merge_data") or {}, started, needs_leads)
        status = BroadcastRecipient.STATUS_SENT if ok else BroadcastRecipient.STATUS_FAILED
        if ok:
            sent_count += 1
        else:
            failed_count += 1
        recipient_rows.append({**r, "status": status})

    with transaction.atomic():
        bm = BroadcastMessage.objects.create(
            school=school,
            subject=draft["subject"],
            body=draft["body"],
            cc_email=draft.get("cc_email", ""),
            bcc_email=draft.get("bcc_email", ""),
            include_leads=draft["include_leads"],
            include_submissions=draft["include_submissions"],
            leads_filter=draft["leads_filter"],
            submissions_filter=draft["submissions_filter"],
            created_by=request.user,
            recipient_count=len(recipients),
            sent_count=sent_count,
            skipped_count=skipped,
            failed_count=failed_count,
        )
        BroadcastRecipient.objects.bulk_create([
            BroadcastRecipient(
                broadcast=bm,
                email=r["email"],
                name=r["name"],
                source=r["source"],
                source_id=r["source_id"],
                merge_data=r.get("merge_data") or {},
                status=r["status"],
            )
            for r in recipient_rows
        ])

    log_admin_audit(
        request=request,
        action="action",
        obj=bm,
        extra={
            "name": "broadcast_sent",
            "subject": draft["subject"][:200],
            "recipient_count": len(recipients),
            "sent_count": sent_count,
            "failed_count": failed_count,
            "skipped_count": skipped,
        },
    )

    del request.session["broadcast_draft"]
    messages.success(
        request,
        f"Broadcast sent to {sent_count} recipient{'s' if sent_count != 1 else ''}."
        + (f" {failed_count} failed." if failed_count else ""),
    )
    return redirect(reverse("school_broadcast", kwargs={"school_slug": school_slug}) + "?tab=sent")


def _deliver_broadcast_recipient(request, school, draft, email, merge, started, needs_leads):
    return send_admin_message(
        staff_request=request,
        leads=needs_leads,
        broadcast=True,
        event_at=started,
        to_email=email,
        subject=_render_template(draft["subject"], merge),
        message=_render_template(draft["body"], merge),
        school_name=school.display_name or school.slug,
        from_email=school.smtp_from_email or None,
        cc_email=draft.get("cc_email") or None,
        bcc_email=draft.get("bcc_email") or None,
        school=school,
    )


@transaction.atomic
def _reserve_broadcast(request, school, draft, recipients, skipped):
    # Commit the send identity and recipient snapshot before any SMTP side effect.
    # The unique key admits one sender even for simultaneous HTTP requests.
    bm, created = BroadcastMessage.objects.get_or_create(
        send_key=draft["send_key"],
        defaults=dict(
            school=school, created_by=request.user, subject=draft["subject"], body=draft["body"],
            cc_email=draft.get("cc_email", ""), bcc_email=draft.get("bcc_email", ""),
            include_leads=draft["include_leads"], include_submissions=draft["include_submissions"],
            leads_filter=draft["leads_filter"], submissions_filter=draft["submissions_filter"],
            recipient_count=len(recipients), skipped_count=skipped, delivery_state="started",
        ),
    )
    if bm.school_id != school.pk or bm.created_by_id != request.user.pk:
        raise Http404
    if created:
        BroadcastRecipient.objects.bulk_create([
            BroadcastRecipient(broadcast=bm, email=r["email"], name=r["name"], source=r["source"],
                               source_id=r["source_id"], merge_data=r.get("merge_data") or {},
                               status=BroadcastRecipient.STATUS_PENDING)
            for r in recipients
        ])
        log_admin_audit(request=request, action="action", obj=bm,
                        extra={"name": "broadcast_started", "recipient_count": len(recipients)})
    return bm, created


def _do_protected_send(request, school, draft, school_slug, recipients, skipped):
    bm, created = _reserve_broadcast(request, school, draft, recipients, skipped)
    if not created:
        messages.info(request, "This broadcast was already started. Check its delivery results; no additional emails were sent.")
    else:
        # SMTP cannot guarantee exactly-once delivery across a connection loss.
        # Persist uncertainty before attempting delivery and never retry it automatically.
        for recipient in bm.recipients.order_by("pk"):
            needs_leads = _needs_leads(draft, recipient.source)
            if not delivery_allowed(school, event_at=bm.sent_at, broadcast=True, leads=needs_leads):
                bm.delivery_state = "review"
                bm.save(update_fields=["delivery_state"])
                break
            BroadcastRecipient.objects.filter(pk=recipient.pk).update(status=BroadcastRecipient.STATUS_UNCONFIRMED)
            try:
                ok = _deliver_broadcast_recipient(
                    request, school, draft, recipient.email, recipient.merge_data, bm.sent_at, needs_leads)
            except Exception:
                logger.exception("Broadcast delivery interrupted: message=%s recipient=%s", bm.pk, recipient.pk)
                ok = False
            if not ok:
                bm.delivery_state = "review"
                bm.save(update_fields=["delivery_state"])
                break
            # Keep each confirmed outcome even if a later recipient or request fails.
            with transaction.atomic():
                BroadcastRecipient.objects.filter(pk=recipient.pk).update(status=BroadcastRecipient.STATUS_SENT)
                bm.sent_count += 1
                bm.save(update_fields=["sent_count"])
        else:
            bm.delivery_state = "complete"
            bm.save(update_fields=["delivery_state"])
        log_admin_audit(request=request, action="action", obj=bm, extra={
            "name": "broadcast_sent" if bm.delivery_state == "complete" else "broadcast_needs_review",
            "subject": bm.subject[:200], "recipient_count": bm.recipient_count,
            "sent_count": bm.sent_count, "failed_count": bm.failed_count, "skipped_count": skipped,
        })
        if bm.delivery_state == "complete":
            messages.success(request, f"Broadcast sent to {bm.sent_count} recipient{'s' if bm.sent_count != 1 else ''}.")
        else:
            messages.warning(request, "Delivery needs review. Check the recipient results before sending another copy.")
    if _school_draft(request, school).get("send_key") == draft["send_key"]:
        request.session.pop("broadcast_draft", None)
    return redirect(reverse("school_broadcast", kwargs={"school_slug": school_slug}) + "?tab=sent")


def _sent_broadcasts(school):
    return (
        _visible_broadcasts(school)
        .select_related("created_by")
        .prefetch_related("recipients")
        .order_by("-sent_at")[:50]
    )


@login_required
@require_http_methods(["POST"])
def school_broadcast_audience_api(request, school_slug):
    """Return JSON recipient list for the current filter state (used by live preview in compose)."""
    school = _gate(request, school_slug)

    include_leads = request.POST.get("include_leads") == "1"
    include_submissions = request.POST.get("include_submissions") == "1"
    leads_statuses = request.POST.getlist("leads_statuses")
    leads_programs = request.POST.getlist("leads_programs")
    sub_programs = request.POST.getlist("sub_programs")

    leads_filter = {"statuses": leads_statuses, "programs": leads_programs}
    submissions_filter = {"programs": sub_programs, "tags": request.POST.getlist("sub_tags"),
                          "extra_emails": request.POST.getlist("extra_emails"),
                          "excluded_emails": request.POST.getlist("excluded_emails"),
                          "resend_id": request.POST.get("resend_id")}

    try:
        recipients, skipped = _build_audience(school, include_leads, include_submissions, leads_filter, submissions_filter)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)

    return JsonResponse({
        "count": len(recipients),
        "skipped": skipped,
        "recipients": [
            {"name": r["name"], "email": r["email"], "source": r["source"], "student_names": r["student_names"]}
            for r in recipients[:50]
        ],
    })


@login_required
@require_http_methods(["GET"])
def school_broadcast_contacts_api(request, school_slug):
    school = _gate(request, school_slug)
    if not school.features.student_tags_enabled:
        raise Http404
    query = request.GET.get("q", "").strip()[:100]
    if len(query) < 2:
        return JsonResponse({"contacts": []})
    contacts, _ = _build_audience(school, school.features.leads_enabled, True, {}, {}, search=query)
    valid = []
    for r in contacts:
        try:
            validate_email(r["email"])
        except ValidationError:
            continue
        valid.append({key: r[key] for key in ("email", "name", "student_names")})
    return JsonResponse({"contacts": valid[:20]})


@login_required
@require_http_methods(["GET", "POST"])
def school_broadcast_detail_view(request, school_slug, broadcast_id):
    school = _gate(request, school_slug)
    if not school.features.student_tags_enabled:
        raise Http404
    item = get_object_or_404(_visible_broadcasts(school), pk=broadcast_id)
    if request.method == "POST":
        if request.POST.get("action") != "resend" or item.delivery_state != "complete":
            messages.error(request, "Check unresolved delivery results before sending another copy.")
            return redirect("school_broadcast_detail", school_slug=school_slug, broadcast_id=item.pk)
        request.session["broadcast_draft"] = {
            "school_id": school.pk, "subject": item.subject, "body": item.body,
            "had_lead_access": school.features.leads_enabled,
            "cc_email": item.cc_email, "bcc_email": item.bcc_email,
            "include_leads": False, "include_submissions": False, "leads_filter": {},
            "submissions_filter": {"resend_id": item.pk}, "send_key": str(uuid.uuid4()),
        }
        messages.info(request, "Review the message and previous recipients before sending another copy.")
        return redirect("school_broadcast", school_slug=school_slug)
    recipients = item.recipients.order_by("pk")
    recipient = recipients.filter(pk=request.GET.get("recipient")).first() if request.GET.get("recipient", "").isdigit() else None
    recipient = recipient or recipients.first()
    merge = recipient.merge_data if recipient else {}
    subject = _render_template(item.subject, merge)
    _, html = admin_message_bodies(message=_render_template(item.body, merge), school_name=school.display_name or school.slug, school=school)
    ctx = _school_admin_base_context(request, school, "broadcast")
    ctx.update(item=item, recipients=recipients, recipient=recipient,
               preview={"subject": subject, "html": html},
               metadata=[("Subject", subject), ("To", recipient.email if recipient else ""),
                         ("Status", recipient.get_status_display() if recipient else item.get_delivery_state_display()),
                         ("CC", item.cc_email or "-"), ("BCC", item.bcc_email or "-")])
    return render(request, "school_admin/broadcast_detail.html", ctx)
