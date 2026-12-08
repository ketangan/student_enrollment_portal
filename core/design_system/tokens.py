"""Design tokens: tokens.json is the single source; static/pontora/tokens.css is generated."""
import json
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings

PREFIX = "--pt-"
SOURCE = Path(__file__).with_name("tokens.json")
ALIAS = re.compile(r"^\{([a-z0-9-]+)\}$")
HEADER = ("/* Generated from core/design_system/tokens.json by "
          "`python manage.py design_system build`. Do not edit. */\n")


def css_path():
    return Path(settings.BASE_DIR) / "static" / "pontora" / "tokens.css"


@lru_cache
def load():
    return json.loads(SOURCE.read_text(encoding="utf-8"))


def _value(raw):
    alias = ALIAS.match(str(raw))
    return f"var({PREFIX}{alias.group(1)})" if alias else str(raw)


def variables(tokens=None):
    """Every token as (custom property, CSS value), in source order."""
    tokens = tokens or load()
    pairs = [(f"{PREFIX}{t['name']}", _value(t["value"])) for t in tokens["color"]["tokens"]]
    pairs += [(f"{PREFIX}font-{name}", stack) for name, stack in tokens["type"]["families"].items()]
    pairs.append((f"{PREFIX}font-text", f"var({PREFIX}font-ui)"))
    for group in ("spacing", "radius", "size", "shadow"):
        pairs += [(f"{PREFIX}{t['name']}", _value(t["value"])) for t in tokens[group]["tokens"]]
    return pairs


def render_css(tokens=None):
    body = "".join(f"  {name}: {value};\n" for name, value in variables(tokens))
    return f"{HEADER}:root {{\n{body}}}\n"


def color(name, tokens=None):
    """Resolve a colour token (following aliases) to its hex value."""
    index = {t["name"]: t["value"] for t in (tokens or load())["color"]["tokens"]}
    value = index[name]
    while ALIAS.match(value):
        value = index[ALIAS.match(value).group(1)]
    return value


def _luminance(hex_value):
    channels = [int(hex_value.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground, background):
    """WCAG 2 contrast ratio between two #rrggbb colours."""
    lighter, darker = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)
