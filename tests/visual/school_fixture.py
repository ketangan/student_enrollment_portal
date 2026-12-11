"""Fixed, fictional data for the simplified school layout (scheduling inside a school's admin).

Builds on shell_fixture. Three schools mirror the three configuration shapes that use the
layout, without customer names or brand assets:

- Harbor Strings Academy, shaped as the SBMC review school: rooms, instructors with programs
  from the shared catalog, weekly private lessons, open and booked trial sessions, a group
  class, the session editor, programs inside Forms, and an enrollment pipeline.
- Linden Language Studio, shaped as Learn French with Brigitte: lessons only, no rooms,
  teacher self-service, family management and class requests.
- Maple Learning Center, shaped as the Enrollment Request Demo: lessons, classes, camps and
  reservations with a public page.

Lessons, trials and group classes are made by the application's own seeding and editor
services (the configured-school seeder, the review trial seeder and the group session
editor), so every state is one the product can reach. Every timestamp derives from FIXED_NOW.
"""
import copy
import json
from datetime import timedelta

from admin_fixture import CEDAR_FORM, create_leads, create_submissions
from bookings_fixture import fixed_identifiers
from shell_fixture import BOOKING_DEMOS, CONFIGS as SHELL_CONFIGS, FIXED_NOW, SIMPLE_FORM, ago, logo  # noqa: F401
from shell_fixture import seed as shell_seed

HARBOR = "harbor-strings"
LINDEN = "linden-language-studio"
MAPLE = "maple-learning-center"

HARBOR_SEED = {
    "unified_program_catalog": True,
    "timezone": "America/Los_Angeles",
    "location": "Main studio",
    # FIXED_NOW is Tuesday 10 November. The seeder starts weekly lessons on each instructor's
    # first listed weekday, so Wednesday-Friday keep lessons, trials and the group class in the
    # captured week.
    "teachers": [
        {"name": "Clara Jensen", "room": "Studio 1",
         "services": [{"name": "Violin lesson", "subject": "Violin", "program_code": "violin", "duration_minutes": 60}],
         "availability": [{"weekday": 3, "start": "14:00", "end": "18:00"},
                          {"weekday": 0, "start": "14:00", "end": "18:00"}]},
        {"name": "Marcus Bell", "room": "Studio 2",
         "services": [{"name": "Piano lesson", "subject": "Piano", "program_code": "piano", "duration_minutes": 60}],
         "availability": [{"weekday": 4, "start": "14:00", "end": "18:00"},
                          {"weekday": 1, "start": "14:00", "end": "18:00"}]},
        {"name": "Sofia Reyes", "room": "Studio 3",
         "services": [{"name": "Cello lesson", "subject": "Cello", "program_code": "cello", "duration_minutes": 60},
                      {"name": "Violin lesson", "subject": "Violin", "program_code": "violin", "duration_minutes": 60}],
         "availability": [{"weekday": 2, "start": "14:00", "end": "18:00"}]},
    ],
    "students": [{"first": first, "last": last} for first, last in (
        ("Elena", "Vasquez"), ("Tomas", "Lindgren"), ("Aiko", "Mori"),
        ("Daniel", "Osei"), ("Freya", "Holm"), ("Omar", "Haddad"))],
}

HARBOR_TRIALS = [
    {"student": "Nell Archer", "contact": "Dana Archer", "email": "nell-trial@example.invalid",
     "teacher": "Clara Jensen", "instrument": "Violin", "time": "16:00", "starts_in_days": 2},
    {"student": "Ruben Platt", "contact": "Jo Platt", "email": "ruben-trial@example.invalid",
     "teacher": "Marcus Bell", "instrument": "Piano", "time": "16:00", "starts_in_days": 2},
]

LINDEN_SEED = {
    "timezone": "America/Los_Angeles",
    "location": "Linden studio",
    "teachers": [
        {"name": "Camille Roux", "room": "Salon",
         "services": [{"name": "French conversation", "subject": "French", "duration_minutes": 45}],
         "availability": [{"weekday": 1, "start": "15:00", "end": "19:00"},
                          {"weekday": 3, "start": "15:00", "end": "19:00"}]},
        {"name": "Hugo Martin", "room": "Library",
         "services": [{"name": "French grammar", "subject": "French", "duration_minutes": 60}],
         "availability": [{"weekday": 2, "start": "10:00", "end": "14:00"}]},
    ],
    "students": [{"first": first, "last": last} for first, last in (
        ("Lily", "Chen"), ("Marco", "Bianchi"), ("Zoe", "Adams"), ("Ethan", "Kim"))],
}

