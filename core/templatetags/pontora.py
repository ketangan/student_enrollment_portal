"""Pontora design-system template tags.

    {% load pontora %}
    {% pontora_tokens %}            <link> to static/pontora/tokens.css
    {% pontora_components %}        <link> to static/pontora/components.css
    {% pontora_brand school %}      <style> with the school's validated brand values (YAML)
    {% pt_icon "trash-2" %}         inline Lucide icon; size="sm" for 16px
    {% pt_dialog "id" title="Edit guest" danger=False %} body {% pt_dialog_footer %} buttons {% endpt_dialog %}
"""
import re
from functools import lru_cache
from pathlib import Path

from django import template
from django.template.base import token_kwargs
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core.design_system import brand

register = template.Library()
ICONS = Path(__file__).resolve().parent.parent / "design_system" / "icons"
ICON_NAME = re.compile(r"^[a-z0-9-]+$")


@register.simple_tag
def pontora_tokens():
    return format_html('<link rel="stylesheet" href="{}">', static("pontora/tokens.css"))


@register.simple_tag
def pontora_components():
    return format_html('<link rel="stylesheet" href="{}">', static("pontora/components.css"))


@register.simple_tag
def pontora_brand(school):
    css = brand.for_school(school).css()
    # Safe: brand.parse admits only #rrggbb colours, plain font stacks and static URLs.
    return mark_safe(f"<style>{css}</style>") if css else ""


@lru_cache
def _svg(name):
    if not ICON_NAME.match(name) or not (ICONS / f"{name}.svg").is_file():
        raise template.TemplateSyntaxError(f"Unknown Pontora icon {name!r}; add it from Lucide first")
    return (ICONS / f"{name}.svg").read_text(encoding="utf-8").strip()


@register.simple_tag
def pt_icon(name, size=""):
    css = "pt-icon pt-icon--sm" if size == "sm" else "pt-icon"
    return mark_safe(_svg(name).replace("<svg ", f'<svg class="{css}" aria-hidden="true" focusable="false" ', 1))


class DialogNode(template.Node):
    def __init__(self, dialog_id, options, body, footer):
        self.dialog_id, self.options, self.body, self.footer = dialog_id, options, body, footer

    def render(self, context):
        options = {key: value.resolve(context) for key, value in self.options.items()}
        return render_to_string("ui/dialog.html", {
            "id": self.dialog_id.resolve(context),
            "title": options.get("title", ""),
            "danger": bool(options.get("danger")),
            "body": mark_safe(self.body.render(context)),
            "footer": mark_safe(self.footer.render(context)) if self.footer else "",
        })


@register.tag
def pt_dialog(parser, token):
    bits = token.split_contents()
    if len(bits) < 2:
        raise template.TemplateSyntaxError("pt_dialog needs an id")
    dialog_id = parser.compile_filter(bits[1])
    options = token_kwargs(bits[2:], parser)
    if len(options) != len(bits[2:]) or set(options) - {"title", "danger"}:
        raise template.TemplateSyntaxError("pt_dialog accepts only title= and danger=")
    body = parser.parse(("pt_dialog_footer", "endpt_dialog"))
    footer = None
    if parser.next_token().contents == "pt_dialog_footer":
        footer = parser.parse(("endpt_dialog",))
        parser.delete_first_token()
    return DialogNode(dialog_id, options, body, footer)
