"""Pontora design-system template tags.

    {% load pontora %}
    {% pontora_tokens %}            <link> to static/pontora/tokens.css
    {% pontora_components %}        <link> to static/pontora/components.css
    {% pontora_brand school %}      <style> with the school's validated brand values (YAML)
    {% brand_style brand %}         the same, for a Brand already loaded (customer_presentation)
    {% pt_backdrop_style "#202020" %} <style> giving .pt-appbar__backdrop a validated colour
    {% pt_image_src url %}          the URL, recorded so a strict page admits its origin
    {% pt_icon "trash-2" %}         inline Lucide icon; size="sm" for 16px
    {% pt_dialog "id" title="Edit guest" danger=False %} body {% pt_dialog_footer %} buttons {% endpt_dialog %}
    {% pt_capture as home_url %}{% block public_home %}...{% endblock %}{% endpt_capture %}
                                    renders its body once into a variable (a child template's block
                                    can then feed an included component)
"""
import re
from copy import copy
from functools import lru_cache
from pathlib import Path

from django import template
from django.template.base import token_kwargs
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core import csp
from core.design_system import brand
from core.design_system.forms import PontoraFormRenderer

register = template.Library()
_form_renderer = PontoraFormRenderer()


@register.filter
def pontora_field(field):
    """Opt a bound field into the existing renderer without changing other callers of its form."""
    bound = copy(field)
    bound.form = copy(field.form)
    bound.form.renderer = bound.renderer = _form_renderer
    return bound
ICONS = Path(__file__).resolve().parent.parent / "design_system" / "icons"
ICON_NAME = re.compile(r"^[a-z0-9-]+$")


@register.simple_tag
def pontora_tokens():
    return format_html('<link rel="stylesheet" href="{}">', static("pontora/tokens.css"))


@register.simple_tag
def pontora_components():
    return format_html('<link rel="stylesheet" href="{}">', static("pontora/components.css") + "?v=20261217-segments")


def _style(context, css):
    """A <style> element whose exact text a strict page policy admits (core.csp)."""
    if not css:
        return ""
    csp.record_style(context.get("request"), css)
    # data-pontora marks the design system's own styles (the capture's styleLeaks check reads them).
    return mark_safe(f"<style data-pontora>{css}</style>")


@register.simple_tag(takes_context=True)
def pontora_brand(context, school):
    return brand_style(context, brand.for_school(school))


@register.simple_tag(takes_context=True)
def brand_style(context, value):
    """<style> for an already-loaded Brand: {% brand_style shell.brand %}."""
    # Safe: brand.parse admits only #rrggbb colours, plain font stacks and static URLs.
    return _style(context, value.css() if isinstance(value, brand.Brand) else "")


@register.simple_tag(takes_context=True)
def pt_backdrop_style(context, colour):
    """Dark backdrop behind a light logo in the AppHeader; ignored unless #rrggbb."""
    if not (isinstance(colour, str) and brand.HEX.match(colour)):
        return ""
    return _style(context, f".pt-appbar__backdrop{{background-color:{colour.lower()}}}")


@register.simple_tag(takes_context=True)
def pt_image_src(context, url):
    """The image URL (escaped by the template), its origin recorded for a strict page policy."""
    csp.record_image(context.get("request"), url)
    return url or ""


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


class CaptureNode(template.Node):
    def __init__(self, nodelist, name):
        self.nodelist, self.name = nodelist, name

    def render(self, context):
        # Rendered template output is already escaped; keep it safe so it is not escaped twice.
        context[self.name] = mark_safe(self.nodelist.render(context).strip())
        return ""


@register.tag
def pt_capture(parser, token):
    bits = token.split_contents()
    if len(bits) != 3 or bits[1] != "as":
        raise template.TemplateSyntaxError("pt_capture needs: {% pt_capture as name %}")
    nodelist = parser.parse(("endpt_capture",))
    parser.delete_first_token()
    return CaptureNode(nodelist, bits[2])
