"""Fixed, fictional Ops data for visual baselines.

Every visible value is explicit: no Faker, no random identifiers and no wall-clock
time, so two captures of the same code produce the same pixels. Names and domains
are invented (.test); no customer or prospect data is used.
"""
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone

FIXED_NOW = datetime(2026, 11, 10, 18, 0, tzinfo=dt_timezone.utc)
DEMO_TOKEN = uuid.UUID("6f1c2a5e-0d4b-4c3e-9a51-2b7d8e9f0a11")


def ago(days=0, hours=0, minutes=0):
    return FIXED_NOW - timedelta(days=days, hours=hours, minutes=minutes)


SCHOOLS = [
    # slug, name, environment, plan, active, created (days ago)
    ("harbor-arts-academy", "Harbor Arts Academy", "production", "pro", True, 220),
    ("maplewood-learning", "Maplewood Learning (demo)", "demo", "trial", True, 12),
    ("cedar-music-school", "Cedar Music School", "production", "trial", True, 26),
    ("willow-swim-club", "Willow Swim Club", "production", "trial", True, 45),
    ("oak-hill-tutoring", "Oak Hill Tutoring", "production", "trial", True, 3),
    ("riverside-dance", "Riverside Dance Collective", "production", "starter", False, 320),
]

PEOPLE = [
    # username, first, last, email, superuser, staff, active, joined (days ago)
    ("ops_admin", "Avery", "Quinn", "avery.quinn@pontora.test", True, True, True, 400),
    ("support.staff", "Robin", "Patel", "robin.patel@pontora.test", False, True, True, 150),
    ("jordan.lee", "Jordan", "Lee", "jordan.lee@harbor-arts.test", False, True, True, 210),
    ("sam.rivera", "Sam", "Rivera", "sam.rivera@harbor-arts.test", False, True, True, 120),
    ("demo.prospect", "Casey", "Morgan", "casey.morgan@maplewood.test", False, True, True, 11),
    ("lena.cho", "Lena", "Cho", "lena.cho@cedar-music.test", False, True, True, 25),
    ("former.teacher", "Drew", "Hale", "drew.hale@riverside-dance.test", False, False, False, 300),
]

MEMBERSHIPS = [
    ("jordan.lee", "harbor-arts-academy", "owner"),
    ("sam.rivera", "harbor-arts-academy", "editor"),
    ("demo.prospect", "maplewood-learning", "owner"),
    ("lena.cho", "cedar-music-school", "owner"),
    ("former.teacher", "riverside-dance", "viewer"),
]

SUBMISSIONS = [
    # school, public id, first, last, status, form, days ago
    ("harbor-arts-academy", "HAA7Q2M4K9X1B3", "Mia", "Alvarez", "New", "enrollment", 0.2),
    ("harbor-arts-academy", "HAA8R3N5L0Y2C4", "Noah", "Bennett", "Tour Scheduled", "enrollment", 1),
    ("harbor-arts-academy", "HAA9S4P6M1Z3D5", "Ava", "Chen", "Enrolled", "enrollment", 4),
    ("harbor-arts-academy", "HAA0T5Q7N2A4E6", "Liam", "Dubois", "Waitlisted", "summer-camp", 9),
    ("harbor-arts-academy", "HAA1U6R8P3B5F7", "Zoe", "Ellis", "Declined", "enrollment", 30),
    ("maplewood-learning", "MPL2V7S9Q4C6G8", "Ethan", "Fischer", "New", "enrollment", 2),
    ("maplewood-learning", "MPL3W8T0R5D7H9", "Isla", "Garcia", "Enrolled", "enrollment", 6),
    ("cedar-music-school", "CDR4X9U1S6E8J0", "Owen", "Hughes", "New", "enrollment", 3),
]

LEADS = [
    # school, public id, name, email, status, source, days ago, converts submission
    ("harbor-arts-academy", "LHA5Y0V2T7F9K1", "Priya Nair", "priya.nair@example.test", "new", "website", 0.5, None),
    ("harbor-arts-academy", "LHA6Z1W3U8G0L2", "Marcus Ortiz", "marcus.ortiz@example.test", "contacted", "referral", 2, None),
    ("harbor-arts-academy", "LHA7A2X4V9H1M3", "Hannah Kim", "hannah.kim@example.test", "trial_scheduled", "social", 5, None),
    ("harbor-arts-academy", "LHA8B3Y5W0J2N4", "Ava Chen (parent)", "chen.family@example.test", "enrolled", "event", 12, "HAA9S4P6M1Z3D5"),
    ("maplewood-learning", "LMP9C4Z6X1K3P5", "Theo Walsh", "theo.walsh@example.test", "trial_completed", "website_lead_form", 3, None),
    ("cedar-music-school", "LCD0D5A7Y2L4Q6", "Grace Park", "grace.park@example.test", "lost", "phone", 20, None),
]

