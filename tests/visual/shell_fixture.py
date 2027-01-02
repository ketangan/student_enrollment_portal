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


def payment_bills(settings, users, monkeypatch):
    """Standalone sample bills in a mixed school and a booking-only shell."""
    from core.models import School, SchoolAdminMembership
    from uuid import uuid4
    from core.payments import checkout, customer, refunds, requests
    from core.payments.notifications import notify_booking_failure
    from core.tests.payment_simulator import decline, request_session
    from core.payments.models import PaymentAccount
    from core.tests.test_standalone_payments import event, issue, result

    settings.PAYMENTS_STRIPE_TEST_SECRET_KEY = "sk_test_synthetic"
    settings.PAYMENTS_STRIPE_TEST_ACCOUNT_ID = "acct_synthetic"
    settings.PAYMENTS_STRIPE_TEST_METHOD_CONFIG = "pmc_synthetic"
    settings.PAYMENTS_STRIPE_TEST_WEBHOOK_SECRET = "whsec_synthetic"
    school = School.objects.get(slug="harbor-strings")
    school.is_demo = True
    school.save(update_fields=["is_demo"])
    booking = School.objects.get(slug="stitch-story-studio")
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True, booking.pk: True}
    SchoolAdminMembership.objects.create(school=booking, user=users["owner"], role="owner")
    for studio in (school, booking):
        PaymentAccount.objects.create(school=studio, scope="platform_demo", reference="acct_synthetic", enabled=True)
    actor = users["school_owner"]
    paid = issue(actor, school, description="Theory workbook", student_name="Sofia", payer_name="Ana",
                 amount_cents=3850, due_date=FIXED_NOW.date())
    checkout.apply_event(event(requests.prepare(actor, school, paid.order.public_id)))
    unpaid = issue(actor, school, description="Sheet music pack", student_name="Taylor", payer_name="Jordan",
                   amount_cents=3200, due_date=FIXED_NOW.date())
    issue(users["bookings_owner"], booking, description="Clay workshop")
    links = {"review": customer.payment_url(unpaid), "received": customer.payment_url(paid)}
    for state in ("waiting", "declined", "pending", "partial", "returned"):
        bill = issue(actor, school, description="Recital fee", payer_name="Casey")
        links[state] = customer.payment_url(bill)
        attempt = requests.prepare(actor, school, bill.order.public_id)
        if state == "waiting":
            session = request_session(attempt)
            attempt.cancel_url = links[state] + "?resume=fixture"
            attempt.save(update_fields=["cancel_url"])
            checkout.apply_snapshot(attempt, session)
            monkeypatch.setattr(checkout.gateway, "retrieve_order_checkout", request_session)
            continue
        if state == "declined":
            notify_booking_failure(decline(attempt))
            checkout.apply_event(event(attempt, expired=True))
            continue
        checkout.apply_event(event(attempt))
        refund = requests.approve_refund(actor, school, bill.order.public_id, key=uuid4(),
                                         attempt_id=attempt.public_id, amount_cents=5000 if state == "returned" else 1250)
        if state != "pending":
            refunds.apply_snapshot(refund, result(refund))
    return {"unpaid_bill": str(unpaid.order.public_id), "paid_bill": str(paid.order.public_id),
            **monthly_bills(actor, school),
            **{f"{name}_token": url.split("/")[-2] for name, url in links.items()}}


def monthly_bills(actor, school):
    from uuid import uuid4
    from core.payments import recurring, recurring_links
    from core.tests.test_recurring_payments import charge, data, evidence, failed

    ids = {}
    services = {}
    for state, student, name in [
        ("draft", "Mina", "Cello lessons"), ("ending", "Nico", "Music theory"),
        ("reversed_agreement", "Eli", "Voice lessons"),
        ("offered", "Quinn", "Flute lessons"),
        ("stopping", "Casey", "Piano lessons"), ("review_agreement", "Sara", "Guitar"),
        ("active_agreement", "Theo", "Cello lessons"), ("failed_agreement", "Iris", "Violin lessons"),
    ]:
        fields = data()
        fields["service_key"] = services.setdefault(name, fields["service_key"])
        item = recurring.offer(actor, school, **{**fields, "student_name": student, "description": name},
                               billing_payer_key=uuid4(), payer_name="Jordan " + student,
                               payer_email=student.lower() + "@example.test")
        ids[state] = str(item.public_id)
        if state == "draft":
            continue
        if state == "offered":
            recurring_links.issue(actor, school, item.public_id, "")
            item.refresh_from_db()
            ids["monthly_token"] = recurring_links.authorization_url(item).split("/")[-2]
            continue
        proof = evidence(recurring.prepare_setup(actor, school, item.public_id))
        recurring.confirm_setup(school, **proof)
        binding = proof["binding"]
        snapshot = charge(binding)
        bill = recurring.record_invoice(school, failed(snapshot) if state == "failed_agreement" else snapshot)
        if state == "active_agreement":
            ids["monthly_bill"] = str(bill.public_id)
        elif state == "stopping":
            ids["refunding_bill"] = str(bill.public_id)
            recurring.request_cancel(actor, school, item.public_id)
            recurring.approve_refund(actor, school, item.public_id, invoice_id=bill.public_id,
                                     key=uuid4(), amount_cents=1200, expected_net_cents=5000)
        elif state in ("ending", "reversed_agreement"):
            recurring.confirm_cancellation(school, binding, status="ending",
                                           effective_at=FIXED_NOW + timedelta(days=30))
            if state == "reversed_agreement":
                recurring.confirm_cancellation(school, binding, status="active", effective_at=None)
        elif state == "review_agreement":
            ids["flagged_bill"] = str(bill.public_id)
            recurring._review(item, "second_payment", binding, snapshot=snapshot)
    return ids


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
