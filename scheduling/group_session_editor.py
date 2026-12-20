"""Opt-in group editor over Session, RequestParticipant and reservation services."""
import json
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from django import forms
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404, QueryDict
from django.utils import timezone
from django.urls import reverse

from core.models import AdminAuditLog, Submission
from core.payments.models import PaymentOrder
from . import cancellation, reservations, session_changes
from .access import has_permission, location_restricted, require_access
from .group_lessons import scheduling_only
from .lesson_models import LessonStudent
from .lessons import SlotCalendar, digest, plan_dates
from .models import Offering, RequestParticipant, SchedulingProfile, Session, WorkshopRequest
from .session_editor_forms import SessionEditorForm
from .school_navigation import session_editor_enabled, workflow_policy
from .session_students import assign_enrollment, roster_students

SALT = "scheduling.group-editor.v1"


def can_manage_roster(user, profile, role):
    # Households have no location, so the roster requires school-wide setup access.
    if location_restricted(profile) or not has_permission(role, "setup.edit"):
        return False
    school = profile.school
    if not (session_editor_enabled(school) and scheduling_only(profile)
            and profile.native_reservations_enabled and profile.lessons_enabled):
        return False
    workflow = workflow_policy(school)
    if workflow["group_roster"] == "directory":
        return "family_management" in workflow["optional_features"]
    if user.is_superuser:
        return True
    from core.services.school_permissions import get_school_membership
    membership = get_school_membership(user, school)
    return bool(user.is_staff and membership and membership.has_role("editor"))


def access(user, slug, locked=False):
    profile, role = require_access(user, slug, "setup.edit", capability="workshops")
    if locked:
        SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
        profile, role = require_access(user, slug, "setup.edit", capability="workshops")
    if not can_manage_roster(user, profile, role):
        raise Http404
    return profile, role, workflow_policy(profile.school)["group_roster"] == "directory"


def roster(profile, session):
    if not session:
        return []
    rows = []
    items = session_changes.affected(profile, session)
    payment_history = set(PaymentOrder.objects.filter(pk__in=[i.order_id for i in items])
        .filter(attempts__isnull=False).values_list("pk", flat=True).distinct())
    participants = {p.request_id: p for p in RequestParticipant.objects.filter(
        request_id__in=[i.workshop_request_id for i in items], student__household__profile=profile
    ).select_related("student__household")}
    for item in items:
        participant = participants.get(item.workshop_request_id)
        linked = participant and item.quantity == 1 and item.snapshot.get("group_roster")
        protected = (not linked or item.order_id in payment_history or item.order.total_cents != 0 or item.effective_total != 0 or item.net_received != 0 or
            item.payment_pending or item.refund_pending or item.state != "confirmed" or item.materials_used)
        student = participant.student if linked else None
        rows.append({"key": f"s:{student.pk}" if student else f"r:{item.pk}",
            "name": student.name if student else item.workshop_request.purchaser_name,
            "email": student.household.email if student else item.workshop_request.purchaser_email,
            "quantity": item.quantity, "protected": bool(protected), "reservation": item,
            "booking_url": reverse("scheduling:reservation_detail", args=[profile.school.slug, item.public_id])})
    return rows


def revision(user, profile, session=None):
    return signing.dumps({"user": user.pk, "profile": profile.pk, "session": session.pk if session else None,
        "version": session_changes.revision(session, session_changes.affected(profile, session)) if session else None,
        "key": str(uuid.uuid4())}, salt=SALT)


def roster_keys(raw):
    """Parse the same bounded IDs for picker exclusions and saves."""
    try:
        keys = json.loads(raw or "[]")
        if not isinstance(keys, list) or len(keys) > 10000:
            raise ValueError
        for key in keys:
            if not isinstance(key, str) or key[:2] not in {"s:", "e:", "r:"}:
                raise ValueError
            pk = key[2:]
            if not pk.isascii() or not pk.isdigit() or len(pk) > 19 or not 0 < int(pk) < 2**63:
                raise ValueError
    except (ValueError, TypeError, RecursionError):
        raise ValidationError("Choose a valid roster.") from None
    if len(set(keys)) != len(keys):
        raise ValidationError("Choose each student only once.")
    return keys


