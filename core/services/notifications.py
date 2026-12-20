# core/services/notifications.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import logging

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404, HttpRequest
from django.utils import timezone
from django.utils.html import escape
from django.urls import reverse

logger = logging.getLogger(__name__)


def event_allowed(preferences, since, event, event_at):
    if not isinstance(preferences, dict) or preferences.get(event) is not True or not isinstance(since, dict):
        return False
    if event not in since:
        return True
    try:
        return bool(event_at and event_at > datetime.fromisoformat(since[event]))
    except (TypeError, ValueError):
        return False


SUBMISSION_RECIPIENT_FIELDS = ("notification_to_emails", "notification_cc_emails", "notification_bcc_emails")


def delivery_allowed(school, *, event_at=None, leads=False, broadcast=False, event=None, staff_request=None,
                     recipient_fields=()):
    """Read current delivery permissions, not cached request or worker flags."""
    from core.models import School
    schools = School.objects.filter(pk=school.pk)
    if staff_request is not None:
        from django.contrib.auth import get_user_model
        from django.db.models import Exists
        from .school_permissions import require_school_role
        # A broadcast may outlive the sender's membership or platform access.
        actor = staff_request.user
        active = get_user_model().objects.filter(pk=actor.pk, is_active=True)
        if actor.is_superuser:
            active = active.filter(is_superuser=True)
        try:
            require_school_role(staff_request, school, "editor")
        except Http404:
            return False
        schools = schools.filter(Exists(active))
    current = schools.only("plan", "feature_flags", "email_notifications_since",
        "automatic_email_preferences", "automatic_email_since", *recipient_fields).first()
    # If routing changed during rendering, don't send to either the old or an unreviewed new list.
    if not current or any(getattr(school, key) != getattr(current, key) for key in recipient_fields):
        return False
    return bool(current.allows_email(event_at)
                and (not event or current.allows_notification(event, event_at))
                and (not leads or current.features.leads_enabled)
                and (not broadcast or current.features.broadcast_enabled))


def _send(message, school, *, leads=False, broadcast=False, event_at=None, event=None, staff_request=None,
          recipient_fields=()):
    if school is not None and not delivery_allowed(school, leads=leads, broadcast=broadcast, event_at=event_at,
                                                   event=event, staff_request=staff_request,
                                                   recipient_fields=recipient_fields):
        return False
    return message.send(fail_silently=False) == 1


def get_school_email_connection(school=None):
    """Return an email connection for the given school.

    If the school has SMTP configured (smtp_host set), opens a direct SMTP
    connection using the school's own credentials so emails arrive from their
    mail server.  Falls back to the global Resend backend otherwise.
    """
    timeout = getattr(settings, "EMAIL_TIMEOUT", 10)
    if school and getattr(school, "smtp_host", ""):
        from django.core.mail.backends.smtp import EmailBackend
        connection = EmailBackend(
            host=school.smtp_host,
            port=school.smtp_port or 587,
            username=school.smtp_username or "",
            password=school.smtp_password or "",
            use_tls=school.smtp_use_tls,
            timeout=timeout,
            fail_silently=False,
        )
    else:
        connection = get_connection(timeout=timeout)
    from core.services.portal_environment import deployment_environment
    if deployment_environment() == 'demo':
        from core.services.hosted_email import validate_connection
        validate_connection(connection)
    return connection


