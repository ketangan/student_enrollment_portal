"""Tenant-locked lesson planning with persisted dates, not inferred paid entitlements."""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from dateutil.rrule import WEEKLY, rrule
from dateutil.tz import datetime_ambiguous, datetime_exists
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.models import AdminAuditLog
from .access import require_access
from .editing import protect_edit
from .lesson_forms import SETUP_FORMS, SeriesForm
from .lesson_models import (LessonAvailability, LessonClosure, LessonHousehold, LessonOccurrence,
                            LessonSeries, LessonService, LessonStudent, LessonTeacher)
from .models import Location, ReservationOccurrence, Room, SchedulingProfile, Session, SchedulingMembership, VisitSlot

TOKEN_SALT = "scheduling.lesson-preview.v1"


def current_occurrences(series):
    """Resolve each original lesson to its latest time, retaining its history in storage."""
    records = LessonOccurrence.objects.filter(series__profile_id=series.profile_id).select_related(
        "series", "issued_credit", "redeemed_credit", "cancellation")
    rows = list(records.filter(series=series))
    seen = {row.pk for row in rows}
    while pending := {row.replacement_id for row in rows if row.replacement_id and row.replacement_id not in seen}:
        replacements = records.in_bulk(pending)
        seen.update(pending)
        rows = [replacements.get(row.replacement_id, row) for row in rows]
    return sorted({row.pk: row for row in rows}.values(), key=lambda row: (row.starts_at, row.pk))


def lesson_access(user, slug, permission="workspace.view", locked=False):
    profile, role = require_access(user, slug, permission, capability="lessons")
    if locked:
        SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
        profile, role = require_access(user, slug, permission, capability="lessons")
    if not profile.lessons_enabled:
        raise Http404("Page not found")
    return profile, role


def lesson_records(profile, kind):
    models = {"services": (LessonService, "profile"), "teachers": (LessonTeacher, "profile"),
              "households": (LessonHousehold, "profile"), "students": (LessonStudent, "household__profile"),
              "availability": (LessonAvailability, "location__profile"), "closures": (LessonClosure, "location__profile")}
    if kind not in models:
        raise Http404("Page not found")
    model, path = models[kind]
    return model.objects.filter(**{path: profile})


def setup_form(profile, kind, data=None, pk=None):
    from . import program_catalog
    if kind == "services" and program_catalog.enabled(profile):
        raise Http404("Manage programs in Forms settings.")
    if kind in {"households", "students"}:
        from .school_navigation import require_optional_feature
        require_optional_feature(profile, "family_management")
    if kind == "availability":
        from .school_navigation import workflow_policy, navigation_policy
        if navigation_policy(profile.school)['simplified'] and not workflow_policy(profile.school)['teacher_self_service']:
            from .weekday_availability import weekday_form
            return weekday_form(profile, data=data, pk=pk)
        if workflow_policy(profile.school)["teacher_self_service"]:
            from .teacher_availability import availability_form
            return availability_form(profile, data=data, pk=pk)
    objects = lesson_records(profile, kind)
    instance = get_object_or_404(objects, pk=pk) if pk else objects.model()
    if hasattr(instance, "profile_id"):
        instance.profile = profile
    form = SETUP_FORMS[kind](data, instance=instance)
    from .terminology import label_teacher_field, staff_terms
    label_teacher_field(form, profile.school)
    if kind == "closures":
        terms = staff_terms(profile.school)
        form.fields["teacher"].label = f"{terms['singular']} (blank means all {terms['plural_lower']})"
    if kind == "teachers":
        program_catalog.teacher_programs(form, profile)
    for field, model, path in [("services", LessonService, "profile"), ("teacher", LessonTeacher, "profile"),
                                ("location", Location, "profile"), ("household", LessonHousehold, "profile"),
                                ("booking_host", SchedulingMembership, "profile")]:
        if field in form.fields:
            form.fields[field].queryset = model.objects.filter(**{path: profile})
    frozen = []
    # Teacher gaps are defaults for new bookings. Conflict checks also honor the
    # immutable gaps saved on existing series, so changing defaults is safe.
    if pk and kind == "students" and LessonSeries.objects.filter(student=instance).exists():
        frozen = ["household"]
    if pk and kind == "availability" and (LessonSeries.objects.filter(teacher=instance.teacher, location=instance.location).exists()
            or Session.objects.filter(teacher=instance.teacher, offering__location=instance.location).exists()):
        frozen = list(form.fields)
    for field in frozen:
        form.fields[field].disabled = True
    return protect_edit(form, profile)


