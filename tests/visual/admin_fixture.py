"""Fixed, fictional data for the school admin screens (dashboard, submissions, leads, reports,
programs, broadcasts, email templates and settings).

Builds on shell_fixture: the same five fictional schools and people, with Cedar Music School
given a realistic configuration (a sectioned enrollment form, database programs filling its
instrument field as SBMC and KidWorks do, custom statuses, relabelled lead stages)
and a working pipeline: submissions in every status with tags, follow-ups and notes; leads at
each stage, one converted; programs with sessions; email templates and a custom token; a sent
broadcast. Cedar is on Pro with the operator-only features (broadcasts, student tags, email
branding) switched on; Birch Art Studio stays on Starter with defaults, so plan gating shows.

No customer names, brand assets or wall-clock values: every timestamp derives from FIXED_NOW
and every identifier is explicit.
"""
import copy
from datetime import timedelta

from shell_fixture import BOOKING_DEMOS, CONFIGS as SHELL_CONFIGS, DEMO_TOKEN_ID, FIXED_NOW, ago  # noqa: F401
from shell_fixture import seed as shell_seed

CEDAR = "cedar-music-school"

CEDAR_FORM = {"sections": [
    {"title": "Student", "fields": [
        {"key": "student_first_name", "label": "Student first name", "type": "text", "required": True},
        {"key": "student_last_name", "label": "Student last name", "type": "text", "required": True},
        {"key": "date_of_birth", "label": "Date of birth", "type": "date", "required": True},
        {"key": "instrument", "label": "Instrument", "type": "select", "required": True, "options": [
            {"value": "piano", "label": "Piano"}, {"value": "violin", "label": "Violin"},
            {"value": "guitar", "label": "Guitar"}, {"value": "voice", "label": "Voice"}]},
        {"key": "experience", "label": "Experience", "type": "radio", "required": True, "options": [
            {"value": "new", "label": "New to lessons"}, {"value": "some", "label": "1-2 years"},
            {"value": "experienced", "label": "3+ years"}]},
    ]},
    {"title": "Parent or guardian", "fields": [
        {"key": "parent_name", "label": "Parent or guardian name", "type": "text", "required": True},
        {"key": "parent_email", "label": "Parent email", "type": "email", "required": True},
        {"key": "parent_phone", "label": "Phone", "type": "tel", "required": False},
    ]},
    {"title": "Scheduling", "fields": [
        {"key": "preferred_days", "label": "Preferred days", "type": "multiselect", "required": False, "options": [
            {"value": "mon", "label": "Monday"}, {"value": "wed", "label": "Wednesday"},
            {"value": "sat", "label": "Saturday"}]},
        {"key": "notes", "label": "Anything we should know?", "type": "textarea", "required": False},
        {"key": "photo_consent", "label": "I agree to studio photos being shared with families", "type": "checkbox",
         "required": False},
    ]},
]}

CONFIGS = copy.deepcopy(SHELL_CONFIGS)
CONFIGS[CEDAR] = {
    "school": {"slug": CEDAR, "display_name": "Cedar Music School"},
    # Programs come from the database and fill the instrument field (as SBMC and KidWorks).
    "program_field_key": "instrument",
    "form": CEDAR_FORM,
    "admin": {
        "submission_statuses": ["New", "Under Review", "Trial Lesson", "Enrolled", "Waitlisted", "Declined"],
        "default_submission_status": "New",
        "lead_workflow": {
            "status_labels": {"trial_scheduled": "Trial lesson booked", "trial_completed": "Trial lesson done"},
        },
    },
    "leads": {"form_title": "Ask about lessons", "cta_text": "Ask about lessons",
              "success_message": "Thanks! We reply within two business days."},
}

# public id, first, last, instrument, status, days ago, tags, follow-up (days from now), contacted (days ago)
SUBMISSIONS = [
    ("CMS4D5E6F7G8H9", "Ava", "Lindqvist", "piano", "New", 0.2, ["Sibling"], None, None),
    ("CMS5E6F7G8H9J1", "Mateo", "Ruiz", "violin", "New", 1.5, [], -1, None),
    ("CMS6F7G8H9J1K2", "Hazel", "Okafor", "voice", "Under Review", 2, ["Scholarship"], 0, 1),
    ("CMS7G8H9J1K2L3", "Theo", "Marsh", "guitar", "Trial Lesson", 4, [], 3, 2),
    ("CMS8H9J1K2L3M4", "Isla", "Brennan", "piano", "Enrolled", 12, ["Sibling", "Returning"], None, 10),
    ("CMS9J1K2L3M4N5", "Ravi", "Desai", "violin", "Waitlisted", 15, [], 7, 14),
    ("CMSA1K2L3M4N5P", "June", "Takahashi", "piano", "Declined", 30, [], None, 28),
]

