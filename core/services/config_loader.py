from __future__ import annotations

import copy
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from django.conf import settings

DEFAULT_THEME = {
    # existing
    "primary_color": "#111827",  # slate-ish
    "accent_color": "#2563EB",   # blue-ish

    # Phase 9: used by CSS variables injection (safe defaults)
    "background": "#f7f7fb",
    "card": "#ffffff",
    "text": "#111827",
    "muted": "#6b7280",
    "border": "#e5e7eb",
    "radius": "16px",
}

DEFAULT_BRANDING = {
    "logo_url": "",
    "theme": DEFAULT_THEME,
    # Phase 9: optional per-school overrides
    "custom_css": "",
    "custom_js": "",
}


def prettify_school_name_from_slug(slug: str) -> str:
    # "kimberlas-classical-ballet" -> "Kimberlas Classical Ballet"
    return " ".join([p.capitalize() for p in slug.replace("_", "-").split("-") if p])


def has_application_fields(form: dict) -> bool:
    """Check the effective form, not whether the applicant supplied optional answers."""
    return any(
        field.get("key")
        for section in form.get("sections") or []
        for field in section.get("fields") or []
    )


def application_form(form, school):
    """Use the same effective fields for navigation and actual public intake."""
    if school.features.waiver_enabled:
        return form
    cfg = copy.deepcopy(form)
    for section in (cfg.get("sections") or []):
        section["fields"] = [
            f for f in (section.get("fields") or [])
            if (f.get("type") or "").strip().lower() != "waiver"
        ]
    return cfg


def valid_form_structure(form):
    if not isinstance(form, dict) or not isinstance(form.get("sections") or [], list):
        return False
    for section in form.get("sections") or []:
        if not isinstance(section, dict) or not isinstance(section.get("fields") or [], list):
            return False
        for field in section.get("fields") or []:
            if not isinstance(field, dict) or not isinstance(field.get("type") or "", str):
                return False
    return True


def application_entry(config, school):
    """Return the usable start key and the multi-step route map, if applicable."""
    forms = get_forms(config)
    multi = len(forms) > 1 and school.features.multi_form_enabled
    steps = forms if multi else {"default": {"form": getattr(config, "form", None)}}
    first_key = None
    for key, meta in steps.items():
        if not isinstance(meta, dict) or not valid_form_structure(meta.get("form") or {}):
            logging.getLogger(__name__).warning("Invalid application form structure for school %s", school.pk)
            return None, {}
        # Only skip leading empty steps. Later steps can carry fees or completion rules.
        if first_key is None and has_application_fields(application_form(meta.get("form") or {}, school)):
            first_key = key
    return first_key, forms if multi else {}


def application_programs_available(school, first_key, forms):
    if not school.program_field_key:
        return True
    from .programs import enrollment_options_cover
    keys = list(forms) or ["default"]
    return enrollment_options_cover(school, keys[keys.index(first_key):])


def application_available(school, config):
    """For starting intake and issuing links, never for servicing prior applications."""
    if not school or not config or not school.is_active or school.is_access_expired:
        return False
    first, forms = application_entry(apply_overrides(config, school.config_overrides), school)
    return first is not None and application_programs_available(school, first, forms)


def get_forms(config) -> dict:
    """
    Returns a dict like:
    {
      "enrollment": {"title": "...", "description": "...", "form": {...}},
      ...
    }
    """
    raw = getattr(config, "raw", None) or {}
    forms = raw.get("forms")
    if isinstance(forms, dict) and forms:
        return forms

    # Back-compat: single-form YAML
    single_form = getattr(config, "form", None)
    if single_form:
        return {
            "default": {
                "title": "Default",
                "description": "",
                "form": single_form,
            }
        }

    return {}