def audit(user, profile, instance, action, details, *, actor_type="unknown"):
    AdminAuditLog.objects.create(actor=user, actor_type=actor_type, action=action, model_label=instance._meta.label_lower,
        object_id=str(instance.pk), object_repr=str(instance.pk), changes=details,
        extra={"scheduling_profile_id": profile.pk})


@transaction.atomic
def save_lesson_setup(user, slug, kind, data, pk=None):
    profile, _ = lesson_access(user, slug, "setup.edit", locked=True)
    if kind == "availability":
        from .school_navigation import workflow_policy, navigation_policy
        if navigation_policy(profile.school)['simplified'] and not workflow_policy(profile.school)['teacher_self_service']:
            from .weekday_availability import save_weekdays
            return save_weekdays(user, slug, data, pk)
        if workflow_policy(profile.school)["teacher_self_service"]:
            from .teacher_availability import save_availability
            return save_availability(user, profile, data=data, pk=pk)
    form = setup_form(profile, kind, data, pk)
    previous_login = form.instance.login_user_id if kind == "teachers" else None
    if form.is_valid():
        if kind == "teachers" and form.instance.login_user_id not in (None, previous_login):
            # Serialize a new affiliation with both team editors, even across schools.
            get_object_or_404(
                get_user_model().objects.select_for_update().only("pk"),
                pk=form.instance.login_user_id, username=form.cleaned_data["login_username"], is_active=True,
            )
        try:
            form.instance.full_clean()
            if kind == "closures":
                closure = form.instance
                zone = ZoneInfo(closure.location.timezone_name)
                start = local_datetime(closure.first_date, datetime.min.time(), zone)
                end = local_datetime(closure.last_date + timedelta(days=1), datetime.min.time(), zone)
                affected = LessonOccurrence.objects.filter(state="scheduled", series__location=closure.location,
                    starts_at__lt=end, ends_at__gt=start)
                if closure.teacher_id:
                    affected = affected.filter(series__teacher=closure.teacher)
                if affected.exists():
                    raise ValidationError("Scheduled lessons fall within this closure. Cancel or move them explicitly first.")
                from .group_lessons import validate_class_closure
                validate_class_closure(closure, start, end)
                from .visit_resources import apply_visit_closure
                apply_visit_closure(closure, start, end)
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        else:
            instance = form.save()
            details = {"fields": sorted(form.changed_data)}
            if kind == "teachers" and instance.login_user_id != previous_login:
                details["login_user"] = {"from": previous_login, "to": instance.login_user_id}
            audit(user, profile, instance, "change" if pk else "add", details)
    return form


def local_datetime(day, clock, zone):
    value = datetime.combine(day, clock, tzinfo=zone)
    if not datetime_exists(value) or datetime_ambiguous(value):
        raise ValidationError(f"{day} at {clock:%H:%M} is ambiguous or does not exist because of a clock change. Choose another time.")
    return value.astimezone(dt_timezone.utc)


def scheduled_lessons():
    return LessonOccurrence.objects.filter(state="scheduled")


def capacity_lessons():
    from core.payments.models import PaymentAttempt
    return LessonOccurrence.objects.filter(Q(state="scheduled") | Q(state='review', trial_claims__state='review') | (
        Q(state="held") & (Q(series__self_bookings__claim__isnull=True, series__self_bookings__hold_until__gt=timezone.now()) |
        Q(series__self_bookings__claim__isnull=True, series__self_bookings__order__attempts__state__in=PaymentAttempt.ACTIVE) |
        Q(trial_claims__state__in=['held', 'review'])))).distinct()


def validate_lesson_room(room_id, start, end):
    if room_id and capacity_lessons().filter(series__room_id=room_id, starts_at__lt=end, ends_at__gt=start).exists():
        raise ValidationError("This room has a scheduled lesson at that time.")