# public id, name, status, source, days ago, follow-up (days from now)
LEADS = [
    ("LDCED0000001", "Priya Raman", "new", "website", 0.5, None),
    ("LDCED0000002", "Owen Fischer", "contacted", "referral", 3, 1),
    ("LDCED0000003", "Lena Novak", "trial_scheduled", "social", 6, 2),
    ("LDCED0000004", "Sam Achebe", "trial_completed", "event", 9, -1),
    ("LDCED0000005", "Mia Castillo", "enrolled", "walk_in", 20, None),
    ("LDCED0000006", "Noah Berg", "lost", "phone", 25, None),
]


def create_submissions(school, rows, programs, tags):
    """Submissions answering the music form (CEDAR_FORM), one per row of SUBMISSIONS' shape."""
    from core.models import Submission
    for public_id, first, last, instrument, status, days, tag_names, follow_up, contacted in rows:
        submission = Submission.objects.create(
            school=school, public_id=public_id, form_key="default", status=status,
            status_token=f"fixture-status-{public_id.lower()}",
            program=programs[instrument],
            data={"student_first_name": first, "student_last_name": last, "date_of_birth": "2015-04-12",
                  "instrument": instrument, "experience": "some", "parent_name": f"Alex {last}",
                  "parent_email": f"{first.lower()}.{last.lower()}@example.test", "parent_phone": "(555) 010-2030",
                  "preferred_days": ["mon", "sat"], "notes": "Prefers late afternoon lessons.", "photo_consent": True},
            internal_notes="Called about trial times." if contacted else "",
            next_follow_up_at=FIXED_NOW + timedelta(days=follow_up) if follow_up is not None else None,
            last_contacted_at=ago(contacted) if contacted is not None else None)
        Submission.objects.filter(pk=submission.pk).update(created_at=ago(days), updated_at=ago(days))
        submission.tags.set([tags[name] for name in tag_names])


def create_leads(school, rows):
    """Leads at the stages given, one per row of LEADS' shape."""
    from core.models import Lead
    for public_id, name, status, source, days, follow_up in rows:
        lead = Lead.objects.create(
            school=school, public_id=public_id, name=name, email=name.lower().replace(" ", ".") + "@example.test",
            phone="(555) 010-4050", interested_in_label="Piano", interested_in_value="piano", source=source,
            status=status, notes="Asked about Saturday times." if status != "new" else "",
            next_follow_up_at=FIXED_NOW + timedelta(days=follow_up) if follow_up is not None else None,
            last_contacted_at=ago(days - 1) if status != "new" else None,
            lost_reason="Chose a closer studio" if status == "lost" else "")
        Lead.objects.filter(pk=lead.pk).update(created_at=ago(days), updated_at=ago(days))