@dataclass(frozen=True)
class SchoolConfig:
    raw: Dict[str, Any]

    @property
    def schema_version(self) -> str:
        return str(self.raw.get("schema_version", "1.0"))

    @property
    def school_slug(self) -> str:
        return self.raw["school"]["slug"]

    @property
    def display_name(self) -> str:
        display = self.raw.get("school", {}).get("display_name", "")
        if display:
            return display
        return prettify_school_name_from_slug(self.school_slug)

    @property
    def override_slots(self) -> Dict[str, Any]:
        """
        Returns the override_slots section from YAML, or {} if not defined.
        Structure: {group_key: {label, description, fields: [{key, label, hint, default, type}]}}
        """
        return self.raw.get("override_slots") or {}

    @property
    def branding(self) -> Dict[str, Any]:
        """
        Returns a normalized branding dict used by templates.
        Keeps backward compatibility while allowing Phase 9 per-school styling.
        """
        branding = self.raw.get("branding") or {}
        theme = branding.get("theme") or {}

        return {
            "logo_url": branding.get("logo_url", DEFAULT_BRANDING["logo_url"]),

            # Optional per-school override files (static-relative paths)
            "custom_css": branding.get("custom_css", DEFAULT_BRANDING["custom_css"]),
            "custom_js": branding.get("custom_js", DEFAULT_BRANDING["custom_js"]),

            # Theme variables injected into CSS :root
            "theme": {
                "primary_color": theme.get("primary_color", DEFAULT_THEME["primary_color"]),
                "accent_color": theme.get("accent_color", DEFAULT_THEME["accent_color"]),
                "background": theme.get("background", DEFAULT_THEME["background"]),
                "card": theme.get("card", DEFAULT_THEME["card"]),
                "text": theme.get("text", DEFAULT_THEME["text"]),
                "muted": theme.get("muted", DEFAULT_THEME["muted"]),
                "border": theme.get("border", DEFAULT_THEME["border"]),
                "radius": theme.get("radius", DEFAULT_THEME["radius"]),
                "font_family": theme.get("font_family", ""),
                "heading_font": theme.get("heading_font", ""),
            },
        }

    @property
    def form(self) -> dict:
        raw = self.raw or {}

        # legacy single-form yaml
        if isinstance(raw.get("form"), dict):
            return raw["form"]

        # multi-form yaml: return the first form as a safe default
        forms = raw.get("forms") or {}
        if isinstance(forms, dict) and forms:
            # prefer "default" if present, else first key in YAML order
            if "default" in forms and isinstance(forms["default"], dict):
                return (forms["default"].get("form") or {}) if isinstance(forms["default"].get("form"), dict) else {}
            first_key = next(iter(forms.keys()))
            first = forms.get(first_key) or {}
            return (first.get("form") or {}) if isinstance(first.get("form"), dict) else {}

        return {}


def fixed_program_label(config: SchoolConfig | None) -> str:
    """Display text for a single application form, never a program assignment."""
    raw = getattr(config, "raw", None)
    if not isinstance(raw, dict) or "forms" in raw:
        return ""
    form = raw.get("form")
    label = form.get("fixed_program_label") if isinstance(form, dict) else None
    return label.strip() if isinstance(label, str) else ""


PROGRAM_FIELD_KEYS = {"interested_in", "program", "program_interest", "dance_style"}


def program_select(raw, *, key=None):
    """Enrollment select, including named forms. An explicit binding beats a guess."""
    leads = raw.get("leads")
    explicit = key or raw.get("program_field_key") or (
        leads.get("program_field_key") if isinstance(leads, dict) else None
    )
    forms = [raw.get("form")]
    if isinstance(raw.get("forms"), dict):
        forms.extend(item.get("form") for item in raw["forms"].values() if isinstance(item, dict))
    for form in forms:
        if not isinstance(form, dict):
            continue
        for section in form.get("sections") or []:
            if not isinstance(section, dict):
                continue
            for field in section.get("fields") or []:
                if not isinstance(field, dict) or str(field.get("type")).strip().lower() != "select":
                    continue
                name = field.get("key")
                if (name == explicit if explicit else name in PROGRAM_FIELD_KEYS):
                    return field
    return {}