class SlotCalendar:
    """Bounded conflict snapshot shared by staff checks and a day's public slots."""
    def __init__(self, data, start, end, exclude_ids=(), exclude_session_ids=()):
        from .reservations import active_claims, studio_claims
        teacher, student, room = (data[k] for k in ["teacher", "student", "room"])
        from .room_policy import validate_room, policy as room_policy
        self.room_hours = room_policy(teacher.profile) if room else None
        self.room_error = ''
        try:
            validate_room(teacher.profile, room, data.get('service'))
        except ValidationError as exc:
            self.room_error = ' '.join(exc.messages)
        zone = ZoneInfo(data["location"].timezone_name)
        self.windows = list(teacher.availability.filter(location=data["location"])
            .filter(Q(effective_from=None) | Q(effective_from__lte=end.astimezone(zone).date()))
            .filter(Q(effective_until=None) | Q(effective_until__gte=start.astimezone(zone).date())))
        self.closures = list(LessonClosure.objects.filter(location=data["location"]).filter(Q(teacher=teacher) | Q(teacher=None)))
        # Include historical buffer snapshots, not only the teacher's current value.
        gap = timedelta(minutes=240)
        relevant = Q(series__teacher=teacher)
        if student is not None:
            relevant |= Q(series__student=student) | Q(student=student, series__session_format="trial")
        if room:
            relevant |= Q(series__room=room)
        self.lessons = list(capacity_lessons().filter(relevant, series__profile=teacher.profile,
            starts_at__lt=end+gap, ends_at__gt=start-gap).exclude(pk__in=exclude_ids).select_related("series"))
        from .group_lessons import occupied_classes
        from .capabilities import has_capability
        self.classes = list(occupied_classes().filter(teacher=teacher,
            starts_at__lt=end+gap, ends_at__gt=start-gap).exclude(pk__in=exclude_session_ids)
            .select_related("offering")) if has_capability(teacher.profile, "group_lessons") else []
        self.sessions, self.claims = [], []
        self.student_classes = []
        if student is not None and not room:
            self.student_classes = list(active_claims().filter(profile=teacher.profile,
                workshop_request__participants__student=student, starts_at__lt=end, ends_at__gt=start
            ).exclude(session_id__in=exclude_session_ids).values_list("starts_at", "ends_at"))
        studio_windows = list(studio_claims(data["location"].pk, start, end).values_list("starts_at", "ends_at"))
        self.visits = list(VisitSlot.objects.filter(host_id=teacher.booking_host_id, session__is_published=True,
            session__starts_at__lt=end+gap, session__ends_at__gt=start-gap).select_related("session", "program__offering")) if teacher.booking_host_id else []
        if room:
            filters = dict(room=room, starts_at__lt=end, ends_at__gt=start)
            self.sessions = list(Session.objects.filter(is_published=True, **filters).exclude(pk__in=exclude_session_ids).values_list("starts_at", "ends_at"))
            claims = active_claims()
            if student is not None:
                from django.db.models import Exists, OuterRef
                from .models import RequestParticipant
                roster = RequestParticipant.objects.filter(request_id=OuterRef('workshop_request_id'), student=student)
                relevant_claims = claims.filter(profile=teacher.profile, starts_at__lt=end, ends_at__gt=start
                    ).annotate(student_booked=Exists(roster)).filter(Q(room=room) | Q(student_booked=True)
                    ).exclude(session_id__in=exclude_session_ids)
                for a, b, room_id, booked in relevant_claims.values_list('starts_at', 'ends_at', 'room_id', 'student_booked'):
                    if room_id == room.pk:
                        self.claims.append((a, b))
                    if booked:
                        self.student_classes.append((a, b))
            else:
                self.claims = list(claims.filter(**filters).exclude(session_id__in=exclude_session_ids).values_list("starts_at", "ends_at"))
            self.claims += list(ReservationOccurrence.objects.filter(reservation__in=claims, **filters).values_list("starts_at", "ends_at"))
        self.claims += studio_windows

    def conflict(self, data, start, end):
        teacher, student, room, location = (data[k] for k in ["teacher", "student", "room", "location"])
        from .terminology import staff_message
        if self.room_error:
            return self.room_error
        if any(a < end and b > start for a, b in self.student_classes):
            return "Student already has a group session at this time."
        from .room_policy import time_error
        room_time_error = time_error(self.room_hours, location, start, end)
        if room_time_error:
            return room_time_error
        from .group_lessons import class_conflict
        reason = class_conflict(teacher, location, start, end, self.classes)
        if reason:
            return reason
        for visit in self.visits:
            gap = teacher.buffer_minutes
            if visit.program.offering.location_id != location.pk:
                gap = max(gap, teacher.travel_minutes)
            if visit.session.starts_at < end+timedelta(minutes=gap) and visit.session.ends_at+timedelta(minutes=gap) > start:
                return staff_message(teacher.profile.school, "Teacher is hosting a visit, including the required gap.")
        for item in self.lessons:
            previous = item.series
            if previous.teacher_id == teacher.pk:
                minutes = max(teacher.buffer_minutes, previous.snapshot["buffer_minutes"])
                if previous.location_id != location.pk:
                    minutes = max(minutes, teacher.travel_minutes, previous.snapshot["travel_minutes"])
                if item.starts_at < end+timedelta(minutes=minutes) and item.ends_at+timedelta(minutes=minutes) > start:
                    return staff_message(teacher.profile.school, "Teacher already scheduled, including the required gap.")
            if item.starts_at < end and item.ends_at > start:
                if student is not None and item.assigned_student_id == student.pk:
                    return "Student already has a lesson at this time."
                if room and previous.room_id == room.pk:
                    return "Room already has a lesson."
        if any(a < end and b > start for a, b in self.sessions):
            return "Room already has a published workshop or camp session."
        if any(a < end and b > start for a, b in self.claims):
            return "Room already has a reservation."
        return ""