MAPLE_SEED = {
    "timezone": "America/Los_Angeles",
    "location": "Maple campus",
    "teachers": [
        {"name": "Grace Okoro", "room": "Room A",
         "services": [{"name": "Reading tutoring", "subject": "Reading", "duration_minutes": 45}],
         "availability": [{"weekday": 0, "start": "15:00", "end": "18:00"}]},
    ],
    "students": [{"first": "Ivy", "last": "Nguyen"}, {"first": "Leo", "last": "Moretti"}],
}

CONFIGS = copy.deepcopy(SHELL_CONFIGS)
CONFIGS[HARBOR] = {
    "school": {"slug": HARBOR, "display_name": "Harbor Strings Academy"},
    "program_field_key": "instrument",
    "form": CEDAR_FORM,
    "admin": {"submission_statuses": ["New", "Under Review", "Trial Lesson", "Enrolled", "Waitlisted", "Declined"],
              "default_submission_status": "New"},
    "scheduling": {
        "terminology": {"instructor": "Instructor", "instructors": "Instructors"},
        "rooms": {"enabled": True, "opens": "08:00", "closes": "22:00"},
        "calendar": {"display": {"start_hour": 9, "end_hour": 18, "slot_height": 36, "scroll_outside_hours_only": True},
                     "labels": {"offerings": "Lessons", "session": "Lesson", "reservation": "Booking",
                                "recurring": "Private lesson"}},
        "navigation": {"layout": "school", "compact_schedule": True, "schedule_sections": True,
                       "programs_in_forms": True, "features": ["lessons", "workshops", "reservations"],
                       "simplified": True, "single_location": True, "public_page_enabled": False},
        "workflows": {"session_editor": True, "open_trial_booking": True, "lesson_self_booking": True,
                      "demo_trial_checkout": True, "demo_trial_emails": True,
                      "teacher_self_service": False, "direct_enrollment": True, "enrollment_linking": False,
                      "optional_features": ["recurring_lessons"], "lesson_changes": "single",
                      "reschedule_reason_required": False, "class_setup": "schedule"},
    },
    # Read by the review trial seeder, as in the SBMC review configuration.
    "demo_seed": HARBOR_SEED,
    "review_setup": {"trial_duration_minutes": 30, "trials": HARBOR_TRIALS},
}
CONFIGS[LINDEN] = {
    "school": {"slug": LINDEN, "display_name": "Linden Language Studio"},
    "form": SIMPLE_FORM,
    "scheduling": {
        "navigation": {"layout": "school", "features": ["lessons"], "simplified": True, "single_location": True,
                       "public_page_enabled": False},
        "workflows": {"lesson_self_booking": False, "teacher_self_service": True, "direct_enrollment": True,
                      "enrollment_linking": False, "optional_features": ["recurring_lessons", "family_management"],
                      "lesson_changes": "single", "reschedule_reason_required": False, "class_setup": "requests"},
    },
}
CONFIGS[MAPLE] = {
    "school": {"slug": MAPLE, "display_name": "Maple Learning Center"},
    "form": SIMPLE_FORM,
    "scheduling": {
        "navigation": {"layout": "school", "features": ["lessons", "workshops", "camps", "reservations"],
                       "simplified": True, "single_location": True, "public_page_enabled": True},
        "workflows": {"teacher_self_service": True, "direct_enrollment": True, "enrollment_linking": False,
                      "optional_features": [], "lesson_changes": "single", "reschedule_reason_required": False,
                      "class_setup": "requests"},
    },
}

HARBOR_SUBMISSIONS = [
    ("HSA5E6F7G8H9J1", "Wren", "Calloway", "violin", "New", 0.4, [], None, None),
    ("HSA6F7G8H9J1K2", "Arlo", "Bishop", "piano", "Trial Lesson", 3, ["Sibling"], 1, 2),
    ("HSA7G8H9J1K2L3", "Mila", "Sato", "cello", "Enrolled", 10, [], None, 8),
    ("HSA8H9J1K2L3M4", "Iris", "Novak", "piano", "Enrolled", 14, ["Returning"], None, 12),
]
HARBOR_LEADS = [
    ("LDHAR0000001", "Kofi Mensah", "new", "website", 0.3, None),
    ("LDHAR0000002", "Ada Fontaine", "trial_scheduled", "referral", 4, 2),
]


def query_dict(values):
    from django.http import QueryDict
    result = QueryDict("", mutable=True)
    for key, value in values.items():
        result.setlist(key, value if isinstance(value, list) else ["" if value is None else str(value)])
    return result


def new_school(slug, plan, initials, colour, owner):
    from core.models import School, SchoolAdminMembership
    school = School.objects.create(slug=slug, display_name=CONFIGS[slug]["school"]["display_name"],
                                   website_url=f"https://{slug}.example.test", plan=plan,
                                   logo_url=logo(initials, colour))
    School.objects.filter(pk=school.pk).update(created_at=ago(200))
    SchoolAdminMembership.objects.create(user=owner, school=school, role="owner")
    return School.objects.get(pk=school.pk)