def _alert_smtp_failure(school) -> None:
    """Fire a one-time alert (max once per 24 h) to school owners when SMTP fails.

    Always sends via the global Resend connection — never through the broken
    school SMTP — so the alert actually reaches the owner.
    """
    if not school or not getattr(school, "smtp_host", ""):
        return

    from django.core.cache import cache
    cache_key = f"smtp_failure_alert:{school.pk}"
    if cache.get(cache_key):
        return

    try:
        from core.models import SchoolAdminMembership
        recipients = list(
            SchoolAdminMembership.objects.filter(school=school, role="owner")
            .values_list("user__email", flat=True)
        )
        recipients = [e for e in recipients if e]
    except Exception:
        return

    if not recipients:
        return

    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "")
    if not from_email:
        return

    settings_url = ""
    try:
        from core.services.url_builder import app_reverse
        settings_url = app_reverse(
            "school_settings", kwargs={"school_slug": school.slug}
        ) + "?tab=email"
    except Exception:
        pass

    school_name = school.display_name or school.slug
    subject = f"Action needed: email delivery issue — {school_name}"
    body = (
        f"Hi,\n\n"
        f"Pontora could not send an email on behalf of {school_name} "
        f"using your custom SMTP settings (host: {school.smtp_host}).\n\n"
        f"Your SMTP credentials may be incorrect or have expired. "
        f"Please review your email settings"
        + (f":\n{settings_url}" if settings_url else ".")
        + f"\n\nUntil this is resolved, emails to families may not be delivered.\n\n"
        f"— Pontora"
    )

    try:
        conn = get_connection()  # global Resend — bypass broken school SMTP
        EmailMessage(
            subject=subject,
            body=body,
            from_email=from_email,
            to=recipients,
            connection=conn,
        ).send(fail_silently=True)
        cache.set(cache_key, True, 60 * 60 * 24)
    except Exception:
        logger.exception("Failed to send SMTP failure alert for school %s", school.pk,
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})


# ----------------------------
# Helpers
# ----------------------------

def _split_emails(raw: str | None) -> List[str]:
    if not raw:
        return []
    parts = [p.strip() for p in raw.split(",")]
    return [p for p in parts if p]


def validate_email_list(raw: str) -> tuple[list[str], list[str]]:
    """
    Validate a comma-separated email list.
    Returns (valid_emails, invalid_emails).
    Empty input returns ([], []).
    """
    if not raw or not raw.strip():
        return [], []
    valid, invalid = [], []
    for addr in _split_emails(raw):
        try:
            validate_email(addr)
            valid.append(addr)
        except DjangoValidationError:
            invalid.append(addr)
    return valid, invalid


def _get_nested(d: dict, path: List[str], default=None):
    cur = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def _render_template(s: str, context: Dict[str, Any]) -> str:
    """
    Minimal safe template: replaces {{key}} occurrences.
    (No conditionals; MVP-only, intentionally simple.)
    """
    from core.services.email_content import render_tokens
    return render_tokens(s or "", context or {}, legacy=True)


def _format_submission_lines(submission_data: Dict[str, Any]) -> str:
    """
    Simple plaintext body: key: value lines.
    Keeps this MVP-friendly; later you can render sections/labels.
    """
    if not isinstance(submission_data, dict):
        return ""
    lines = []
    for k in sorted(submission_data.keys()):
        v = submission_data.get(k)
        if isinstance(v, list):
            v = ", ".join([str(x) for x in v])
        lines.append(f"{k}: {v}")
    return "\n".join(lines)

def _admin_url_for_submission(
    *, request: Optional[HttpRequest], submission_id: int | str, school=None
) -> str:
    from core.services.url_builder import app_url
    if school is not None:
        path = f"/schools/{school.slug}/admin/submissions/{submission_id}/"
    else:
        path = reverse("admin:core_submission_change", args=[submission_id])
    return app_url(path)


def _build_submission_email_subject(*, student_name: str, program: str) -> str:
    return f"New submission: {student_name}" + (f" ({program})" if program else "")