def slot_conflict(data, start, end, exclude_ids=()):
    return SlotCalendar(data, start, end, exclude_ids).conflict(data, start, end)


def plan_series(data):
    dates = rrule(WEEKLY, interval=data["interval_weeks"], dtstart=datetime.combine(data["first_date"], data["start_time"]),
                  until=datetime.combine(data["last_date"], datetime.max.time()))
    return plan_dates(data, dates)


def availability_covers(windows, wall, end_wall):
    return end_wall.date() == wall.date() and any(
        window.weekday == wall.weekday() and window.start_time <= wall.time()
        and window.end_time >= end_wall.time()
        and (window.effective_from is None or window.effective_from <= wall.date())
        and (window.effective_until is None or window.effective_until >= wall.date())
        for window in windows)


def plan_dates(data, dates, duration_minutes=None, exclude_ids=(), calendar=None):
    service, teacher, location = (data[k] for k in ["service", "teacher", "location"])
    zone = ZoneInfo(location.timezone_name)
    windows = calendar.windows if calendar is not None else list(teacher.availability.filter(location=location))
    closures = calendar.closures if calendar is not None else list(LessonClosure.objects.filter(location=location).filter(Q(teacher=teacher) | Q(teacher=None)))
    rows = []
    duration = data.get("duration_minutes", service.duration_minutes) if duration_minutes is None else duration_minutes
    # Interpret local wall-clock dates explicitly; reject DST gaps/folds and changed durations.
    for wall in dates:
        start = local_datetime(wall.date(), wall.time(), zone)
        end_wall = wall + timedelta(minutes=duration)
        end = local_datetime(end_wall.date(), end_wall.time(), zone)
        if start <= timezone.now() or end - start != timedelta(minutes=duration):
            raise ValidationError("Lessons must start in the future and cannot cross a clock change.")
        closure = next((c for c in closures if c.first_date <= wall.date() <= c.last_date), None)
        state, reason = "scheduled", ""
        if closure:
            state, reason = "skipped", closure.reason
        elif not availability_covers(windows, wall, end_wall):
            from .terminology import staff_message
            state, reason = "conflict", staff_message(teacher.profile.school, "Outside teacher availability at this location.")
        else:
            reason = calendar.conflict(data, start, end) if calendar is not None else slot_conflict(data, start, end, exclude_ids)
            if reason:
                state = "conflict"
        rows.append({"starts_at": start, "ends_at": end, "state": state, "reason": reason})
    return rows


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def payload(data):
    return {name: str(data.get(name, "")) for name in SeriesForm.base_fields}


def preview_revision(data, rows):
    return digest({"rows": rows, "service": str(data["service"]), "subject": data["service"].subject,
        "teacher": data["teacher"].name, "student": str(data["student"]), "location": data["location"].name,
        "timezone": data["location"].timezone_name, "room": str(data["room"]),
        "buffer": data["teacher"].buffer_minutes, "travel": data["teacher"].travel_minutes})


def preview_token(user, profile, data, cleaned, rows):
    return signing.dumps({"user": user.pk, "profile": profile.pk, "key": str(uuid.uuid4()),
        "payload": digest(payload(data)), "revision": preview_revision(cleaned, rows)}, salt=TOKEN_SALT)


