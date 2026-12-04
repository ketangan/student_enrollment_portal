"""Shared email presentation. Capabilities grant access; preference controls rendering."""
import re
from html import unescape
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from core.services.email_content import clean_html, preview_html, transport_html
from core.email_style import EMAIL_FONTS


def enabled(school):
    return bool(school and school.features.enable_email_branding and school.use_email_branding)


def brand(school):
    return {"brand": school.email_brand_name or school.display_name or school.slug,
        "color": school.email_brand_color, "signoff": school.email_signoff, "branded": enabled(school),
        "body_font": school.email_body_font, "heading_font": school.email_heading_font,
        "background": school.email_background_color if school.email_background_enabled else '#ffffff', "text_color": school.email_text_color,
        "accent": school.email_accent_color, "logo_url": school.email_logo_url}


def brand_preview(school):
    return {"subject": "", "html": presentation("<p>Hi Maya,</p><p>Your email message appears here.</p>",
        brand(school), preview=True)[1]}


def plain_text(body):
    """Retain paragraph boundaries without rendering an email template."""
    return unescape(strip_tags(re.sub(r"</(?:p|div|li)>|<br\s*/?>", "\n", clean_html(body))))


def contrast_text(color):
    channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in channels]
    luminance = sum(x * weight for x, weight in zip(linear, (.2126, .7152, .0722)))
    return '#ffffff' if 1.05 / (luminance + .05) >= 4.5 else '#111111'


def presentation(body, layout, *, preview=False):
    """Only sanitized wording is HTML; all layout data is escaped by Django."""
    layout = {**layout}
    for key, default in [('color', '#2563eb'), ('background', '#f3f4f6'), ('text_color', '#17202e')]:
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', layout.get(key, '')):
            layout[key] = default
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', layout.get('accent', '')):
        layout['accent'] = layout['color']
    layout['header_text'] = contrast_text(layout['color'])
    layout['button_text'] = contrast_text(layout['accent'])
    fonts = [EMAIL_FONTS.get(layout.get(key), EMAIL_FONTS['arial']) for key in ('body_font', 'heading_font')]
    layout['body_font_css'], layout['heading_font_css'] = [font[1] for font in fonts]
    layout['font_stylesheets'] = list(dict.fromkeys(font[2] for font in fonts if font[2]))
    if not layout.get('logo_url', '').startswith('https://'):
        layout['logo_url'] = ''
    layout["actions"] = [a for a in layout.get("actions", [])
        if a.get("url", "").startswith(("https://", "http://"))]
    safe_body = transport_html(body)
    if preview:
        safe_body = preview_html(body)
    branded = layout.get('branded', True)
    html = render_to_string("scheduling/email/branded.html" if branded else "scheduling/email/rich_text.html",
        {"email": layout, "body": safe_body, "preview": preview})
    # Explicit separators preserve paragraph/list structure in plain-text clients.
    plain = plain_text(body)
    text = "\n\n".join(filter(None, [layout.get("brand") if branded else '', layout.get("heading"), plain,
        "\n".join(f"{label}: {value}" for label, value in layout.get("details", [])),
        "\n\n".join(layout.get("paragraphs", [])),
        "\n".join(f"{a['label']}: {a['url']}" for a in layout["actions"]), layout.get("signoff")]))
    return text, html