def get_program_options(config: "SchoolConfig") -> list[dict]:
    """YAML options only. Bound catalogs use services.programs.get_program_options."""
    field = program_select(getattr(config, "raw", None) or {})
    return [
        {"label": opt.get("label", ""), "value": opt.get("value", opt.get("label", ""))}
        for opt in field.get("options") or [] if isinstance(opt, dict)
    ]


def get_lead_form_config(config_raw: dict, form_key: str | None = None) -> dict | None:
    """
    Returns merged lead form config with safe defaults.

    form_key=None  → reads from top-level `leads:` section (legacy /lead/ route).
    form_key="foo" → reads from `lead_forms.foo`; returns None if the key is not
                     defined in the YAML (caller should 404).

    Keys parsed per variant:
      pipeline_visible — if False, this form's leads are excluded from the
                         default prospect pipeline view (default: True).
      category         — classification tag stored on the lead (default: "lead").
      confirmation_subject — per-variant email subject override (default: "").
    """
    raw = config_raw or {}

    if form_key:
        lead_forms = raw.get("lead_forms") or {}
        if form_key not in lead_forms:
            return None
        leads = lead_forms[form_key] or {}
    else:
        leads = raw.get("leads") or {}

    raw_fields = leads.get("fields") or []
    fields = [f for f in raw_fields if isinstance(f, dict) and f.get("key") and f.get("label")]
    return {
        "form_title": (leads.get("form_title") or "").strip() or "Request Information",
        "form_description": (leads.get("form_description") or "").strip() or "Tell us about your interest and we'll follow up with next steps.",
        "cta_text": (leads.get("cta_text") or "").strip() or "Send My Request",
        "success_message": (leads.get("success_message") or "").strip() or "Thanks for your interest! We'll follow up soon.",
        "confirmation_enabled": bool(leads.get("confirmation_enabled", True)),
        "confirmation_subject": (leads.get("confirmation_subject") or "").strip(),
        "notify_to": (leads.get("notify_to") or "").strip(),
        "redirect_url": (leads.get("redirect_url") or "").strip(),
        "redirect_url_map": {
            str(k): str(v).strip()
            for k, v in (leads.get("redirect_url_map") or {}).items()
            if k and v
        },
        "redirect_url_field": (leads.get("redirect_url_field") or "").strip(),
        "phone_required": bool(leads.get("phone_required", False)),
        "hide_program_field": bool(leads.get("hide_program_field", False)),
        "name_field_key": (leads.get("name_field_key") or "").strip(),
        "pipeline_visible": bool(leads.get("pipeline_visible", True)),
        "category": (leads.get("category") or "lead").strip(),
        "fields": fields,
        "appointment_field": leads.get("appointment_field", ""),
        "appointment_auto_confirm": leads.get("appointment_auto_confirm") is True,
        "booking_instrument_field": (leads.get("booking_instrument_field") or "").strip(),
        "booking_subjects": leads.get("booking_subjects", {}),
    }


def find_email_field_key(config_raw: dict) -> Optional[str]:
    """Return the key of the highest-priority email field in the school's YAML form.
    Required email fields are preferred over optional ones.
    Handles both single-form and multi-form YAMLs.
    """
    if not isinstance(config_raw, dict):
        return None
    sections: list[dict] = []
    if isinstance(config_raw.get("form"), dict):
        sections = config_raw["form"].get("sections") or []
    elif isinstance(config_raw.get("forms"), dict):
        for form_data in config_raw["forms"].values():
            if isinstance(form_data, dict) and isinstance(form_data.get("form"), dict):
                sections.extend(form_data["form"].get("sections") or [])
    required_key: Optional[str] = None
    optional_key: Optional[str] = None
    for section in sections:
        for f in section.get("fields") or []:
            if (f.get("type") or "").strip().lower() == "email":
                key = f.get("key")
                if not key:
                    continue
                if f.get("required") and required_key is None:
                    required_key = key
                elif optional_key is None:
                    optional_key = key
    return required_key or optional_key