@transaction.atomic
def create_series(user, slug, data, token):
    profile, _ = lesson_access(user, slug, "sessions.edit", locked=True)
    try:
        signed = signing.loads(token, salt=TOKEN_SALT, max_age=3600)
        key = uuid.UUID(signed["key"])
        if signed["user"] != user.pk or signed["profile"] != profile.pk or signed["payload"] != digest(payload(data)):
            raise ValueError
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise ValidationError("This preview expired or changed. Preview the schedule again.")
    existing = LessonSeries.objects.filter(profile=profile, submission_key=key, submission_digest=signed["payload"]).first()
    if existing:
        return existing
    form = SeriesForm(data, profile=profile)
    if not form.is_valid():
        raise ValidationError("The lesson setup changed. Review the fields and preview again.")
    cleaned = form.cleaned_data
    rows = plan_series(cleaned)
    if any(row["state"] == "conflict" for row in rows) or not any(row["state"] == "scheduled" for row in rows):
        raise ValidationError("The schedule has conflicts or no available dates. Nothing was booked.")
    if signed["revision"] != preview_revision(cleaned, rows):
        raise ValidationError("Availability or setup changed. Preview again before saving.")
    return persist_series(user, profile, cleaned, rows, key, signed["payload"])


def persist_series(user, profile, cleaned, rows, key, submission_digest, *, session_format="", predecessor=None, snapshot=None):
    """Persist a validated plan inside the caller's tenant-locked transaction."""
    cleaned = dict(cleaned)
    service, teacher, student, location, room = (cleaned[k] for k in ["service", "teacher", "student", "location", "room"])
    from .program_catalog import name
    duration = cleaned.pop("duration_minutes", service.duration_minutes)
    occurrence_student = student if session_format == "trial" else None
    if session_format == "trial":
        cleaned["student"] = None
    series = LessonSeries.objects.create(profile=profile, **cleaned, submission_key=key, submission_digest=submission_digest,
        session_format=session_format, predecessor=predecessor,
        snapshot={**(snapshot or {}), "service": name(service), "subject": name(service) if service.program_id else service.subject, "duration_minutes": duration,
                  "teacher": teacher.name, "student": student.name if student else "", "household": student.household.name if student else "",
                  "location": location.name, "timezone": location.timezone_name, "room": room.name if room else "",
                  "buffer_minutes": teacher.buffer_minutes, "travel_minutes": teacher.travel_minutes})
    LessonOccurrence.objects.bulk_create([LessonOccurrence(series=series, student=occurrence_student, **row) for row in rows])
    audit(user, profile, series, "add", {"dates": len(rows), "scheduled": sum(r["state"] == "scheduled" for r in rows)})
    return series


@transaction.atomic
def cancel_lessons(user, slug, pk, scope, reason, origin="family", token=None):
    from .credits import apply_cancellation, cancellation_plan, policy_for, validate_cancellation
    from .lesson_change_forms import validate_change_scope
    profile, _ = lesson_access(user, slug, "sessions.edit", locked=True)
    validate_change_scope(profile, scope)
    occurrence = get_object_or_404(LessonOccurrence, pk=pk, series__profile=profile)
    if scope not in {"one", "future"} or not reason.strip() or len(reason) > 200:
        raise ValidationError("Choose a cancellation scope and a short reason.")
    if occurrence.starts_at <= timezone.now():
        raise ValidationError("Past lessons cannot be canceled here.")
    if occurrence.state == "canceled":
        return occurrence.series
    if occurrence.state != "scheduled":
        raise ValidationError("This lesson is no longer scheduled. Refresh before canceling.")
    rows, revision = cancellation_plan(occurrence, scope, origin)
    policy = policy_for(profile)
    if token is not None or policy.enabled or any(row["credit"] for row in rows):
        validate_cancellation(user, occurrence, {"scope": scope, "origin": origin, "reason": reason}, revision, token)
    for row in rows:
        apply_cancellation(user, row, origin, reason.strip(), policy)
    count = LessonOccurrence.objects.filter(pk__in=[row["item"].pk for row in rows]).update(
        state="canceled", reason=reason.strip(), version=F("version") + 1)
    audit(user, profile, occurrence.series, "change", {"action": "cancel", "scope": scope, "from_occurrence": pk, "count": count, "reason": reason.strip()})
    from .appointments import save_change_notice
    if occurrence.series.session_format == 'trial':
        for row in rows:
            row['item'].refresh_from_db()
            save_change_notice(row['item'].series, "Lesson canceled", row['item'])
    else:
        save_change_notice(occurrence.series, "Lesson canceled")
    return occurrence.series
