"""Fixed, fictional data for the shared page shells (staff, teacher, public and sign-in).

The schools mirror the real configuration shapes that decide which shell renders, without
customer names or brand assets:

- Cedar Music School: enrollment only, default settings (as SBMC production and KidWorks).
- Willow Swim Club / Birch Art Studio: enrollment only, in a trial's last days / with a
  failed subscription payment, for the shell's banners.
- Harbor Strings Academy: simplified school layout with lessons, teachers and a public
  page (as SBMC review and Learn French with Brigitte).
- Stitch & Story Studio: bookings layout with brand tokens, two locations and admin
  branding (as The Plushie Workshop).

Configs are written to a temporary BASE_DIR by capture_shell.py, so no repository config
is read. Every visible value is explicit and every timestamp is derived from FIXED_NOW.
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from urllib.parse import quote

FIXED_NOW = datetime(2026, 11, 10, 18, 0, tzinfo=dt_timezone.utc)
DEMO_TOKEN_ID = 4242


def ago(days=0, hours=0):
    return FIXED_NOW - timedelta(days=days, hours=hours)


def logo(initials, background, foreground="#ffffff"):
    """A small square logo as a data URI: fictional, deterministic and never fetched."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="88" height="88" viewBox="0 0 88 88">'
           f'<rect width="88" height="88" rx="18" fill="{background}"/>'
           f'<text x="44" y="56" font-family="Arial, sans-serif" font-size="32" font-weight="700" '
           f'text-anchor="middle" fill="{foreground}">{initials}</text></svg>')
    return "data:image/svg+xml," + quote(svg)


SIMPLE_FORM = {"sections": [{"title": "Student", "fields": [
    {"key": "student_first_name", "label": "Student first name", "type": "text", "required": True},
    {"key": "student_last_name", "label": "Student last name", "type": "text", "required": True},
    {"key": "parent_email", "label": "Parent email", "type": "email", "required": True},
]}]}

CONFIGS = {
    "cedar-music-school": {
        "school": {"slug": "cedar-music-school", "display_name": "Cedar Music School"},
        "form": SIMPLE_FORM,
    },
    "willow-swim-club": {
        "school": {"slug": "willow-swim-club", "display_name": "Willow Swim Club"},
        "form": SIMPLE_FORM,
    },
    "birch-art-studio": {
        "school": {"slug": "birch-art-studio", "display_name": "Birch Art Studio"},
        "form": SIMPLE_FORM,
    },
    "harbor-strings": {
        "school": {"slug": "harbor-strings", "display_name": "Harbor Strings Academy"},
        "form": SIMPLE_FORM,
        "scheduling": {
            "navigation": {"layout": "school", "simplified": True, "single_location": True,
                           "features": ["lessons", "workshops", "reservations"], "compact_schedule": True,
                           "schedule_sections": True, "programs_in_forms": True, "public_page_enabled": True},
            "workflows": {"class_setup": "requests", "direct_enrollment": True, "enrollment_linking": False,
                          "lesson_changes": "single", "lesson_self_booking": True,
                          "optional_features": ["recurring_lessons", "family_management"],
                          "reschedule_reason_required": False, "teacher_self_service": True},
        },
    },
    "stitch-story-studio": {
        "school": {"slug": "stitch-story-studio", "display_name": "Stitch & Story Studio"},
        "branding": {"tokens": {"brand": "#2f6f5e", "brand_soft": "#e6f2ee", "brand_selected": "#cde6dd",
                                "brand_strong": "#1f4d41", "focus": "#1f4d41"}},
        "scheduling": {},
    },
}

BOOKING_DEMOS = {
    "stitch-story-studio": {
        "name": "Stitch & Story Studio", "owner": "stitch.owner", "admin_branding": True, "logo_backdrop": "#202020",
        "logo": logo("SS", "#2f6f5e"), "price_cents": 6500, "policy_revision": "fixture-1",
        "locations": [{"name": "Pasadena, CA", "zone": "America/Los_Angeles"},
                      {"name": "Austin, TX", "zone": "America/Chicago"}],
        "design_group": "Design", "color_group": "Color", "age_group": "Age",
        "capabilities": ["workshops", "parties", "reservations"],
    },
}

SCHOOLS = [
    # slug, plan, logo
    ("cedar-music-school", "pro", logo("CM", "#7c3aed")),
    ("willow-swim-club", "trial", ""),
    ("birch-art-studio", "starter", logo("BA", "#b45309")),
    ("harbor-strings", "pro", logo("HS", "#1d4ed8")),
    ("stitch-story-studio", "pro", logo("SS", "#2f6f5e")),
]

PEOPLE = [
    # username, first, last, superuser
    ("ops.admin", "Avery", "Quinn", True),
    ("cedar.owner", "Mina", "Park", False),
    ("cedar.viewer", "Theo", "Grant", False),
    ("willow.owner", "Rosa", "Diaz", False),
    ("birch.owner", "Elliot", "Shaw", False),
    ("harbor.owner", "Priya", "Nair", False),
    ("harbor.teacher", "Jonas", "Weber", False),
    ("stitch.owner", "Hana", "Ito", False),
    # Never signs in: a sign-in updates last_login, which voids the password-reset token.
    ("reset.person", "Sam", "Reyes", False),
]