class GroupSessionForm(SessionEditorForm):
    name = forms.CharField(max_length=100, label="Class name")
    capacity = forms.IntegerField(min_value=1, max_value=10000, initial=8, label="Max students")
    roster = forms.CharField(required=False, widget=forms.HiddenInput)
    review_token = forms.CharField(required=False, widget=forms.HiddenInput)
    change_token = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, profile, directory, session=None, roster_rows=None, **kwargs):
        self.directory = directory
        self.session = session
        self.roster_rows = roster(profile, session) if roster_rows is None else roster_rows
        if args and args[0] is not None and session:
            data = args[0].copy()
            data["repeats"] = "once"
            if session.requests.exists() or session.reservations.exists():
                data["service"] = str(session.lesson_service_id)
            args = (data, *args[1:])
        super().__init__(*args, profile=profile, session_format="group",
            current_service=session.lesson_service if session else None, **kwargs)
        # Groups accept identities only through the validated roster.
        del self.fields["student"], self.fields["enrollment"]
        if session:
            from .program_catalog import choices
            self.fields["service"].queryset = choices(profile, session.lesson_service)
            self.fields["service"].widget.choices = self.fields["service"].choices
            self.fields["service"].disabled = session.requests.exists() or session.reservations.exists()
            self.fields["location"].disabled = True
        self.initial.setdefault("roster", json.dumps([r["key"] for r in self.roster_rows]))

    def clean(self):
        data = super().clean()
        if self.data.get("student") or self.data.get("enrollment"):
            raise ValidationError("Choose students using the group roster.")
        if not data.get("service"):
            return data
        capacity = data.get("capacity")
        from .room_policy import validate_room
        try:
            validate_room(self.profile, data.get("room"), data["service"], capacity or 1)
        except ValidationError as exc:
            self.add_error("room", exc)
        if data.get("room") and capacity and capacity > data["room"].capacity:
            self.add_error("capacity", "The class exceeds this room's student capacity.")
        keys = roster_keys(data.get("roster"))
        prior = {r["key"]: r for r in self.roster_rows}
        if any(r["protected"] and r["key"] not in keys for r in self.roster_rows):
            raise ValidationError("Use the existing booking cancellation process for protected bookings.")
        count = sum(prior[k]["quantity"] if k in prior else 1 for k in keys)
        if capacity and count > capacity:
            self.add_error("capacity", "Max students cannot be lower than the occupied places.")
        student_ids, enrollment_ids = [], []
        for key in keys:
            if key.startswith("r:") and key in prior:
                continue
            kind, _, identifier = key.partition(":")
            if kind == "r":
                raise ValidationError("Choose an existing booking.")
            (student_ids if kind == "s" else enrollment_ids).append(int(identifier))
        if enrollment_ids and self.directory:
            raise ValidationError("Choose students from the scheduling directory.")
        current_ids = [int(r["key"][2:]) for r in self.roster_rows if r["key"].startswith("s:")]
        students = LessonStudent.objects.filter(household__profile=self.profile).filter(
            Q(pk__in=roster_students(self.profile, data["service"].program, directory=self.directory).values("pk")) | Q(pk__in=current_ids)
        ).filter(pk__in=student_ids).select_related("household")
        enrollments = Submission.objects.filter(pk__in=enrollment_ids, school_id=self.profile.school_id,
            program_id=data["service"].program_id, status="Enrolled")
        students, enrollments = list(students), list(enrollments)
        if len(students) != len(student_ids) or len(enrollments) != len(enrollment_ids):
            if self.directory:
                raise ValidationError("A selected student is unavailable. Refresh the list.")
            raise ValidationError("A selected student is no longer enrolled in this program. Refresh the list.")
        data.update(roster_keys=keys, roster_students=students, roster_enrollments=enrollments)
        return data


