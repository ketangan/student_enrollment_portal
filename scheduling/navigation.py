"""Permission-aware entry points between enrollment and optional Bookings."""
from django.http import Http404
from django.urls import reverse

from .access import has_permission, require_location_access, location_restricted
from .capabilities import has_capability
from .messaging import preview_enabled
from .visits import enrollment_access
from .party_policy import party_policy, review_enabled


def workspace_navigation(context):
    """Group enabled tools without changing their URLs or access rules."""
    features = context["features"]
    slug = context["business"].slug
    active = context["active_nav"]
    context["party_packages_only"] = features["parties"] and party_policy(context["business"])["packages_only"]

    def link(key, label, route):
        return {"key": key, "label": label,
                "url": reverse("scheduling:" + route, kwargs={"school_slug": slug})}

    reservations = []
    if features["reservations"]:
        reservations.append(link("reservations", "Reservations", "reservations"))
    if features["parties"] and review_enabled(party_policy(context["business"])):
        reservations.append(link("party_inquiries", "Party inquiries", "parties"))
    if features["visits"]:
        reservations.append(link("visits", "Tours", "visits"))
    if features["lessons"] and context["profile"].lessons_enabled:
        reservations.append(link("lessons", "Lessons", "lessons"))
    if context["message_preview_available"] and (features["lessons"] or features["visits"]):
        reservations.append(link("messages", "Messages", "messages"))

    setup = [link(key, label, "party_setup" if key == "parties" else key) for key, label in
             (("workshops", "Workshop"), ("parties", "Parties"), ("camps", "Camps")) if features[key]]
    if context["inventory_enabled"]:
        if context.get("school_wide_access", True):
            setup.append(link("catalog", "Catalog", "catalogs"))
        setup.append(link("settings", "Materials Inventory", "settings"))
    settings = [link("locations", "Location & rooms", "locations")]
    if (features["parties"] or features["workshops"]) and context["can_edit_setup"] and context.get("school_wide_access", True):
        settings.append(link("guest_communication", "Guest communication", "guest_communication"))
        settings.append(link("email_settings", "Email settings", "email_settings"))
    if context["can_view_access"]:
        settings.append(link("access", "Team Access", "access"))
    if features["integrations"] and context["can_edit_setup"]:
        settings.append(link("integrations", "Integrations", "integrations"))
    if context.get("can_manage_billing"):
        settings.append({"key": "billing", "label": "Billing",
                         "url": reverse("scheduling:school_billing", kwargs={"school_slug": slug})})

    # Legacy request detail links still work, but requests are not a menu item.
    if active in {"requests", "preparation"}:
        active = "reservations" if features["reservations"] else "workshops"
    sections = [{**link("overview", "Dashboard", "workspace"), "tabs": [], "active": active == "overview"}]
    if features["reservations"]:
        sections.append({**link("studio_preparation", "Studio prep", "studio_preparation"),
                         "tabs": [], "active": active == "studio_preparation"})
    for key, label, tabs in (("reservations", "Reservations", reservations),
                             ("setup", "Setup", setup), ("settings", "Settings", settings)):
        if tabs:
            for tab in tabs:
                tab["active"] = tab["key"] == active
            sections.append({"key": key, "label": label, "url": tabs[0]["url"],
                             "tabs": tabs, "active": any(tab["active"] for tab in tabs)})
    section = next((item for item in sections if item["active"]), sections[0])
    return {"sections": sections, "section": section}


def school_entry(user, school):
    try:
        profile, role = require_location_access(user, school.slug)
    except Http404:
        return None
    from .school_navigation import navigation_policy
    policy = navigation_policy(school)
    school_layout = policy["layout"] == "school"
    if policy["simplified"]:
        def destination(name):
            return reverse("scheduling:" + name, kwargs={"school_slug": school.slug})
        resources = []
        if has_permission(role, "setup.edit") and not location_restricted(profile):
            resources = [{"label": "Rooms" if policy["single_location"] else "Locations and rooms", "action": "Manage rooms", "url": destination("locations")},
                         {"label": "Staff access", "action": "Manage access", "url": destination("access")}]
        return {"url": destination("school_schedule"), "programs_url": destination("school_programs"),
            "programs_in_forms": school.unified_program_catalog or policy["programs_in_forms"],
            "public_url": destination("school_public") if policy["public_page_enabled"] else "", "school_layout": True, "simplified": True,
            "links": resources, "groups": [{"label": "Resources", "links": resources}] if resources else []}
    links = []

    def enabled(key):
        return has_capability(profile, key) and (not school_layout or key in policy["features"])

    def add(label, name):
        links.append({"label": label, "url": reverse("scheduling:" + name, kwargs={"school_slug": school.slug})})

    landing = "lessons" if school_layout and enabled("lessons") and profile.lessons_enabled else "workspace"
    add("Open scheduling", landing)
    if has_permission(role, "setup.edit") and not location_restricted(profile):
        add("Locations and rooms", "locations")
        if enabled("visits"):
            add("Tours and playdates", "visits")
            if preview_enabled():
                add("Visit settings and closures", "visit_setup")
            if enrollment_access(user, profile, owner=True):
                add("Tour-to-enrollment rules", "admission_policy")
        if enabled("workshops"):
            add("Workshops and participant choices", "workshops")
        if enabled("camps"):
            add("Camps", "camps")
        if enabled("lessons"):
            add("Lesson scheduling settings", "lesson_settings")
            if profile.lessons_enabled:
                add("Teachers, subjects and availability", "lesson_setup")
                add("Make-up rules", "lesson_credit_policy")
                from .appointments import preview_enabled as booking_preview_enabled
                if booking_preview_enabled():
                    add("Trial and family booking offers", "lesson_booking_setup")
        if enabled("reservations"):
            add("Reservation settings", "reservations")
        if enabled("integrations"):
            add("Integrations", "integrations")
        add("Scheduling team access", "access")
    groups = []
    if school_layout:
        for title, names in (
            ("Lessons", {"Lesson scheduling settings", "Teachers, subjects and availability", "Make-up rules", "Trial and family booking offers"}),
            ("Admissions visits", {"Tours and playdates", "Visit settings and closures", "Tour-to-enrollment rules"}),
            ("School resources", {"Locations and rooms", "Scheduling team access"}),
        ):
            items = [item for item in links[1:] if item["label"] in names]
            if items:
                groups.append({"label": title, "links": items})
    return {"url": links[0]["url"], "links": links, "groups": groups, "school_layout": school_layout}


def enrollment_url(user, profile):
    if profile and enrollment_access(user, profile):
        return reverse("school_dashboard", kwargs={"school_slug": profile.school.slug})
    return ""
