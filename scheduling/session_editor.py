"""Opt-in editor orchestration over existing lesson planning and persistence."""
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .lesson_models import LessonOccurrence, LessonSeries
from .lessons import SlotCalendar, audit, digest, lesson_access, persist_series, plan_dates
from .session_editor_forms import SessionEditorForm
from .school_navigation import workflow_policy

SALT = "scheduling.session-editor.v1"


def require_editor(profile):
    if not profile.school.unified_program_catalog or not workflow_policy(profile.school)["session_editor"]:
        raise Http404


def occurrence_for(profile, pk):
    return get_object_or_404(LessonOccurrence.objects.select_related(
        "series__profile__school", "series__service__program", "series__teacher", "series__location",
        "series__room", "series__student__household", "student__household"), pk=pk, series__profile=profile)


def revision_token(user, profile, session_format, occurrence=None):
    return signing.dumps({"user": user.pk, "profile": profile.pk, "format": session_format,
        "occurrence": occurrence.pk if occurrence else None, "version": occurrence.version if occurrence else None,
        "key": str(uuid.uuid4())}, salt=SALT)


def plan(form):
    dates = form.dates()
    if not dates or len(dates) > 181:
        raise ValidationError("Choose between one and 181 session dates.")
    zone = ZoneInfo(form.cleaned_data['location'].timezone_name)
    calendar = SlotCalendar(form.cleaned_data, dates[0].replace(tzinfo=zone),
        (dates[-1] + timedelta(days=1)).replace(tzinfo=zone), [form.occurrence.pk] if form.occurrence else [])
    rows = plan_dates(form.cleaned_data, dates, calendar=calendar)
    gap = timedelta(minutes=form.cleaned_data["teacher"].buffer_minutes)
    for previous, row in zip(rows, rows[1:]):
        if row["starts_at"] < previous["ends_at"] + gap:
            raise ValidationError("The sessions overlap or leave too little time between lessons.")
    return rows


@transaction.atomic
def save(user, slug, session_format, data, pk=None):
    profile, _ = lesson_access(user, slug, "sessions.edit", locked=True)
    require_editor(profile)
    item = occurrence_for(profile, pk) if pk else None
    if item and session_format != ("trial" if item.is_trial_session else "private"):
        raise ValidationError("Keep this session's existing format.")
    try:
        signed = signing.loads(data.get("revision", ""), salt=SALT, max_age=7200)
        key = uuid.UUID(signed["key"])
        if (signed["user"], signed["profile"], signed["format"], signed["occurrence"]) != (user.pk, profile.pk, session_format, pk):
            raise ValueError
    except (signing.BadSignature, ValueError, KeyError, TypeError):
        raise ValidationError("This form expired. Reopen the session and try again.") from None
    payload = {key: data.getlist(key) if hasattr(data, "getlist") else data.get(key) for key in SessionEditorForm.base_fields}
    fingerprint = digest(payload)
    existing = LessonSeries.objects.filter(profile=profile, submission_key=key).first()
    if existing:
        if existing.submission_digest != fingerprint:
            raise ValidationError("This form was already saved with different details. Reopen the calendar.")
        return existing
    if item and (item.version != signed["version"] or item.state != "scheduled" or item.starts_at <= timezone.now()):
        raise ValidationError("This session changed or is no longer editable. Reopen it from the calendar.")
    form = SessionEditorForm(data, profile=profile, session_format=session_format, occurrence=item)
    if not form.is_valid():
        raise ValidationError([message for errors in form.errors.values() for message in errors])
    if form.cleaned_data.get("enrollment"):
        from core.services.school_permissions import get_school_membership
        from .session_students import assign_enrollment
        membership = get_school_membership(user, profile.school)
        if not user.is_superuser and (not membership or not membership.has_role("editor")):
            raise Http404
        form.cleaned_data["student"] = assign_enrollment(profile, form.cleaned_data["enrollment"], user,
            form.cleaned_data["service"].program)
    rows = plan(form)
    conflicts = [row for row in rows if row["state"] != "scheduled"]
    if conflicts:
        raise ValidationError([f'{row["starts_at"].date()}: {row["reason"]}' for row in conflicts[:10]])
    if item:
        from .appointments import source_booking
        from .credit_models import LessonCredit
        from .credits import validate_makeup_change
        validate_makeup_change(item, rows)
        from .trial_sessions import booking_for_occurrence
        trial_booking = booking_for_occurrence(item)
        if trial_booking and trial_booking.claim.state != 'confirmed':
            raise ValidationError("Resolve this session's checkout claim before changing its schedule.")
        protected = trial_booking or source_booking(item.series) or LessonCredit.objects.filter(used_occurrence=item).exists()
        if protected and (form.cleaned_data['service'].pk != item.series.service_id
                or (form.cleaned_data['student'].pk if form.cleaned_data['student'] else None) != item.assigned_student_id
                or form.cleaned_data['duration_minutes'] != item.series.snapshot['duration_minutes']):
            from .terminology import staff_message
            raise ValidationError(staff_message(profile.school, "Keep the existing student, program and duration for a paid or make-up lesson. You can change its date, time, teacher or room."))
    cleaned = {key: form.cleaned_data[key] for key in SERIES_FIELDS}
    series = persist_series(user, profile, cleaned, rows, key, fingerprint,
        session_format=item.series.session_format if item else session_format,
        predecessor=item.series if item else None, snapshot=item.series.snapshot if item else None)
    if item:
        item.state, item.replacement = "rescheduled", series.occurrences.get()
        item.reason = "Updated from Schedule"
        item.version += 1
        item.save(update_fields=["state", "replacement", "reason", "version"])
        from .credits import move_redemption
        from .appointments import save_change_notice
        move_redemption(user, item.pk, item.replacement, item.reason)
        save_change_notice(series, "Lesson rescheduled", item.replacement)
        audit(user, profile, series, "change", {"action": "session_edit", "original_occurrence": item.pk})
    return series


SERIES_FIELDS = ("student", "service", "teacher", "location", "room", "first_date", "last_date",
                    "start_time", "duration_minutes", "interval_weeks")