def plan(form, students=None):
    data = dict(form.cleaned_data, student=None)
    dates = form.dates()
    if not dates or len(dates) > 181:
        raise ValidationError("Choose between one and 181 session dates.")
    zone = ZoneInfo(data["location"].timezone_name)
    excluded = [form.session.pk] if form.session else []
    calendar = SlotCalendar(data, dates[0].replace(tzinfo=zone),
        (dates[-1] + timedelta(days=1)).replace(tzinfo=zone), exclude_session_ids=excluded)
    rows = plan_dates(data, dates, calendar=calendar)
    for student in students if students is not None else data.get("roster_students", []):
        student_data = dict(data, student=student)
        student_calendar = SlotCalendar(student_data, rows[0]["starts_at"], rows[-1]["ends_at"], exclude_session_ids=excluded)
        for row in rows:
            reason = student_calendar.conflict(student_data, row["starts_at"], row["ends_at"])
            if reason:
                row.update(state="conflict", reason=f"{student.name}: {reason}")
    return rows


def _add_student(user, profile, session, student, key):
    source = WorkshopRequest.objects.create(session=session, purchaser_name=student.name,
        purchaser_email=student.household.email, submission_key=key,
        submission_digest=digest({"student": student.pk, "session": session.pk}),
        browser_digest=digest({"staff": user.pk}), session_snapshot={"workshop": session.display_name,
            "timezone": session.offering.location.timezone_name, "location": session.offering.location.name,
            "room": session.room.name if session.room else "", "starts_at": session.starts_at.isoformat(),
            "ends_at": session.ends_at.isoformat(), "teacher": session.teacher.name})
    RequestParticipant.objects.create(request=source, student=student, name=student.name, position=0)
    item = reservations.workshop_reservation_item(profile, source)
    item.snapshot.update(group_roster=True, scheduling_only=True, staff_workshop=True, staff_managed=True)
    return reservations.save_reservation(item, source, "workshop", 0, 0, None, user)