MEMBERSHIPS = [
    ("cedar.owner", "cedar-music-school", "owner"),
    ("cedar.viewer", "cedar-music-school", "viewer"),
    ("willow.owner", "willow-swim-club", "owner"),
    ("birch.owner", "birch-art-studio", "owner"),
    ("harbor.owner", "harbor-strings", "owner"),
]

SUBMISSIONS = [
    # school, public id, first, last, status, days ago
    ("cedar-music-school", "CMS1A2B3C4D5E6", "Lucia", "Moreno", "New", 0.3),
    ("cedar-music-school", "CMS2B3C4D5E6F7", "Felix", "Hart", "Enrolled", 3),
    ("cedar-music-school", "CMS3C4D5E6F7G8", "Nora", "Blake", "Waitlisted", 8),
    ("harbor-strings", "HSA4D5E6F7G8H9", "Kai", "Lund", "New", 1),
]


def seed():
    """Create the fixed shell dataset. Returns path placeholders and the users screens sign in as."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from core.models import TRIAL_LENGTH_DAYS, School, SchoolAdminMembership, Submission
    from scheduling.capabilities import CAPABILITIES
    from scheduling.models import LessonTeacher, Location, SchedulingMembership, SchedulingProfile

    User = get_user_model()
    schools = {}
    for slug, plan, logo_url in SCHOOLS:
        school = School.objects.create(slug=slug, display_name=CONFIGS[slug]["school"]["display_name"],
                                       website_url=f"https://{slug}.example.test", plan=plan, logo_url=logo_url)
        School.objects.filter(pk=school.pk).update(created_at=ago(200))
        schools[slug] = school
    # Trial ends in three days: the countdown banner shows in the final days only.
    # Four days left: inside the trial banner's countdown window.
    School.objects.filter(slug="willow-swim-club").update(trial_started_at=ago(TRIAL_LENGTH_DAYS - 4))
    # A failed renewal inside its grace period: access continues with a warning.
    School.objects.filter(slug="birch-art-studio").update(payment_grace_ends_at=FIXED_NOW + timedelta(days=4))

    users = {}
    for username, first, last, superuser in PEOPLE:
        user = User.objects.create_user(username=username, email=f"{username}@example.test",
                                        password="fixture-password", first_name=first, last_name=last,
                                        # School admins are staff, as real ones are; the teacher is not.
                                        is_superuser=superuser, is_staff=username != "harbor.teacher")
        User.objects.filter(pk=user.pk).update(date_joined=ago(300), last_login=ago(1))
        users[username] = user
    for username, slug, role in MEMBERSHIPS:
        SchoolAdminMembership.objects.create(user=users[username], school=schools[slug], role=role)

    for slug, public_id, first, last, status, days in SUBMISSIONS:
        submission = Submission.objects.create(
            school=schools[slug], public_id=public_id, form_key="enrollment", status=status,
            data={"student_first_name": first, "student_last_name": last,
                  "parent_email": f"{first.lower()}.{last.lower()}@example.test"})
        Submission.objects.filter(pk=submission.pk).update(created_at=ago(days), updated_at=ago(days))

    # The hosted booking flow runs only for demo schools with the experience flag (as Plushie).
    School.objects.filter(slug="stitch-story-studio").update(
        is_demo=True, feature_flags={"booking_experience_demo": True})

    harbor = SchedulingProfile.objects.create(school=schools["harbor-strings"], enabled=True,
                                              capabilities=list(CAPABILITIES), lessons_enabled=True)
    Location.objects.create(profile=harbor, name="Main studio")
    SchedulingMembership.objects.create(profile=harbor, user=users["harbor.owner"],
                                        role=SchedulingMembership.Role.OWNER)
    LessonTeacher.objects.create(profile=harbor, name="Jonas Weber", login_user=users["harbor.teacher"])

    stitch = SchedulingProfile.objects.create(school=schools["stitch-story-studio"], enabled=True,
                                              capabilities=list(CAPABILITIES))
    for name in ("Pasadena, CA", "Austin, TX"):
        Location.objects.create(profile=stitch, name=name)
    SchedulingMembership.objects.create(profile=stitch, user=users["stitch.owner"],
                                        role=SchedulingMembership.Role.OWNER)

    # Re-read: the token hashes last_login, which the queryset update above set in the database only.
    reset_user = User.objects.get(pk=users["reset.person"].pk)
    return {
        "enroll": "cedar-music-school",
        "trial": "willow-swim-club",
        "overdue": "birch-art-studio",
        "school": "harbor-strings",
        "bookings": "stitch-story-studio",
        "uid": urlsafe_base64_encode(force_bytes(reset_user.pk)),
        "token": default_token_generator.make_token(reset_user),
        "users": {
            "superuser": users["ops.admin"], "owner": users["cedar.owner"], "viewer": users["cedar.viewer"],
            "trial_owner": users["willow.owner"], "overdue_owner": users["birch.owner"],
            "school_owner": users["harbor.owner"], "teacher": users["harbor.teacher"],
            "bookings_owner": users["stitch.owner"],
        },
    }
