"""Read-only projection for the Ops audit table. Never infer a school from the actor."""
import re

from django.contrib.auth import get_user_model
from django.db.models import BigIntegerField, Case, CharField, F, OuterRef, Q, Subquery, Value, When
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce
from django.urls import reverse

from core.models import DemoAccessToken, Lead, School, SchoolEmailTemplate, SchoolProgram, Submission
from core.services.audit_display import group_page_views
from core.services.portal_environment import school_environment, scope_schools, scope_users


# Keep the old action codes usable in saved filters; the verb is for presentation.
VERBS = {
    "View": ("page_view",),
    "Login": ("login_ok", "demo_access"),
    "Failed login": ("login_fail", "demo_access_fail"),
    "Export": ("export", "export_csv"),
    "Create": ("lead_created", "lead_created_from_public_form", "member_added", "program_created",
               "email_template_created", "post_public_note", "generate_demo_token"),
    "Delete": ("program_deleted", "email_template_deleted", "member_removed"),
    "Send": ("manual_message_sent",),
    "Update": ("inline_status_update", "bulk_status_update", "status_update", "lead_status_update",
               "lead_update", "submission_update", "member_role_changed", "auto_enrolled",
               "auto_waitlisted", "follow_up_set", "start_enrollment", "ops_password_reset",
               "update_smtp", "clear_smtp", "audit_level_updated"),
}
PAGES = {
    "dashboard": ("Dashboard", "school_dashboard"),
    "submissions_list": ("Submissions list", "school_submissions"),
    "leads_list": ("Leads list", "school_leads"),
    "reports": ("Reports", "school_reports"),
}
# Other screens use the full summary. Avoid repeating personal data in the overview.
SHORT_SUMMARIES = {
    "lead_created": "Created lead",
    "manual_message_sent": "Sent email",
    "member_added": "Added team member",
    "member_removed": "Removed team member",
    "member_role_changed": "Changed team member role",
    "update_smtp": "Updated SMTP settings",
}


def _numeric(value):
    # Legacy object IDs can also be UUIDs or free text. Guard the cast itself.
    return Case(When(**{value + "__regex": r"^[1-9][0-9]{0,17}$"},
                     then=Cast(value, BigIntegerField())))


def with_audit_targets(qs, school=None):
    """Resolve the same school for filtering (before paging) and rendering."""
    from scheduling.models import SchedulingProfile

    # Indexed lookups only for the applicable branch. A membership ID can mean a
    # user ID in Ops, so use recorded school evidence, never a membership lookup.
    related = (Submission, Lead, SchoolProgram, SchoolEmailTemplate, DemoAccessToken, SchedulingProfile)
    relations = [
        When(model_label__iexact=model._meta.label_lower,
             then=Subquery(model.objects.filter(pk=OuterRef("record_pk")).values("school_id")[:1]))
        for model in related
    ]
    qs = qs.alias(
        record_pk=_numeric("object_id"),
        recorded_school=KT("extra__school_id"),
        viewed_id=KT("extra__submission_id"),
        recorded_slug=Coalesce(KT("extra__school_slug"), KT("extra__school")),
        recorded_profile=KT("extra__scheduling_profile_id"),
    ).alias(profile_pk=_numeric("recorded_profile"))
    if school:
        # Match candidate IDs in sets before resolving conflicting evidence.
        def keys(model):
            return model.objects.filter(school=school).order_by().values_list(Cast("pk", CharField()), flat=True)

        candidates = (Q(model_label__iexact="core.school", object_id=str(school.pk)) |
                      Q(recorded_school=str(school.pk)) | Q(recorded_slug=school.slug) |
                      Q(recorded_profile__in=keys(SchedulingProfile)))
        for model in related:
            candidates |= Q(model_label__iexact=model._meta.label_lower, object_id__in=keys(model))
        qs = qs.filter(candidates, environment=school_environment(school))

    qs = qs.annotate(
        target_school_id=Coalesce(
            Case(When(model_label__iexact="core.school", then=F("record_pk"))),
            _numeric("recorded_school"),
            Case(When(recorded_slug__isnull=False, then=Subquery(
                School.objects.filter(slug=OuterRef("recorded_slug")).values("pk")[:1]))),
            Case(When(recorded_profile__isnull=False, then=Subquery(
                SchedulingProfile.objects.filter(pk=OuterRef("profile_pk")).values("school_id")[:1]))),
            Case(*relations, output_field=BigIntegerField()), output_field=BigIntegerField(),
        ),
        verb=Case(
            *(When(extra__name__in=names, then=Value(verb)) for verb, names in VERBS.items()),
            When(action="add", then=Value("Create")),
            When(action="change", then=Value("Update")),
            When(action="delete", then=Value("Delete")),
            default=Value("Event"), output_field=CharField(),
        ),
    )
    return qs.filter(target_school_id=school.pk) if school else qs


def _id(value):
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,17}", str(value)) else None