def person(username, first, last, *, staff=True):
    from django.contrib.auth import get_user_model
    User = get_user_model()
    user = User.objects.create_user(username=username, email=f"{username}@example.test", password="fixture-password",
                                    first_name=first, last_name=last, is_staff=staff)
    User.objects.filter(pk=user.pk).update(date_joined=ago(300), last_login=ago(1))
    return User.objects.get(pk=user.pk)


def scheduling_profile(school, owner, capabilities):
    from scheduling.models import SchedulingMembership, SchedulingProfile
    profile = SchedulingProfile.objects.create(school=school, enabled=True, capabilities=capabilities,
                                               lessons_enabled=True, calendar_enabled=True)
    SchedulingMembership.objects.create(profile=profile, user=owner, role=SchedulingMembership.Role.OWNER)
    return profile


def seed_harbor(users):
    from core.management.commands.prepare_school_review import Command as ReviewSeeder
    from core.management.commands.seed_configured_school_demo import Command as Seeder
    from core.models import (DraftSubmission, Lead, School, SchoolAdminMembership, SchoolProgram, StudentTag,
                             Submission)
    from scheduling import group_session_editor as groups, session_editor
    from scheduling.lesson_models import LessonSeries, LessonTeacher
    from scheduling.appointment_models import LessonBooking
    from scheduling.models import Location, Room, SchedulingMembership, SchedulingProfile, Session

    harbor = School.objects.get(slug=HARBOR)
    owner = users["school_owner"]
    # The SBMC review school is an isolated demo: trial booking runs only on demo schools.
    harbor.is_demo = True
    harbor.feature_flags = {"student_tags_enabled": True}
    harbor.program_field_key = "instrument"
    harbor.save(update_fields=["is_demo", "feature_flags", "program_field_key"])
    programs = {code: SchoolProgram.objects.create(school=harbor, name=name, code=code, display_order=order)
                for order, (code, name) in enumerate((("violin", "Violin"), ("piano", "Piano"), ("cello", "Cello")), 1)}

    # The seeder's own profile defaults (calendar on), which the shell's profile predates.
    SchedulingProfile.objects.filter(school=harbor).update(calendar_enabled=True, message_preview_enabled=True)
    profile = SchedulingProfile.objects.get(school=harbor)
    Location.objects.filter(profile=profile).update(timezone_name=HARBOR_SEED["timezone"])
    # The configured-school seeder: rooms, instructors mapped to programs, availability and
    # four weeks of weekly lessons through the lesson planner.
    Seeder().seed_scheduling(harbor, owner, HARBOR_SEED, None)
    # As `prepare_school_review --with-session-trials`: each trial books an open trial session.
    ReviewSeeder().seed_session_trials(School.objects.get(pk=harbor.pk), owner, HARBOR_TRIALS, profile)
    location = Location.objects.get(profile=profile, name=HARBOR_SEED["location"])
    thursday = FIXED_NOW.date() + timedelta(days=2)
    clara = LessonTeacher.objects.get(profile=profile, name="Clara Jensen")
    studio_one = Room.objects.get(location=location, name="Studio 1")
    # One open trial session nobody has booked yet.
    open_trial = dict(service=clara.services.get().pk, teacher=clara.pk, location=location.pk, room=studio_one.pk,
                      first_date=str(thursday), start_time="17:00", duration_minutes=30, repeats="once",
                      revision=session_editor.revision_token(owner, profile, "trial"))
    session_editor.save(owner, HARBOR, "trial", query_dict(open_trial))

    tags = {name: StudentTag.objects.create(school=harbor, name=name) for name in ("Sibling", "Returning")}
    create_submissions(harbor, HARBOR_SUBMISSIONS, programs, tags)
    create_leads(harbor, HARBOR_LEADS)
    trial_lead = Lead.objects.get(public_id="LDHAR0000002")
    DraftSubmission.objects.create(school=harbor, lead=trial_lead, email=trial_lead.email, data={},
                                   token="fixture-resume-ldhar0000002")

    # Group classes, as `prepare_school_review --enable-group-classes`.
    profile.refresh_from_db()
    profile.capabilities = sorted(set(profile.capabilities) | {"lessons", "workshops", "reservations", "group_lessons"})
    profile.native_reservations_enabled = True
    profile.save(update_fields=["capabilities", "native_reservations_enabled"])
    marcus = LessonTeacher.objects.get(profile=profile, name="Marcus Bell")
    studio_four = Room.objects.create(location=location, name="Studio 4", capacity=8)
    ensemble = groups.initial_values(owner, profile, None)
    ensemble.update(name="Piano ensemble", capacity=6, service=marcus.services.get().pk, teacher=marcus.pk,
                    location=location.pk, room=studio_four.pk, first_date=str(FIXED_NOW.date() + timedelta(days=3)),
                    start_time="17:00", duration_minutes=60, repeats="once", student="",
                    # An enrolled application joins the roster and gains its scheduling identity.
                    roster=json.dumps([f"e:{Submission.objects.get(public_id='HSA8H9J1K2L3M4').pk}"]))
    groups.save(owner, HARBOR, query_dict(ensemble))

    # A read-only member of both the school and its schedule.
    viewer = person("harbor.viewer", "Lena", "Fischer")
    SchoolAdminMembership.objects.create(user=viewer, school=harbor, role="viewer")
    SchedulingMembership.objects.create(profile=profile, user=viewer, role=SchedulingMembership.Role.VIEWER)

    first_series = LessonSeries.objects.filter(profile=profile, student__name="Elena Vasquez").get()
    occurrence = first_series.occurrences.order_by("starts_at").first()
    return {
        "lesson_series": first_series.public_id,
        "occurrence": occurrence.pk,
        "trial_booking": LessonBooking.objects.get(series__profile=profile, contact_email=HARBOR_TRIALS[0]["email"]).public_id,
        "group_session": Session.objects.get(offering__location=location, teacher=marcus).pk,
        "instructor": clara.pk,
        "room": studio_one.pk,
        "harbor_submission": Submission.objects.get(public_id="HSA6F7G8H9J1K2").pk,
        "harbor_lead": trial_lead.pk,
    }, viewer