def _build_submission_email_bodies(
    *,
    submission_public_id: str,
    student_name: str,
    program: str,
    admin_url: str,
) -> Tuple[str, str]:
    # Plain text (fallback)
    text_body = "\n".join([
        "New submission received",
        f"Application ID: {submission_public_id}",
        f"Student: {student_name}",
        f"Program: {program}" if program else "",
        "",
        f"View in admin: {admin_url}",
        "",
        "— student_enrollment_portal",
    ])

    # HTML (nice link)
    html_body = f"""
    <p><strong>New submission received</strong></p>

    <p>
            <strong>Application ID:</strong> {escape(submission_public_id)}<br/>
      <strong>Student:</strong> {escape(student_name)}<br/>
      {f"<strong>Program:</strong> {escape(program)}<br/>" if program else ""}
    </p>

    <p>
      <a href="{admin_url}"
         target="_blank"
         style="
           display:inline-block;
           padding:10px 14px;
           background:#2563eb;
           color:#ffffff;
           text-decoration:none;
           border-radius:6px;
           font-weight:600;
         ">
        View submission in admin
      </a>
    </p>

    <hr/>
    <p style="color:#666;font-size:12px;">
      student_enrollment_portal
    </p>
    """
    return text_body, html_body

def _pick_program_label(submission_data: dict) -> str:
    # For now: keep it simple and stable
    val = (submission_data or {}).get("program_interest") or ""
    return str(val).strip()


def _collect_email_field_keys(config_raw: dict) -> List[str]:
    """
    Scans all form sections (single-form and multi-form) for fields of type=email.
    Returns an ordered list of keys: required fields first, then optional.
    """
    raw = config_raw or {}
    all_sections: List[dict] = []

    # Single-form
    single_form = raw.get("form") or {}
    if isinstance(single_form, dict):
        all_sections.extend(single_form.get("sections") or [])

    # Multi-form
    forms_dict = raw.get("forms") or {}
    if isinstance(forms_dict, dict):
        for form_data in forms_dict.values():
            if isinstance(form_data, dict):
                form_inner = form_data.get("form") or {}
                if isinstance(form_inner, dict):
                    all_sections.extend(form_inner.get("sections") or [])

    required_keys: List[str] = []
    optional_keys: List[str] = []

    for section in all_sections:
        for field in (section.get("fields") or []):
            if (field.get("type") or "").strip().lower() == "email":
                key = field.get("key")
                if key:
                    if field.get("required"):
                        required_keys.append(key)
                    else:
                        optional_keys.append(key)

    return required_keys + optional_keys


def _find_email_field_key(config_raw: dict) -> Optional[str]:
    """
    Returns the highest-priority email field key from YAML (required > optional),
    or None if no type=email field is declared.
    Used when building a submission that must be keyed to match the YAML's email field.
    """
    keys = _collect_email_field_keys(config_raw)
    return keys[0] if keys else None


def _find_applicant_email(submission_data: dict, config_raw: dict) -> Optional[str]:
    """
    Scans all form sections (single-form and multi-form) for fields of type=email.
    Prefers required fields over optional. Returns the first non-empty value found
    in submission_data, or None if no email field/value exists.
    """
    data = submission_data or {}
    for key in _collect_email_field_keys(config_raw):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()

    return None


def _build_confirmation_email_bodies(
    *,
    school_name: str,
    student_name: str,
    submission_public_id: str,
    response_time: str,
    custom_message: str,
    scheduling_url: str = "",
    scheduling_label: str = "Book a time",
    status_url: str = "",
) -> Tuple[str, str]:
    """Builds plain text and HTML bodies for the applicant confirmation email."""
    default_message = (
        f"Thanks for applying to {school_name}. "
        "We've received your application and will be in touch soon."
    )
    body_message = custom_message.strip() if custom_message.strip() else default_message

    # Plain text
    lines = [
        f"Hi {student_name}," if student_name else "Hi,",
        "",
        body_message,
        "",
        f"Application ID: {submission_public_id}",
    ]
    if response_time:
        lines.append(f"Expected response time: {response_time}")
    if status_url:
        lines += ["", f"Track your application status: {status_url}"]
    if scheduling_url:
        lines += ["", f"{scheduling_label}: {scheduling_url}"]
    lines += ["", f"— {school_name}"]
    text_body = "\n".join(lines)

    # HTML
    greeting = f"Hi {escape(student_name)}," if student_name else "Hi,"
    response_line = (
        f"<p><strong>Expected response time:</strong> {escape(response_time)}</p>"
        if response_time
        else ""
    )
    status_line = (
        f'<p><a href="{escape(status_url)}" style="color:#2563eb;font-weight:600;">'
        f"Track your application status →</a></p>"
        if status_url
        else ""
    )
    scheduling_line = (
        f'<p><a href="{escape(scheduling_url)}" style="color:#2563eb;font-weight:600;">'
        f"{escape(scheduling_label)}</a></p>"
        if scheduling_url
        else ""
    )
    html_body = f"""
    <div style="font-family:sans-serif;max-width:600px;width:100%;margin:0 auto;">
      <p>{greeting}</p>
      <p>{escape(body_message)}</p>
      <p>
        <strong>Application ID:</strong> {escape(submission_public_id)}
      </p>
      {response_line}
      {status_line}
      {scheduling_line}
      <hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0;"/>
      <p style="color:#666;font-size:12px;">{escape(school_name)}</p>
    </div>
    """
    return text_body, html_body