def target_search(request, text):
    """A view stores the database ID, not the school number shown in the table."""
    for page, (label, _) in PAGES.items():
        if text.lower() == label.lower():
            return Q(extra__name="page_view", extra__page=page)
    typed_id = re.fullmatch(r"(lead|user|reservation) #([1-9][0-9]{0,17})", text, re.I)
    if typed_id:
        model = {"lead": "core.lead", "user": "auth.user", "reservation": "scheduling.reservation"}
        return Q(model_label__iexact=model[typed_id[1].lower()], object_id=typed_id[2])
    if re.fullmatch(r"[A-Za-z0-9_-]{1,16}", text):
        # Resolve the unique application ID once, not once per historical event.
        match = scope_schools(Submission.objects.filter(public_id=text), request, "school__").values_list(
            "pk", "school_id", "school__is_demo").first()
        if not match:
            return Q()
        pk, school_id, demo = match
        return Q(target_school_id=school_id, environment="demo" if demo else "production") & (
            Q(model_label__iexact="core.submission", object_id=str(pk)) |
            Q(extra__name="page_view", extra__page="submission_detail", viewed_id=str(pk)))
    match = re.fullmatch(r"(?:submission\s*)?#([1-9][0-9]{0,9})", text, re.I)
    if match:
        number = match[1]
        matching = Submission.objects.filter(
            school_id=OuterRef("target_school_id"), school_submission_number=int(number),
        ).annotate(text_id=Cast("pk", CharField())).values("text_id")
        return (Q(model_label__iexact="core.submission", object_repr__endswith=f" #{number}") |
                Q(extra__name="page_view", extra__page="submission_detail", viewed_id__in=matching))
    return Q()


def _target(entry):
    if entry.extra.get("name") == "page_view" and entry.extra.get("page") == "submission_detail":
        return "core.submission", _id(entry.extra.get("submission_id"))
    return entry.model_label.lower(), _id(entry.object_id)


def audit_rows(request, entries, schools):
    rows = group_page_views(entries)
    targets = [_target(entry) for entry in rows]
    by_id = {school.pk: school for school in schools}

    def ids(label):
        return {pk for model, pk in targets if model == label and pk}

    submissions = scope_schools(Submission.objects.all(), request, "school__").only(
        "school_id", "school_submission_number", "public_id").in_bulk(ids("core.submission"))
    leads = scope_schools(Lead.objects.all(), request, "school__").only("school_id").in_bulk(ids("core.lead"))
    users = scope_users(get_user_model().objects.all(), request).only("username").in_bulk(ids("auth.user"))

    for entry, (model, pk) in zip(rows, targets):
        school = by_id.get(entry.target_school_id)
        if school and school_environment(school) != entry.environment:
            school = None
        name = entry.extra.get("name", "")
        page = entry.extra.get("page") if name == "page_view" else None
        unavailable = "School not shown" if entry.target_school_id else "No school recorded"
        entry.school_label = str(school) if school else unavailable
        entry.target_url = ""
        entry.verb_tone = {"Create": "success", "Update": "info", "Delete": "danger",
                           "Failed login": "warning"}.get(entry.verb, "")
        entry.summary = SHORT_SUMMARIES.get(name) or entry.human_summary
        label = entry.human_model_label
        if "." in label:
            label = label.split(".")[-1].replace("_", " ").capitalize()
        entry.target_label = (label or "Event") + (f" #{pk}" if pk else "")

        if page in PAGES:
            entry.target_label, route = PAGES[page]
            if school and (page != "leads_list" or school.features.leads_enabled) and (
                    page != "reports" or school.features.reports_enabled):
                entry.target_url = reverse(route, args=[school.slug])
        elif model == "core.submission":
            if page:
                entry.summary = "Viewed details"
            item = submissions.get(pk)
            # A historical detail view stores the school's PK, not the submission's.
            recorded = re.fullmatch(r"[\w-]+ #([0-9]+)", entry.object_repr) if not page else None
            number = recorded[1] if recorded else None
            if item and school and item.school_id == school.pk:
                if not number or str(item.school_submission_number) == number:
                    number = number or item.school_submission_number
                    entry.application_id = item.public_id
                    entry.target_url = reverse("school_submission_detail", args=[school.slug, pk])
            entry.target_label = "Submission"
            if number:
                entry.target_label += f" #{number}"
            elif pk:
                entry.target_label += f" (ID {pk})"
        elif model == "core.lead":
            if school and school.features.leads_enabled and pk in leads and leads[pk].school_id == school.pk:
                entry.target_url = reverse("school_lead_detail", args=[school.slug, pk])
        elif model == "core.school":
            if school:
                entry.target_label = "School"
                entry.target_url = reverse("ops_school_detail", args=[school.slug])
        elif model == "core.schooladminmembership" and name in ("add_member", "remove_member"):
            entry.target_label = f"Team member (user #{pk})" if pk else "Team member"
        elif model == "core.demoaccesstoken":
            entry.target_label = "One-click link"
        elif model == "auth.user":
            username = entry.object_repr if pk in users and users[pk].username == entry.object_repr else ""
            entry.target_label = f"User: {username}" if username and "@" not in username else (
                f"User #{pk}" if pk else "User")
            if pk in users and entry.environment in ("demo", "production") and (
                    not entry.target_school_id or school):
                entry.target_url = reverse("ops_user_detail", args=[pk])
        elif not model:
            entry.target_label = "Login" if name in ("login_fail", "demo_access_fail") else "Event"
        if name == "login_fail":
            entry.summary = "Login failed" + (f": {entry.extra['reason']}" if entry.extra.get("reason") else "")
    return rows