INCIDENTS = [
    # title, status, severity, school, user, days ago, symptoms, root cause, resolution, prevention
    ("Enrollment confirmation emails delayed", "open", "high", "harbor-arts-academy", None, 0.3,
     "Parents report confirmation emails arriving 40 minutes late.", "", "", ""),
    ("Owner cannot sign in after password reset", "monitoring", "medium", None, "jordan.lee", 3,
     "Password reset link opened twice; second attempt shows an expired link.",
     "Reset tokens are single use; the first open consumed it.",
     "Sent a fresh reset link and confirmed sign-in.", "Explain single-use links in the reset email."),
    ("Nightly export finished late", "resolved", "low", None, None, 14,
     "The nightly CSV export completed at 06:40 instead of 03:00.",
     "A long-running report query blocked the export worker.",
     "Added an index and re-ran the export.", "Alert when the export exceeds two hours."),
]


def seed():
    """Create the fixed Ops dataset. Returns path placeholders for the inventory."""
    from django.contrib.auth import get_user_model
    from core.models import (DemoAccessToken, Lead, OnboardingChecklistItem, OpsIncident, School,
                             SchoolAdminMembership, Submission)
    from scheduling.models import SchedulingProfile

    User = get_user_model()
    schools = {}
    for slug, name, environment, plan, active, created in SCHOOLS:
        school = School.objects.create(
            slug=slug, display_name=name, website_url=f"https://{slug}.example.test", plan=plan,
            is_active=active, is_demo=environment == "demo")
        schools[slug] = school
        School.objects.filter(pk=school.pk).update(created_at=ago(created))

    harbor = schools["harbor-arts-academy"]
    School.objects.filter(pk=harbor.pk).update(
        stripe_customer_id="cus_fixture_harbor", stripe_subscription_id="sub_fixture_harbor",
        stripe_subscription_status="active", stripe_current_period_end=FIXED_NOW + timedelta(days=19),
        activity_tracking_enabled=True)
    SchedulingProfile.objects.create(school=harbor, enabled=True)
    # Trial states: five days left, expired, and awaiting the written go-live notice.
    School.objects.filter(slug="cedar-music-school").update(trial_started_at=ago(25))
    School.objects.filter(slug="willow-swim-club").update(trial_started_at=ago(44))
    # save() starts trial clocks on creation; this one waits for the go-live notice.
    School.objects.filter(slug="oak-hill-tutoring").update(trial_requires_activation=True, trial_started_at=None)
    School.objects.filter(slug="maplewood-learning").update(trial_started_at=ago(12))

    users = {}
    for username, first, last, email, superuser, staff, active, joined in PEOPLE:
        user = User.objects.create_user(username=username, email=email, password="fixture-password",
                                        first_name=first, last_name=last, is_superuser=superuser,
                                        is_staff=staff, is_active=active)
        User.objects.filter(pk=user.pk).update(date_joined=ago(joined), last_login=ago(min(joined, 1)))
        users[username] = user
    for index, (username, slug, role) in enumerate(MEMBERSHIPS):
        membership = SchoolAdminMembership.objects.create(user=users[username], school=schools[slug], role=role,
                                                          is_active=username != "former.teacher")
        SchoolAdminMembership.objects.filter(pk=membership.pk).update(created_at=ago(100 - index))

    submissions = {}
    for slug, public_id, first, last, status, form_key, days in SUBMISSIONS:
        submission = Submission.objects.create(
            school=schools[slug], public_id=public_id, form_key=form_key, status=status,
            data={"first_name": first, "last_name": last, "email": f"{first.lower()}@example.test"})
        Submission.objects.filter(pk=submission.pk).update(created_at=ago(days), updated_at=ago(days))
        submissions[public_id] = submission

    for slug, public_id, name, email, status, source, days, converted in LEADS:
        lead = Lead.objects.create(school=schools[slug], public_id=public_id, name=name, email=email,
                                   phone="(310) 555-0100", status=status, source=source,
                                   interested_in_label="Beginner program", interested_in_value="beginner",
                                   converted_submission=submissions.get(converted))
        Lead.objects.filter(pk=lead.pk).update(created_at=ago(days), updated_at=ago(days),
                                               converted_at=ago(days - 1) if converted else None)

    for title, status, severity, slug, username, days, symptoms, cause, resolution, prevention in INCIDENTS:
        incident = OpsIncident.objects.create(
            title=title, occurred_at=ago(days), status=status, severity=severity,
            affected_school=schools.get(slug), affected_user=users.get(username), symptoms=symptoms,
            root_cause=cause, resolution=resolution, prevention_notes=prevention, created_by=users["ops_admin"],
            resolved_at=ago(days - 1) if status == "resolved" else None)
        OpsIncident.objects.filter(pk=incident.pk).update(created_at=ago(days))

    DemoAccessToken.objects.create(
        token=DEMO_TOKEN, school=schools["maplewood-learning"], expires_at=FIXED_NOW + timedelta(days=4),
        created_by=users["ops_admin"], last_used_at=ago(1, hours=3), purpose=DemoAccessToken.PURPOSE_DEMO,
        destination="enrollment", recipient=users["demo.prospect"],
        pages_visited=["/schools/maplewood-learning/admin/", "/schools/maplewood-learning/admin/submissions/"])
    DemoAccessToken.objects.filter(token=DEMO_TOKEN).update(created_at=ago(10))

    for key in ("school_created", "plan_configured", "admin_invited", "branding_configured"):
        OnboardingChecklistItem.objects.create(school=harbor, item=key, completed_at=ago(200),
                                               completed_by=users["ops_admin"])

    _audit(users, schools, submissions["HAA9S4P6M1Z3D5"])
    from core.models import OpsError
    for index, closed in enumerate((False, True), 1):
        OpsError.objects.create(
            fingerprint=f"fixture-{index}", reference=uuid.UUID(int=index), school=schools["harbor-arts-academy"],
            environment="production", summary="Booking email could not be delivered", severity="Error",
            source="scheduling.messaging.finish", occurrences=3, first_seen=ago(days=2), last_seen=ago(hours=index),
            resolved_at=ago(minutes=15) if closed else None, resolved_by="ops_admin" if closed else "")
    return {
        "customer": harbor.slug,
        "demo": "maplewood-learning",
        "pending_trial": "oak-hill-tutoring",
        "user": str(users["jordan.lee"].pk),
        "incident": str(OpsIncident.objects.get(title=INCIDENTS[1][0]).pk),
        "signed_in": users["ops_admin"],
    }


