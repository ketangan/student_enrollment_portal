"""Small operator-facing index of failures. Never persist log text or request data."""
import hashlib
import logging
import sys
import uuid
from contextvars import ContextVar

current_request = ContextVar("error_request", default=None)
_recording = ContextVar("recording_error", default=False)

BUSINESS = {
    "square_connection_needs_attention": "Square connection needs attention",
    "booking_delivery_failed": "Booking email could not be delivered",
    "booking_delivery_uncertain": "Booking email delivery is uncertain",
    "payment_notification_failed": "Payment alert could not be delivered",
    "school_email_failed": "School email could not be sent",
}


def _reference(record, exc_info):
    reference = getattr(record, "pontora_reference", None)
    exc = exc_info[1] if exc_info else None
    if not reference and exc is not None:
        reference = getattr(exc, "_pontora_reference", None)
    if not reference:
        reference = uuid.uuid4().hex
        if exc is not None:
            try:
                exc._pontora_reference = reference
            except (AttributeError, TypeError):
                pass
    return reference


def tag_sentry_event(event, hint):
    # Django can send an exception to Sentry before it emits the request log.
    event.setdefault("tags", {})["pontora_reference"] = _reference(hint.get("log_record"), hint.get("exc_info"))
    return event


def _context(record):
    from core.models import School
    from core.services.portal_environment import (current_environment, deployment_environment,
        request_environment, school_environment)

    request = getattr(record, "request", None) or current_request.get()
    env = request_environment(request) if request else deployment_environment()
    match = getattr(request, "resolver_match", None)
    kwargs = match.kwargs if match else {}
    slug = kwargs.get("school_slug") or (kwargs.get("slug") if match and match.view_name.startswith("ops_school") else None)
    school_id = getattr(record, "ops_school_id", None)
    school = None
    if school_id or slug:
        schools = School.objects.filter(is_demo=env == "demo") if env else School.objects.all()
        school = schools.filter(pk=school_id).first() if school_id else schools.filter(slug=slug).first()
        if not school and school_id:
            return None
    user = getattr(request, "user", None)
    return {
        "environment": school_environment(school) if school else env or current_environment.get(),
        "school": school,
        "screen": (match.view_name or "")[:150] if match else "",
        "actor_username": user.get_username() if user and user.is_authenticated else "",
    }


def _store(record):
    from django.db import transaction
    from django.utils import timezone
    from core.models import AdminAuditLog, OpsError

    with transaction.atomic():
        context = _context(record)
        if context is None:
            return
        code = getattr(record, "ops_code", "")
        source = f"{record.name}.{record.funcName}"[:200]
        exception = record.exc_info[0].__name__[:100] if record.exc_info and record.exc_info[0] else ""
        summary = BUSINESS.get(code, "Request failed" if record.name == "django.request" else "Application error")
        severity = "Critical" if record.levelno >= logging.CRITICAL or code == "square_connection_needs_attention" else "Error"
        school = context["school"]
        key = (context["environment"], school.pk if school else None, source, context["screen"], exception, summary)
        fingerprint = hashlib.sha256(repr(key).encode()).hexdigest()
        values = dict(context, summary=summary, source=source, severity=severity, exception_type=exception,
                      reference=record.pontora_reference, resolved_at=None, resolved_by="")
        group, created = OpsError.objects.select_for_update().get_or_create(fingerprint=fingerprint, defaults=values)
        if not created:
            OpsError.objects.filter(pk=group.pk).update(**values, occurrences=group.occurrences + 1, last_seen=timezone.now())
        if code in BUSINESS and school and not getattr(record, "ops_audited", False):
            AdminAuditLog.objects.create(
                action="action", actor_type="system", environment=context["environment"],
                model_label=getattr(record, "ops_model", "core.school"),
                object_id=str(getattr(record, "ops_object_id", school.pk)), object_repr=str(school),
                extra={"school_id": school.pk, "name": code, "error_reference": record.pontora_reference})


class ErrorHandler(logging.Handler):
    def handle(self, record):
        # No shared handler state. Never hold a logging lock while waiting for a DB row.
        filtered = self.filter(record)
        if filtered:
            self.emit(filtered if isinstance(filtered, logging.LogRecord) else record)
        return filtered

    def emit(self, record):
        if _recording.get():
            return
        token = _recording.set(True)
        try:
            record.pontora_reference = _reference(record, record.exc_info)
            _store(record)
        except Exception:
            # A broken database must not mask the original exception or log recursively.
            print("Ops error index unavailable", file=sys.stderr)
        finally:
            _recording.reset(token)
