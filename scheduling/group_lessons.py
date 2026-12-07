"""Teacher assignments for the existing capacity-limited session/reservation flow."""
from copy import copy
from datetime import timedelta
from zoneinfo import ZoneInfo

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, Q

from .capabilities import has_capability


def scheduling_only(profile):
    from .school_navigation import workflow_policy
    return has_capability(profile, "group_lessons") and workflow_policy(profile.school)["class_setup"] == "schedule"


def occupied_classes():
    from .models import Session
    from .reservations import active_claims
    return Session.objects.filter(teacher__isnull=False, canceled_at__isnull=True).annotate(
        has_class_booking=Exists(active_claims().filter(session_id=OuterRef("pk")))
    ).filter(Q(is_published=True) | Q(has_class_booking=True))


def configure_teacher_fields(form, profile, *, required=False):
    if not has_capability(profile, "group_lessons"):
        form.fields.pop("teacher", None)
        form.fields.pop("lesson_service", None)
        return
    from .lesson_forms import ServiceTeacherSelect
    from .lesson_models import LessonService, LessonTeacher
    form.fields["lesson_service"] = forms.ModelChoiceField(
        queryset=LessonService.objects.filter(profile=profile, is_active=True), required=required,
        label="Lesson type", widget=forms.Select(attrs={"data-lesson-service": ""}))
    form.fields["teacher"] = forms.ModelChoiceField(
        queryset=LessonTeacher.objects.filter(profile=profile, is_active=True).prefetch_related("services"),
        required=required, widget=ServiceTeacherSelect(attrs={"data-service-teacher": ""}))
    from .terminology import label_teacher_field
    label_teacher_field(form, profile.school)
    from .program_catalog import configure_choice
    configure_choice(form.fields["lesson_service"], profile)
    from .teacher_formats import eligible_teachers
    instance = getattr(form, 'instance', None)
    form.fields['teacher'].queryset = eligible_teachers(form.fields['teacher'].queryset, profile, 'group',
        current_id=getattr(instance, 'teacher_id', None) if getattr(instance, 'pk', None) else None)
    from .room_policy import configure_rooms
    configure_rooms(form, profile, 'lesson_service')
    from .program_catalog import choices, configure_teacher_choices, enabled
    if enabled(profile) and getattr(instance, 'lesson_service_id', None):
        form.fields['lesson_service'].queryset = choices(profile, instance.lesson_service)
    configure_teacher_choices(form, profile)


def class_conflict(teacher, location, start, end, classes):
    from .terminology import staff_message
    for session in classes:
        minutes = max(teacher.buffer_minutes, session.teacher_snapshot.get("buffer_minutes", 0))
        if session.offering.location_id != location.pk:
            minutes = max(minutes, teacher.travel_minutes, session.teacher_snapshot.get("travel_minutes", 0))
        if session.starts_at < end + timedelta(minutes=minutes) and session.ends_at + timedelta(minutes=minutes) > start:
            return staff_message(teacher.profile.school, "Teacher already has a group class, including the required gap.")
    return ""


def validate_class_session(session, *, booking=False, allow_teacher_change=False):
    from .lessons import SlotCalendar, availability_covers
    from .models import Session
    from .terminology import staff_message
    school = session.offering.location.profile.school
    if not session.teacher_id and not session.lesson_service_id:
        previous = Session.objects.filter(pk=session.pk, teacher__isnull=False).first() if session.pk else None
        if previous and (previous.reservations.exists() or previous.requests.exists()):
            raise ValidationError(staff_message(school, "This class has booking history. Its teacher and lesson type cannot be removed."))
        session.teacher_snapshot = {}
        return
    if not session.teacher_id or not session.lesson_service_id:
        raise ValidationError(staff_message(school, "Choose both a lesson type and a teacher for this class."))
    profile = session.offering.location.profile
    teacher, service = session.teacher, session.lesson_service
    from .room_policy import validate_room
    validate_room(profile, session.room, service, session.capacity)
    if not has_capability(profile, "group_lessons") or not profile.lessons_enabled:
        raise ValidationError("Group lessons are not enabled for this workspace.")
    if teacher.profile_id != profile.pk or service.profile_id != profile.pk:
        raise ValidationError(staff_message(school, "Choose a teacher and lesson type in this workspace."))
    from .program_catalog import teacher_offers
    if not teacher.is_active or not service.is_active or not teacher_offers(teacher, service):
        raise ValidationError(staff_message(school, "Choose an active teacher who offers this lesson type."))
    previous = Session.objects.filter(pk=session.pk).first() if session.pk else None
    if session.room_id and session.starts_at and session.ends_at and (not previous or
            (previous.starts_at, previous.ends_at, previous.room_id) != (session.starts_at, session.ends_at, session.room_id)):
        from .room_policy import policy as room_policy, time_error
        error = time_error(room_policy(profile), session.offering.location, session.starts_at, session.ends_at)
        if error:
            raise ValidationError(error)
    if not previous or previous.teacher_id != session.teacher_id:
        from .teacher_formats import validate_format
        validate_format(profile, teacher, 'group')
    if not previous or previous.lesson_service_id != session.lesson_service_id:
        from .program_catalog import validate_service
        validate_service(profile, service)
    if previous and (previous.teacher_id, previous.lesson_service_id) != (session.teacher_id, session.lesson_service_id):
        # Attendance and customer agreements must not silently acquire another teacher.
        if (previous.reservations.exists() or previous.requests.exists()) and (
                previous.lesson_service_id != session.lesson_service_id or not allow_teacher_change):
            raise ValidationError(staff_message(school, "This class has booking history. Create a new class to change its teacher or lesson type."))
    if not previous or previous.teacher_id != session.teacher_id:
        session.teacher_snapshot = {"buffer_minutes": teacher.buffer_minutes, "travel_minutes": teacher.travel_minutes}
    else:
        session.teacher_snapshot = previous.teacher_snapshot
    if not session.starts_at or not session.ends_at or session.canceled_at:
        return
    if not (session.is_published or booking or (session.pk and occupied_classes().filter(pk=session.pk).exists())):
        return
    location = session.offering.location
    teacher = copy(teacher)
    teacher.buffer_minutes = max(teacher.buffer_minutes, session.teacher_snapshot.get("buffer_minutes", 0))
    teacher.travel_minutes = max(teacher.travel_minutes, session.teacher_snapshot.get("travel_minutes", 0))
    data = {"teacher": teacher, "student": None, "room": None, "location": location, "service": service}
    calendar = SlotCalendar(data, session.starts_at, session.ends_at, exclude_session_ids=[session.pk])
    zone = ZoneInfo(location.timezone_name)
    wall, end_wall = session.starts_at.astimezone(zone), session.ends_at.astimezone(zone)
    if not availability_covers(calendar.windows, wall, end_wall):
        raise ValidationError(staff_message(school, "This class falls outside the teacher's availability."))
    if any(closure.first_date <= wall.date() <= closure.last_date for closure in calendar.closures):
        raise ValidationError(staff_message(school, "This class falls during teacher or school time off."))
    reason = calendar.conflict(data, session.starts_at, session.ends_at)
    if reason:
        raise ValidationError(reason)


def validate_class_closure(closure, start, end):
    classes = occupied_classes().filter(offering__location=closure.location, starts_at__lt=end, ends_at__gt=start)
    if closure.teacher_id:
        classes = classes.filter(teacher_id=closure.teacher_id)
    if classes.exists():
        raise ValidationError("Group classes fall within this time off. Move or cancel them first.")