def seed():
    """The shell dataset plus Cedar's pipeline. Returns path placeholders and the users screens sign in as."""
    from core.models import (BroadcastMessage, BroadcastRecipient, DraftSubmission, Lead, School, SchoolAdminMembership,
                             SchoolCustomToken, SchoolEmailTemplate, SchoolProgram, SchoolSession, StudentTag,
                             Submission)
    from django.contrib.auth import get_user_model

    placeholders = shell_seed()
    users = placeholders["users"]
    cedar = School.objects.get(slug=CEDAR)
    cedar.feature_flags = {"broadcast_enabled": True, "student_tags_enabled": True, "enable_email_branding": True}
    cedar.save(update_fields=["feature_flags"])

    editor = get_user_model().objects.create_user(
        username="cedar.editor", email="cedar.editor@example.test", password="fixture-password",
        first_name="Ines", last_name="Moreau", is_staff=True)
    get_user_model().objects.filter(pk=editor.pk).update(date_joined=ago(120), last_login=ago(2))
    SchoolAdminMembership.objects.create(user=editor, school=cedar, role="editor")

    tags = {name: StudentTag.objects.create(school=cedar, name=name) for name in ("Returning", "Scholarship", "Sibling")}

    # Program codes are the instrument values submissions store (School.program_field_key).
    School.objects.filter(pk=cedar.pk).update(program_field_key="instrument")
    programs = {}
    for order, (code, name, capacity, waitlist, active) in enumerate((
            ("piano", "Piano lessons", 24, False, True), ("violin", "Violin lessons", 12, True, True),
            ("voice", "Voice lessons", 8, False, True), ("guitar", "Guitar lessons", 10, False, False)), 1):
        programs[code] = SchoolProgram.objects.create(school=cedar, name=name, code=code, display_order=order,
                                                      capacity=capacity, waitlist_enabled=waitlist, is_active=active)
    start = FIXED_NOW.date() + timedelta(days=20)
    for code, names in (("piano", ("Winter weekday", "Winter Saturday")), ("violin", ("Winter ensemble",))):
        for order, name in enumerate(names, 1):
            SchoolSession.objects.create(program=programs[code], name=name, code=f"{code}-w{order}", display_order=order,
                                         start_date=start, end_date=start + timedelta(days=84),
                                         capacity=programs[code].capacity)
    piano = programs["piano"]

    # Numbered by Submission.save after the shell's three Cedar submissions.
    create_submissions(cedar, SUBMISSIONS, programs, tags)
    create_leads(cedar, LEADS)
    # The detail page reuses a lead's open enrollment draft and shows its resume link: create
    # it here so the link's token is fixed rather than generated on first view.
    trial_lead = Lead.objects.get(public_id="LDCED0000003")
    DraftSubmission.objects.create(school=cedar, lead=trial_lead, email=trial_lead.email, data={},
                                   token="fixture-resume-ldced0000003")
    enrolled = Submission.objects.get(public_id="CMS8H9J1K2L3M4")
    Lead.objects.filter(public_id="LDCED0000005").update(converted_submission=enrolled)

    SchoolEmailTemplate.objects.create(school=cedar, name="Trial lesson invitation", subject="Your trial lesson at Cedar",
                                       body="Hi {{first_name}},\n\nWe would love to meet you for a trial lesson at {{school_name}}.")
    SchoolEmailTemplate.objects.create(school=cedar, name="Waitlist update", subject="Waitlist update",
                                       body="Hi {{first_name}},\n\nA place in {{program}} may open before {{recital_date}}.", is_active=False)
    SchoolCustomToken.objects.create(school=cedar, key="recital_date", label="Recital date")

    # Sent to the families matching its filter: the shell's and this fixture's enrolled students.
    enrolled_families = list(Submission.objects.filter(school=cedar, status="Enrolled").order_by("pk"))
    broadcast = BroadcastMessage.objects.create(
        school=cedar, subject="Winter recital dates", body="Our winter recital is on Saturday, December 12.",
        include_leads=False, include_submissions=True, submissions_filter={"statuses": ["Enrolled"]},
        created_by=users["owner"], recipient_count=len(enrolled_families), sent_count=len(enrolled_families),
        delivery_state="complete")
    BroadcastMessage.objects.filter(pk=broadcast.pk).update(sent_at=ago(3))  # sent_at is auto_now_add
    for submission in enrolled_families:
        data = submission.data
        BroadcastRecipient.objects.create(
            broadcast=broadcast, email=data["parent_email"], source="submission", source_id=submission.pk,
            name=data.get("parent_name") or f"{data['student_first_name']} {data['student_last_name']}",
            status="sent")

    # The overdue school has no email branding, so its template editor is the legacy form: give it a custom token.
    SchoolCustomToken.objects.create(school=School.objects.get(slug=placeholders["overdue"]), key="teacher",
                                     label="Teacher name")

    # Willow's trial needs activation by Pontora, so its billing page shows "pending" (not editable in the UI).
    School.objects.filter(slug=placeholders["trial"]).update(trial_requires_activation=True)

    placeholders.update(
        submission=Submission.objects.get(public_id="CMS6F7G8H9J1K2").pk,
        lead=Lead.objects.get(public_id="LDCED0000003").pk,
        program=piano.pk,
        session=piano.sessions.first().pk,
        template=SchoolEmailTemplate.objects.get(name="Trial lesson invitation").pk,
        broadcast=broadcast.pk,
    )
    users["editor"] = editor
    return placeholders


def broadcast_draft(school_slug):
    """A composed broadcast awaiting preview, as the compose form leaves it in the session."""
    from core.models import School
    return {"school_id": School.objects.get(slug=school_slug).pk, "subject": "Spring recital rehearsal schedule",
            "body": "Hello {{parent_name}},\n\nRehearsals for the spring recital start next week.",
            "cc_email": "", "bcc_email": "", "include_leads": False, "include_submissions": True,
            "leads_filter": {"statuses": [], "programs": []},
            "submissions_filter": {"programs": [], "tags": [], "extra_emails": [], "excluded_emails": [], "resend_id": None}}
