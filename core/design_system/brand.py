"""School brand values for Pontora-hosted pages, read from the school's YAML.

Schema (all optional)::

    branding:
      tokens:            # design-system token overrides, snake_case names
        brand: "#ff8a92"
        on_brand: "#252525"
        font_family: 'Jakarta, Arial, sans-serif'
      fonts:             # static font files the font_family needs
        - {family: Jakarta, src: demo/plushumi/assets/regular.ttf, weight: 400}

``branding.theme`` and ``branding.custom_css`` are a different setting: they style
the embedded enrollment and trial forms to match the school's own website.

Values reach a <style> element, so every value is validated against a strict
pattern. Invalid entries are dropped and logged; tests validate every
repository configuration so a bad value never ships.
"""
import logging
import re
from dataclasses import dataclass

from django.contrib.staticfiles import finders
from django.templatetags.static import static

from core.services.config_loader import load_school_config

from .tokens import PREFIX

logger = logging.getLogger(__name__)

TOKENS = ("brand", "brand_soft", "brand_selected", "brand_strong", "on_brand",
          "accent", "accent_hover", "accent_soft", "on_accent", "link", "focus", "step_done")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONT_STACK = re.compile(r"^[A-Za-z0-9 ,\"'_-]{1,120}$")
FAMILY = re.compile(r"^[A-Za-z0-9 _-]{1,60}$")
FONT_FILE = re.compile(r"^(?!/)(?!.*\.\.)[A-Za-z0-9_./-]+\.(?:woff2|woff|ttf|otf)$")
WEIGHTS = {100, 200, 300, 400, 500, 600, 700, 800, 900}


@dataclass(frozen=True)
class Brand:
    variables: tuple = ()
    fonts: tuple = ()
    errors: tuple = ()

    @property
    def has_colour(self):
        """True when the school sets its own brand colour; customer bars without one stay white."""
        return any(name == f"{PREFIX}brand" for name, _ in self.variables)

    def css(self):
        """CSS for a <style> element; empty when the school sets nothing."""
        rules = []
        if self.variables:
            rules.append(":root{" + ";".join(f"{name}:{value}" for name, value in self.variables) + "}")
        for family, url, weight in self.fonts:
            rules.append(f'@font-face{{font-family:"{family}";src:url("{url}");'
                         f"font-weight:{weight};font-display:swap}}")
        return "".join(rules)


def parse(raw):
    """Validate a raw ``branding`` mapping into a Brand. Pure: no logging."""
    branding = raw if isinstance(raw, dict) else {}
    tokens = branding.get("tokens") or {}
    fonts = branding.get("fonts") or []
    errors, variables, faces = [], [], []
    if not isinstance(tokens, dict):
        tokens, errors = {}, ["branding.tokens must be a mapping"]
    if not isinstance(fonts, list):
        fonts, errors = [], errors + ["branding.fonts must be a list"]
    for key, value in tokens.items():
        if key == "font_family":
            if isinstance(value, str) and FONT_STACK.match(value):
                variables.append((f"{PREFIX}font-text", value))
            else:
                errors.append("branding.tokens.font_family is not a plain font stack")
        elif key not in TOKENS:
            errors.append(f"branding.tokens.{key} is not a brand token")
        elif not (isinstance(value, str) and HEX.match(value)):
            errors.append(f"branding.tokens.{key} must be a #rrggbb colour")
        else:
            variables.append((PREFIX + key.replace("_", "-"), value.lower()))
    for index, font in enumerate(fonts):
        font = font if isinstance(font, dict) else {}
        family, src, weight = font.get("family"), font.get("src"), font.get("weight", 400)
        if not (isinstance(family, str) and FAMILY.match(family)):
            errors.append(f"branding.fonts[{index}].family is invalid")
        elif not (isinstance(src, str) and FONT_FILE.match(src)):
            errors.append(f"branding.fonts[{index}].src must be a static font path")
        elif weight not in WEIGHTS:
            errors.append(f"branding.fonts[{index}].weight must be 100-900 in steps of 100")
        else:
            try:
                faces.append((family, static(src), weight))
            except ValueError:  # manifest storage: file was not collected
                errors.append(f"branding.fonts[{index}].src {src} is not a collected static file")
    return Brand(tuple(variables), tuple(faces), tuple(errors))


def missing_fonts(raw):
    """Font sources in a raw ``branding`` mapping that no static finder can locate."""
    fonts = (raw or {}).get("fonts") if isinstance(raw, dict) else None
    return [f.get("src") for f in fonts or [] if isinstance(f, dict) and not finders.find(str(f.get("src")))]


def for_school(school, config=None):
    """Brand for a School (or None). Never raises: a broken value must not break a page.
    Pass the school's already-loaded config to avoid reading its YAML again."""
    slug = getattr(school, "slug", None)
    if config is None:
        config = load_school_config(slug) if slug else None
    if config is None:
        return Brand()
    brand = parse(config.raw.get("branding"))
    for error in brand.errors:
        logger.error("Ignoring invalid brand setting for %s: %s", slug, error)
    return brand