def seed_linden():
    from core.management.commands.seed_configured_school_demo import Command as Seeder
    from scheduling.lesson_models import LessonClosure, LessonTeacher
    from scheduling.models import Location

    owner = person("linden.owner", "Claire", "Dubois")
    teacher_user = person("linden.teacher", "Camille", "Roux", staff=False)
    school = new_school(LINDEN, "pro", "LL", "#0f766e", owner)
    profile = scheduling_profile(school, owner, ["lessons"])
    Seeder().seed_scheduling(school, owner, LINDEN_SEED, None)
    camille = LessonTeacher.objects.get(profile=profile, name="Camille Roux")
    camille.login_user = teacher_user
    camille.save(update_fields=["login_user"])
    location = Location.objects.get(profile=profile)
    start = FIXED_NOW.date() + timedelta(days=14)
    LessonClosure.objects.create(teacher=camille, location=location, reason="Conference",
                                 first_date=start, last_date=start + timedelta(days=2))
    return owner, teacher_user, camille.pk


def seed_maple():
    from core.management.commands.seed_configured_school_demo import Command as Seeder
    from scheduling.models import Camp, Location, Offering, Session

    owner = person("maple.owner", "Rachel", "Green")
    school = new_school(MAPLE, "pro", "ML", "#b45309", owner)
    profile = scheduling_profile(school, owner, ["lessons", "workshops", "camps", "reservations"])
    Seeder().seed_scheduling(school, owner, MAPLE_SEED, None)
    location = Location.objects.get(profile=profile)
    offering = Offering.objects.create(location=location, name="Saturday science club", is_published=True,
                                       accepts_requests=True)
    first = FIXED_NOW.replace(hour=17, minute=0) + timedelta(days=4)
    for week in range(3):
        Session.objects.create(offering=offering, starts_at=first + timedelta(days=7 * week),
                               ends_at=first + timedelta(days=7 * week, hours=1), capacity=12, is_published=True)
    camp_offering = Offering.objects.create(location=location, name="Winter break camp", is_published=True,
                                            accepts_requests=True)
    camp_start = FIXED_NOW.replace(hour=17, minute=0) + timedelta(days=40)
    camp_days = [Session.objects.create(offering=camp_offering, starts_at=camp_start + timedelta(days=day),
                                        ends_at=camp_start + timedelta(days=day, hours=6), capacity=20, is_published=True)
                 for day in range(3)]
    camp = Camp.objects.create(offering=camp_offering, name="Winter break camp", price=0, is_open=True)
    camp.sessions.set(camp_days)
    profile.native_reservations_enabled = True
    profile.save(update_fields=["native_reservations_enabled"])
    return owner


def seed():
    """The shell dataset plus the three school-layout schools. Returns path placeholders and users."""
    placeholders = shell_seed()
    users = placeholders["users"]
    with fixed_identifiers():
        harbor_ids, viewer = seed_harbor(users)
        linden_owner, linden_teacher, linden_instructor = seed_linden()
        maple_owner = seed_maple()
    placeholders.update(harbor_ids, language=LINDEN, language_instructor=linden_instructor, maple=MAPLE)
    users.update(school_viewer=viewer, language_owner=linden_owner, language_teacher=linden_teacher,
                 maple_owner=maple_owner)
    return placeholders