@transaction.atomic
def save(user, slug, data, session_pk=None):
    profile, _, directory = access(user, slug, locked=True)
    session = session_changes.get_session(profile, session_pk) if session_pk else None
    try:
        token = signing.loads(data.get("revision", ""), salt=SALT, max_age=7200)
        key = uuid.UUID(token["key"])
        if (token["user"], token["profile"], token["session"]) != (user.pk, profile.pk, session_pk):
            raise ValueError
    except (signing.BadSignature, ValueError, KeyError, TypeError):
        raise ValidationError("Reopen this group session. The form has expired.") from None
    fingerprint = digest({k: data.getlist(k) for k in data if k not in {"csrfmiddlewaretoken", "review_token", "change_token"}})
    previous = AdminAuditLog.objects.filter(extra__group_editor_key=str(key), extra__scheduling_profile_id=profile.pk).first()
    if previous:
        if previous.extra["fingerprint"] != fingerprint:
            raise ValidationError("This form was already saved with different details. Reopen it.")
        return {"saved": True}, None
    if session and (session.canceled_at or session.starts_at <= timezone.now() or session.camps.exists()):
        raise ValidationError("Only upcoming group sessions can be edited here.")
    if session and token["version"] != session_changes.revision(session, session_changes.affected(profile, session)):
        raise ValidationError("This session or roster changed. Reopen it before saving.")
    initial = initial_values(user, profile, session)
    form = GroupSessionForm(data, profile=profile, directory=directory, session=session, initial=initial)
    if not form.is_valid():
        raise ValidationError([msg for errors in form.errors.values() for msg in errors])
    values = form.cleaned_data
    students = values["roster_students"] + [assign_enrollment(profile, s, user, values["service"].program)
        for s in values["roster_enrollments"]]
    if len({s.pk for s in students}) != len(students):
        raise ValidationError("The same student was selected more than once.")
    rows = plan(form, students)
    conflicts = [f'{r["starts_at"].astimezone(ZoneInfo(values["location"].timezone_name)):%b %d, %Y}: {r["reason"]}'
        for r in rows if r["state"] != "scheduled"]
    if conflicts:
        raise ValidationError(conflicts)
    if session:
        change = QueryDict(mutable=True)
        change.update(starts_at=rows[0]["starts_at"].astimezone(ZoneInfo(values["location"].timezone_name)).strftime("%Y-%m-%dT%H:%M:%S"),
            duration_minutes=str(values["duration_minutes"]), room=str(values["room"].pk) if values["room"] else "",
            capacity=str(max(values["capacity"], reservations.session_places_taken(session))), notify_customers="0",
            change_token=data.get("change_token") or initial["change_token"], review_token=data.get("review_token", ""),
            group_fingerprint=fingerprint)
        saved, change_form, review = session_changes.save(user, slug, session.pk, "edit", change,
            detach_from_series=False, group_fields=values)
        if not saved:
            if not review:
                raise ValidationError([msg for errors in change_form.errors.values() for msg in errors])
            # Roll back any enrollment identity links created while preparing review.
            transaction.set_rollback(True)
            return {"review": review, "change_token": change["change_token"],
                "review_token": change_form.data["review_token"]}, form
        session.refresh_from_db()
        sessions = [session]
    else:
        offering = Offering.objects.create(location=values["location"], name=values["name"], price_per_participant=0,
            is_published=False)
        series_id = uuid.uuid4() if len(rows) > 1 else None
        sessions = []
        for row in rows:
            item = Session(offering=offering, class_name=values["name"], teacher=values["teacher"],
                lesson_service=values["service"], room=values["room"], capacity=values["capacity"],
                starts_at=row["starts_at"], ends_at=row["ends_at"], series_id=series_id, is_published=False)
            item.full_clean()
            item.save()
            sessions.append(item)
    for item in sessions:
        desired = {s.pk for s in students}
        existing = roster(profile, item)
        for record in existing:
            if record["key"].startswith("s:") and int(record["key"][2:]) not in desired:
                if record["protected"]:
                    raise ValidationError("Use booking cancellation for protected bookings.")
                cancellation.cancel(user, slug, record["reservation"].public_id,
                    key=uuid.uuid5(key, f'remove:{record["reservation"].pk}'), resolution="without_refund",
                    reason="Removed from group roster")
        item.capacity = values["capacity"]
        item.clean(allow_booked_move=True)
        item.save(update_fields=["capacity"])
        current = {int(r["key"][2:]) for r in existing if r["key"].startswith("s:")}
        for student in students:
            if student.pk not in current:
                _add_student(user, profile, item, student, uuid.uuid5(key, f"add:{item.pk}:{student.pk}"))
    AdminAuditLog.objects.create(actor=user, action="change" if session else "add", model_label="scheduling.session",
        object_id=str(sessions[0].pk), object_repr=values["name"], changes={"action": "group_editor"},
        extra={"group_editor_key": str(key), "scheduling_profile_id": profile.pk, "fingerprint": fingerprint,
            "sessions": [s.pk for s in sessions], "students": sorted(s.pk for s in students)})
    return {"saved": True}, form


def initial_values(user, profile, session=None):
    initial = {"revision": revision(user, profile, session)}
    if session:
        local = session.starts_at.astimezone(ZoneInfo(session.offering.location.timezone_name))
        initial.update(name=session.display_name, capacity=session.capacity, service=session.lesson_service_id,
            teacher=session.teacher_id, room=session.room_id, location=session.offering.location_id,
            first_date=local.date(), last_date=local.date(), start_time=local.time(),
            duration_minutes=int((session.ends_at-session.starts_at).total_seconds()/60),
            change_token=session_changes.build_form(user, profile, session, "edit")["change_token"].value())
    return initial