def get_application_fee_config(config_raw: dict, form_key: str, form_data: dict | None = None) -> dict:
    """
    Returns fee metadata for the given form_key from the school's YAML config.
    Always safe to call — returns enabled=False when no fee block is configured.

    Supports conditional amounts via ``amount_from_field``:
      application_fee:
        enabled: true
        amount_from_field:
          field: lesson_time_status
          amounts:
            new_student: 125
            returning_student: 75
          default: 0
    """
    fee = config_raw.get("application_fee") or {}
    enabled = bool(fee.get("enabled", False))
    waived_for = fee.get("waived_for_forms") or []

    amount = 0
    if enabled:
        if "amount_from_field" in fee:
            cfg = fee["amount_from_field"]
            field_key = cfg.get("field", "")
            amounts_map = cfg.get("amounts") or {}
            default_amt = int(cfg.get("default", 0))
            if form_data and field_key:
                field_val = str(form_data.get(field_key) or "")
                amount = int(amounts_map.get(field_val, default_amt))
            else:
                amount = default_amt
        else:
            amount = int(fee.get("amount", 0))

    return {
        "enabled": enabled,
        "amount": amount,
        "description": fee.get("description", "Registration fee"),
        "waived": form_key in waived_for,
    }


def load_school_config(school_slug: str) -> Optional[SchoolConfig]:
    """
    Loads configs/schools/<school_slug>.yaml.
    Returns None if file doesn't exist.
    """
    base_dir = Path(settings.BASE_DIR)
    path = base_dir / "configs" / "schools" / f"{school_slug}.yaml"

    if not path.exists():
        return None

    with path.open("r", encoding="utf-8") as f:
        # Use the equivalent safe C parser when installed; do not cache mutable
        # school settings or delay operator configuration changes.
        raw = yaml.load(f, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}

    return SchoolConfig(raw=raw)


def _substitute_slots(obj: Any, slots: Dict[str, str]) -> Any:
    """
    Recursively walk obj (dict/list/str) and replace every
    {{slot:key}} pattern with the corresponding value from `slots`.
    Non-string, non-container values are returned unchanged.
    The input is never mutated — new dicts/lists are returned.
    """
    if isinstance(obj, str):
        for key, val in slots.items():
            obj = obj.replace(f"{{{{slot:{key}}}}}", val)
        return obj
    if isinstance(obj, dict):
        return {k: _substitute_slots(v, slots) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_substitute_slots(item, slots) for item in obj]
    return obj


def apply_overrides(config: SchoolConfig, db_overrides: Optional[Dict[str, Any]]) -> SchoolConfig:
    """
    Returns a new SchoolConfig with {{slot:key}} patterns resolved.

    For each slot declared in the YAML override_slots section:
      - If db_overrides contains the key → use that value
      - Otherwise → use the slot's declared default

    Schools with no override_slots section pass through unchanged.
    The original config is never mutated.
    """
    db_overrides = db_overrides or {}
    slots_meta = config.raw.get("override_slots") or {}

    if not slots_meta:
        return config

    # Build the effective value map: only slots declared in YAML are substituted.
    # Unknown keys in db_overrides are ignored — they cannot inject new patterns.
    effective: Dict[str, str] = {}
    for group_data in slots_meta.values():
        if not isinstance(group_data, dict):
            continue
        for field in group_data.get("fields") or []:
            if not isinstance(field, dict):
                continue
            key = field.get("key")
            if not key:
                continue
            default = str(field.get("default", ""))
            raw_val = db_overrides.get(key)
            effective[key] = str(raw_val) if raw_val is not None else default

    if not effective:
        return config

    new_raw = _substitute_slots(config.raw, effective)
    return SchoolConfig(raw=new_raw)