def _audit(users, schools, submission):
    """Varied audit history, plus enough page views to paginate (50 per page)."""
    from core.models import AdminAuditLog

    admin, owner = users["ops_admin"], users["jordan.lee"]
    harbor = schools["harbor-arts-academy"]
    entries = [
        (admin, "change", "core.school", harbor.pk, str(harbor), "production",
         {"name": "edit_school", "changes": {"plan": {"old": "starter", "new": "pro"}}}),
        (owner, "action", "core.submission", submission.pk, str(submission), "production",
         {"name": "status_update", "from": "New", "to": "Enrolled"}),
        (owner, "action", "core.school", harbor.pk, str(harbor), "production",
         {"name": "page_view", "page": "submission_detail", "submission_id": submission.pk,
          "student": "Ava Chen"}),
        (admin, "add", "core.school", schools["oak-hill-tutoring"].pk, "Oak Hill Tutoring", "production",
         {"name": "create_school", "slug": "oak-hill-tutoring", "plan": "trial"}),
        (admin, "add", "core.schooladminmembership", owner.pk, "jordan.lee@harbor-arts.test → harbor-arts-academy",
         "production", {"name": "add_member", "email": "jordan.lee@harbor-arts.test", "school": harbor.slug}),
        (owner, "action", "auth.user", owner.pk, "jordan.lee", "production", {"name": "login_ok"}),
        (None, "action", "auth.user", owner.pk, "jordan.lee", "production",
         {"name": "login_fail", "username_attempted": "jordan.lee"}),
        (owner, "action", "core.demoaccesstoken", 1, "Onboarding", "production", {"name": "demo_access"}),
        (None, "action", "auth.user", owner.pk, "jordan.lee", "production",
         {"name": "demo_access_fail", "reason": "Expired or revoked"}),
        (admin, "add", "core.demoaccesstoken", schools["maplewood-learning"].pk, "Maplewood Learning (demo)", "demo",
         {"name": "generate_demo_token", "days": 14}),
        (admin, "change", "auth.user", owner.pk, "jordan.lee", "production",
         {"name": "edit_user", "changes": {"first_name": {"old": "Jordy", "new": "Jordan"}}}),
    ]
    rows = []
    for actor, action, model, object_id, label, environment, extra in entries:
        rows.append(AdminAuditLog(actor=actor, action=action, model_label=model, object_id=str(object_id),
                                  object_repr=label, environment=environment, extra=extra,
                                  ip_address="203.0.113.10", path="/ops/"))
    pages = [("dashboard", ""), ("submissions_list", "submissions/"), ("leads_list", "leads/"), ("reports", "reports/")]
    for index in range(52):
        rows.append(AdminAuditLog(actor=owner, action="action", model_label="core.school", object_id=str(harbor.pk),
                                  object_repr=str(harbor), environment="production",
                                  path=f"/schools/{harbor.slug}/admin/{pages[index % 4][1]}",
                                  extra={"name": "page_view", "page": pages[index % 4][0]},
                                  ip_address="198.51.100.24"))
    for index, entry in enumerate(rows):
        if entry.extra.get("name") in ("login_fail", "demo_access_fail"):
            entry.actor_type = "visitor"
        if entry.extra.get("name", "").startswith("demo_access"):
            entry.user_agent = "iPhone Safari/605"
            entry.path = "/demo-access/"
        entry.save()
        AdminAuditLog.objects.filter(pk=entry.pk).update(created_at=ago(hours=index * 3 + 1))
    for seconds in range(7):
        view = AdminAuditLog.objects.create(actor=owner, action="action", model_label="core.school",
            ip_address=("192.0.2.10", "2001:db8::42", None)[seconds % 3],
            object_id=str(harbor.pk), object_repr=str(harbor), environment="production",
            path=f"/schools/{harbor.slug}/admin/submissions/", extra={"name": "page_view", "page": "submissions_list"})
        AdminAuditLog.objects.filter(pk=view.pk).update(created_at=FIXED_NOW - timedelta(seconds=seconds))
