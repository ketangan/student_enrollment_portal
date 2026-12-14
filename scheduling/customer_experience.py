"""School-owned customer copy shared by booking presentations."""
from core.services.config_loader import load_school_config


COPY_KEYS = {"logo", "photo", "participant_note", "sharing_note", "accessories_note",
             "party_title", "participant_label", "party_note", "waiver_note", "base_images_only", "tint_fallback", "show_powered_by"}


def _copy(config):
    raw = (config.raw if config else {}).get("scheduling", {}).get("customer_experience", {})
    return {key: value for key, value in raw.items() if key in COPY_KEYS}


def customer_copy(school):
    return _copy(load_school_config(school.slug))


def customer_logo(school, copy):
    """The logo customer pages show: the booking experience's own, else the school's."""
    return copy.get("logo") or getattr(school, "logo_url", "") or ""


def presentation(school):
    """What every customer page frame needs, from one read of the school's configuration:
    its brand (bar colour, font), logo, name and whether the footer credits Pontora
    (on unless turned off)."""
    from core.design_system import brand
    config = load_school_config(school.slug) if getattr(school, "slug", None) else None
    copy = _copy(config)
    return {"brand": brand.for_school(school, config), "copy": copy, "name": str(school or ""),
            "logo": customer_logo(school, copy), "show_powered_by": copy.get("show_powered_by") is not False}


def image_policy(school):
    copy = customer_copy(school)
    return {"base_images_only": copy.get("base_images_only") is True,
            "tint_fallback": copy.get("tint_fallback", True) is True}


def checkout_presentation(item, review_url):
    """Keep signed checkout pages in their customer booking experience."""
    from .party_policy import party_policy
    party = bool(item.party_request_id and party_policy(item.profile.school)["packages_only"])
    from .workshop_experience import is_workshop_experience
    workshop = is_workshop_experience(item.workshop_request)
    if not party and not workshop:
        return {}
    school = item.profile.school
    copy = customer_copy(school)
    duration = int((item.ends_at - item.starts_at).total_seconds() // 60)
    hours, minutes = divmod(duration, 60)
    duration_label = " ".join(part for part in (f"{hours} hr" if hours else "", f"{minutes} min" if minutes else "") if part)
    return {"checkout_base": "scheduling/experience/base.html", "party_experience": party,
            "workshop_experience": workshop,
            "step": 3, "payment_review_url": review_url,
            "party_duration_label": duration_label,
            "offering": item.party_request.offering if party else item.workshop_request.session.offering,
            "experience": {"name": str(school), "logo": customer_logo(school, copy)},
            "party_quote": item.snapshot.get("party_package", {})}