# ----------------------------
# Public API
# ----------------------------

@dataclass(frozen=True)
class ApplicantConfirmationConfig:
    from_email: str
    subject: str
    message: str  # empty string = use default message


def get_applicant_confirmation_config(config_raw: Dict[str, Any], *, wording_only=False) -> Optional["ApplicantConfirmationConfig"]:
    """
    Parses config_raw["success"]["notifications"]["applicant_confirmation"].
    Returns None if block is missing, enabled is falsy, or from_email cannot be resolved.
    """
    if not isinstance(config_raw, dict):
        return None

    block = _get_nested(config_raw, ["success", "notifications", "applicant_confirmation"], default=None)
    if not isinstance(block, dict):
        return None

    if not wording_only and not block.get("enabled"):
        return None

    from_email = (block.get("from_email") or "").strip() or getattr(settings, "DEFAULT_FROM_EMAIL", "")
    if not from_email:
        return None

    subject = (block.get("subject") or "").strip()
    message = (block.get("message") or "").strip()

    return ApplicantConfirmationConfig(
        from_email=from_email,
        subject=subject,
        message=message,
    )


def manual_confirmation_config(config_raw):
    """A staff send needs a configured template, not the automatic delivery preference."""
    cfg = get_applicant_confirmation_config(config_raw, wording_only=True)
    return cfg if cfg and (cfg.subject or cfg.message) else None


def send_applicant_confirmation_email(
    *,
    config_raw: Dict[str, Any],
    school_name: str,
    submission_public_id: str,
    student_name: str,
    submission_data: Dict[str, Any],
    status_url: str = "",
    school=None,
    staff_request=None,
    event_at=None,
) -> bool:
    """
    Sends a confirmation email to the applicant after successful submission.
    Returns True if sent, False if skipped or failed.
    """
    event_at = event_at or timezone.now()
    event = None if staff_request is not None else "application_reply"
    if school and event and not school.allows_notification(event, event_at):
        return False
    cfg = (manual_confirmation_config(config_raw) if staff_request is not None
           else get_applicant_confirmation_config(config_raw, wording_only=school is not None))
    if not cfg:
        return False

    applicant_email = _find_applicant_email(submission_data, config_raw)
    if not applicant_email:
        logger.warning(
            "applicant_confirmation enabled but no email field found in submission data"
        )
        return False

    response_time = str(
        _get_nested(config_raw, ["success", "response_time"], default="") or ""
    ).strip()

    scheduling_cfg = (config_raw.get("scheduling") or {}) if isinstance(config_raw, dict) else {}
    scheduling_url = (scheduling_cfg.get("url") or "").strip()
    scheduling_label = (scheduling_cfg.get("label") or "").strip() or "Book a time"

    template_context = {
        "student_name": student_name,
        "school_name": school_name,
        "application_id": submission_public_id,
        "response_time": response_time,
    }

    default_subject = f"We received your application to {school_name}"
    raw_subject = cfg.subject or default_subject
    subject = _render_template(raw_subject, template_context)

    custom_message = _render_template(cfg.message, template_context)
    text_body, html_body = _build_confirmation_email_bodies(
        school_name=school_name,
        student_name=student_name,
        submission_public_id=submission_public_id,
        response_time=response_time,
        custom_message=custom_message,
        scheduling_url=scheduling_url,
        scheduling_label=scheduling_label,
        status_url=status_url,
    )

    try:
        conn = get_school_email_connection(school)
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=cfg.from_email,
            to=[applicant_email],
            connection=conn,
        )
        msg.attach_alternative(html_body, "text/html")
        return _send(msg, school, event_at=event_at, event=event, staff_request=staff_request)

    except Exception:
        logger.exception("Failed to send applicant confirmation email",
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False


@dataclass(frozen=True)
class SubmissionEmailConfig:
    to: List[str]
    cc: List[str]
    bcc: List[str]
    from_email: str
    subject: str


def get_submission_email_config(config_raw: Dict[str, Any], school=None) -> Optional[SubmissionEmailConfig]:
    """
    Build the submission notification email config.

    Priority: School DB fields (notification_*_emails) → YAML submission_email block.
    When DB fields are set they fully override the YAML to/cc/bcc; from_email and
    subject still come from the YAML block (or sensible defaults).

    YAML shape (fallback):
      success:
        notifications:
          submission_email:
            to: "a@x.com, b@y.com"
            cc: ""
            bcc: ""
            from_email: "verified@sender.com"
            subject: "New submission: {{student_name}}"
    """
    config_raw = config_raw or {}
    block = _get_nested(config_raw, ["success", "notifications", "submission_email"], default=None)
    block = block if isinstance(block, dict) else {}

    from_email = (block.get("from_email") or "").strip() or getattr(settings, "DEFAULT_FROM_EMAIL", "")
    subject = (block.get("subject") or "New submission").strip()

    # DB fields take priority when the school record has them set.
    if school is not None:
        db_to = _split_emails(getattr(school, "notification_to_emails", "") or "")
        if db_to:
            db_cc = _split_emails(getattr(school, "notification_cc_emails", "") or "")
            db_bcc = _split_emails(getattr(school, "notification_bcc_emails", "") or "")
            return SubmissionEmailConfig(to=db_to, cc=db_cc, bcc=db_bcc, from_email=from_email, subject=subject)

    # Fall back to YAML.
    to_list = _split_emails(block.get("to"))
    if not to_list:
        return None

    return SubmissionEmailConfig(
        to=to_list,
        cc=_split_emails(block.get("cc")),
        bcc=_split_emails(block.get("bcc")),
        from_email=from_email,
        subject=subject,
    )


def send_resume_link_email(*, draft, school, request=None, leads=False, automatic=False, event_at=None) -> bool:
    """
    Email the applicant their magic resume link.
    Returns True if sent, False if skipped (no email) or failed.
    Uses DEFAULT_FROM_EMAIL — same Resend config used across the app.
    """
    event_at = event_at or timezone.now()
    event = "draft_link" if automatic else None
    if leads and request is None:
        return False
    if not draft.email or draft.school_id != school.pk or event and not school.allows_notification(event, event_at):
        return False

    from core.services.url_builder import request_reverse
    resume_url = request_reverse(request, "apply_resume", args=[school.slug, draft.token])
    school_name = school.display_name or school.slug
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "")
    if not from_email:
        logger.warning("send_resume_link_email: DEFAULT_FROM_EMAIL not configured; skipping")
        return False

    subject = f"Continue your application to {school_name}"
    body = (
        f"Hi,\n\n"
        f"You saved your application to {school_name}. "
        f"Click the link below to continue where you left off:\n\n"
        f"{resume_url}\n\n"
        f"This link expires in 7 days.\n\n"
        f"If you did not request this email, you can ignore it.\n\n"
        f"— {school_name}"
    )
    try:
        conn = get_school_email_connection(school)
        msg = EmailMessage(subject, body, from_email, [draft.email], connection=conn)
        return _send(msg, school, leads=leads, event_at=event_at, event=event,
                     staff_request=request if leads else None)
    except Exception:
        logger.exception("Failed to send resume link email",
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False


def send_status_link_email(*, to_email: str, status_url: str, school_name: str, school, staff_request) -> bool:
    """
    Email the parent a link to their application's family status page.
    Returns True if sent, False if skipped or failed.
    """
    started = timezone.now()
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "")
    if not from_email:
        logger.warning("send_status_link_email: DEFAULT_FROM_EMAIL not configured; skipping")
        return False

    subject = f"Your application status — {school_name}"
    body = (
        f"Hi,\n\n"
        f"You can check the status of your application to {school_name} at the link below:\n\n"
        f"{status_url}\n\n"
        f"— {school_name}"
    )
    try:
        conn = get_school_email_connection(school)
        msg = EmailMessage(subject, body, from_email, [to_email], connection=conn)
        return _send(msg, school, event_at=started, staff_request=staff_request)
    except Exception:
        logger.exception("Failed to send status link email",
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False


def send_submission_notification_email(
    *,
    request: Optional[HttpRequest],
    config_raw: Dict[str, Any],
    school_name: str,
    submission_id: int | str,
    submission_public_id: str,
    student_name: str,
    submission_data: Dict[str, Any],
    school=None,
    manual=False,
    event_at=None,
) -> bool:
    """
    Sends email notification on new submission.
    Returns True if email sent, False if skipped or failed.
    """
    event_at = event_at or timezone.now()
    event = None if manual else "application_alert"
    if school and event and not school.allows_notification(event, event_at):
        return False
    cfg = get_submission_email_config(config_raw, school=school)
    if not cfg:
        return False

    program = _pick_program_label(submission_data)
    admin_url = _admin_url_for_submission(request=request, submission_id=submission_id, school=school)
    raw_subject = cfg.subject or _build_submission_email_subject(student_name=student_name, program=program)
    subject = _render_template(raw_subject, {"student_name": student_name, "program": program})
    text_body, html_body = _build_submission_email_bodies(
        submission_public_id=submission_public_id,
        student_name=student_name,
        program=program,
        admin_url=admin_url,
    )

    try:
        conn = get_school_email_connection(school)

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=cfg.from_email,
            to=cfg.to,
            cc=cfg.cc,
            bcc=cfg.bcc,
            connection=conn,
        )
        msg.attach_alternative(html_body, "text/html")
        return _send(msg, school, event_at=event_at, event=event, recipient_fields=SUBMISSION_RECIPIENT_FIELDS)

    except Exception:
        logger.exception("Failed to send submission notification email",
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False



def _resolve_from_email(config_raw: dict) -> str:
    """
    Returns the school-configured from_email (from YAML applicant_confirmation block)
    or falls back to settings.DEFAULT_FROM_EMAIL.
    """
    candidate = _get_nested(
        config_raw,
        ["success", "notifications", "applicant_confirmation", "from_email"],
        default="",
    )
    if candidate and isinstance(candidate, str) and candidate.strip():
        return candidate.strip()
    return getattr(settings, "DEFAULT_FROM_EMAIL", "")



def admin_message_bodies(*, message, school_name, school=None, is_html=False, preview=False):
    from core.services.email_branding import brand, enabled, presentation
    from core.services.email_content import preview_html
    from django.utils.html import strip_tags as _strip_tags

    if enabled(school):
        body = message if is_html else '<p>' + escape(message).replace('\n', '<br>') + '</p>'
        return presentation(body, brand(school), preview=preview)
    safe_school = escape(school_name)
    if is_html:
        text_body = f"{_strip_tags(message)}\n\n\u2014 {school_name}"
        content = preview_html(message) if preview else message
        content = f'<div style="font-size:15px;line-height:1.6;">{content}</div>'
    else:
        text_body = f"{message}\n\n\u2014 {school_name}"
        content = ''.join(
            f'<p style="font-size:15px;line-height:1.6;margin:0 0 12px;">{p.replace(chr(10), "<br>")}</p>'
            for p in escape(message).split('\n\n') if p.strip()
        )
    return text_body, (
        '<div style="font-family:sans-serif;max-width:600px;margin:0 auto;padding:24px;">'
        f'{content}<hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0;">'
        f'<p style="font-size:13px;color:#64748b;">{safe_school}</p></div>'
    )


def send_admin_message(
    *,
    to_email: str,
    subject: str,
    message: str,
    school_name: str,
    from_email: str | None = None,
    cc_email: str | None = None,
    bcc_email: str | None = None,
    is_html: bool = False,
    school=None,
    leads=False,
    broadcast=False,
    event_at=None,
    event=None,
    staff_request=None,
) -> bool:
    """
    Sends a one-off admin-composed message to a family member.
    When is_html=True the message is treated as trusted HTML (from the template
    editor) \u2014 it is embedded directly rather than escaped.
    Returns True on success, False on failure (exception is logged).
    """
    sender = from_email or getattr(settings, "DEFAULT_FROM_EMAIL", "")
    event_at = event_at or timezone.now()
    if school and not school.allows_email(event_at):
        return False
    text_body, html_body = admin_message_bodies(
        message=message, school_name=school_name, school=school, is_html=is_html,
    )

    try:
        conn = get_school_email_connection(school)
        cc = [cc_email] if cc_email else []
        bcc = [bcc_email] if bcc_email else []
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=sender,
            to=[to_email],
            cc=cc,
            bcc=bcc,
            connection=conn,
        )
        msg.attach_alternative(html_body, "text/html")
        return _send(msg, school, leads=leads, broadcast=broadcast, event_at=event_at, event=event,
                     staff_request=staff_request,
                     recipient_fields=("notification_to_emails",) if event in {"schedule_alert", "playdate_alert"} else ())
    except Exception:
        logger.exception("Failed to send admin message",
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False


# ── Lead intake notifications ─────────────────────────────────────────────────

def send_lead_admin_notification(
    *, school, lead, config_raw: Dict[str, Any], lead_cfg: Dict[str, Any] | None = None, event_at=None
) -> bool:
    """
    Notify the school admin when a new lead arrives via the public form or webhook.
    Use the school's inquiry override, then named form, general lead and submission defaults.
    Never inherit a school application override or its copied recipients.

    lead_cfg: pre-parsed config dict from get_lead_form_config(). When provided,
    used directly so named-variant context (form_title, notify_to) is included.
    Never raises — caller must not let this block lead creation.
    """
    raw = config_raw or {}
    event_at = event_at or timezone.now()
    if (not school or lead.school_id != school.pk or not school.features.leads_enabled
            or not school.allows_notification("inquiry_alert", event_at)):
        return False
    cfg = lead_cfg or {}

    recipients = _split_emails(school.leads_notify_to_emails)
    if not recipients:
        for destination in (cfg.get("notify_to"), (raw.get("leads") or {}).get("notify_to"),
                            _get_nested(raw, ["success", "notifications", "submission_email", "to"])):
            recipients = _split_emails(destination)
            if recipients:
                break
    if not recipients:
        return False

    form_title = (cfg.get("form_title") or "").strip()
    category = (cfg.get("category") or "lead").strip()
    from_email = _resolve_from_email(raw)
    school_name = escape(school.display_name or school.slug)
    program = escape(lead.interested_in_label or "")
    admin_path = f"/schools/{school.slug}/admin/leads/{lead.id}/"

    # Subject reflects the form type so Emily knows what she's looking at
    if form_title and form_title != "Request Information":
        subject = f"{form_title}: {lead.name}"
    else:
        subject = f"New inquiry: {lead.name}" + (f" — {lead.interested_in_label}" if lead.interested_in_label else "")

    form_line = f"Form: {escape(form_title)} [{escape(lead.form_key)}]" if lead.form_key else ""
    category_line = f"Category: {escape(category)}" if category != "lead" else ""

    text_body = "\n".join(filter(None, [
        form_title or "New lead received",
        f"Name: {lead.name}",
        f"Email: {lead.email}",
        f"Phone: {lead.phone}" if lead.phone else "",
        f"Program: {lead.interested_in_label}" if lead.interested_in_label else "",
        form_line,
        category_line,
        f"Source: {lead.source}",
        "",
        f"View lead: {admin_path}",
        "",
        "— Pontora",
    ]))
    html_body = f"""
    <p><strong>{escape(form_title) if form_title else "New lead received"}</strong></p>
    <p>
      <strong>Name:</strong> {escape(lead.name)}<br/>
      <strong>Email:</strong> {escape(lead.email)}<br/>
      {"<strong>Phone:</strong> " + escape(lead.phone) + "<br/>" if lead.phone else ""}
      {"<strong>Program:</strong> " + program + "<br/>" if program else ""}
      {"<strong>Form:</strong> " + escape(form_title) + " [" + escape(lead.form_key) + "]<br/>" if lead.form_key else ""}
      {"<strong>Category:</strong> " + escape(category) + "<br/>" if category != "lead" else ""}
      <strong>Source:</strong> {escape(lead.source)}<br/>
    </p>
    <p>
      <a href="{admin_path}"
         style="display:inline-block;padding:8px 14px;background:#2563eb;color:#fff;
                text-decoration:none;border-radius:6px;font-weight:600;">
        View in admin
      </a>
    </p>
    <hr/><p style="color:#666;font-size:12px;">Pontora &mdash; {school_name}</p>
    """
    try:
        conn = get_school_email_connection(school)
        msg = EmailMultiAlternatives(subject, text_body, from_email, recipients, connection=conn)
        msg.attach_alternative(html_body, "text/html")
        return _send(msg, school, leads=True, event_at=event_at, event="inquiry_alert",
                     recipient_fields=("leads_notify_to_emails",))
    except Exception:
        logger.exception("Non-blocking: lead admin notification failed for lead %s", lead.pk,
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False


def send_lead_confirmation(
    *, lead, school_name: str, config_raw: Dict[str, Any], school=None,
    lead_cfg: Dict[str, Any] | None = None, event_at=None,
) -> bool:
    """
    Send a confirmation email to the lead contact.
    Named forms supply wording; the school preference controls delivery.
    Never raises — caller must not let this block lead creation.
    """
    if not lead.email:
        return False
    raw = config_raw or {}
    cfg = lead_cfg or (raw.get("leads") or {})

    school = school or lead.school
    event_at = event_at or timezone.now()
    if lead.school_id != school.pk or not school.allows_notification("inquiry_reply", event_at):
        return False

    from_email = _resolve_from_email(raw)
    success_message = (cfg.get("success_message") or "").strip() or f"Thanks for your interest in {school_name}! We'll follow up soon."
    subject = (cfg.get("confirmation_subject") or "").strip() or f"We received your request — {school_name}"

    text_body = f"Hi {lead.name},\n\n{success_message}\n\n— {school_name}"
    html_body = f"""
    <p>Hi {escape(lead.name)},</p>
    <p>{escape(success_message)}</p>
    <p>— {escape(school_name)}</p>
    <hr/><p style="color:#666;font-size:12px;">Pontora</p>
    """
    try:
        conn = get_school_email_connection(school)
        msg = EmailMultiAlternatives(subject, text_body, from_email, [lead.email], connection=conn)
        msg.attach_alternative(html_body, "text/html")
        return _send(msg, school, event_at=event_at, event="inquiry_reply")
    except Exception:
        logger.exception("Non-blocking: lead confirmation failed for lead %s", lead.pk,
                         extra={"ops_code": "school_email_failed", "ops_school_id": getattr(school, "pk", None)})
        _alert_smtp_failure(school)
        return False
