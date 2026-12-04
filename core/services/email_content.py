"""Restricted HTML for staff-authored emails; never execute template code."""
import re
from html import unescape
from html.parser import HTMLParser

import nh3
from django.core.exceptions import ValidationError
from django.utils.html import escape, strip_tags


ENROLLMENT_TOKENS = (
    ("full_name", "Student full name"), ("first_name", "Student first name"),
    ("email", "Applicant email"), ("program", "Program / class"),
    ("status", "Application status"), ("school_name", "School name"),
)
BOOKING_TOKENS = tuple((key, {
    "full_name": "Customer name", "first_name": "First name", "email": "Customer email",
    "program": "Workshop", "status": "Reservation status", "school_name": "Business name",
}[key]) for key, _ in ENROLLMENT_TOKENS) + (
    ("booking_date", "Booking date"), ("booking_time", "Booking time"),
    ("location", "Location"), ("participant_count", "Participant count"),
)
TOKENS = tuple(key for key, _ in BOOKING_TOKENS)
TOKEN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


def clean_html(value, *, links=True):
    tags = {"p", "br", "div", "b", "strong", "i", "em", "u", "ul", "ol", "li"}
    if links:
        tags.add("a")
    return nh3.clean(value, tags=tags,
        attributes={"a": {"href", "class"}}, url_schemes={"https", "http", "mailto", "tel"},
        attribute_filter=lambda tag, attr, value: value if (attr == "href" and value.lower().startswith(("https://", "http://", "mailto:", "tel:")))
            or (attr == "class" and value == "booking-email-action") else None)


def transport_html(value):
    """Only the system action link receives fixed, email-compatible button styling."""
    return clean_html(value).replace('class="booking-email-action"',
        'style="display:inline-block;padding:12px 20px;background:#2563eb;color:#ffffff;'
        'text-decoration:none;border-radius:6px;font-weight:600"')


class _InactiveLinks(HTMLParser):
    """Keep sanitized email links recognizable without allowing preview navigation."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag != 'a':
            self.parts.append(self.get_starttag_text())
            return
        attrs = dict(attrs)
        style = attrs.get('style', 'color:#0000ee;text-decoration:underline')
        title = attrs.get('href', '')
        self.parts.append(f'<a style="{escape(style)}" title="{escape(title)}">')

    def handle_endtag(self, tag):
        self.parts.append(f'</{tag}>')

    def handle_data(self, data):
        self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append(f'&{name};')

    def handle_charref(self, name):
        self.parts.append(f'&#{name};')


def preview_html(value):
    parser = _InactiveLinks()
    parser.feed(transport_html(value))
    parser.close()
    return ''.join(parser.parts)


def unresolved_fields(value, allowed):
    """Report unsupported placeholders without changing a customer's saved wording."""
    fields = [match[0] for match in TOKEN.finditer(value) if match[1] not in allowed]
    fields.extend(re.findall(r'(?<!\{)\{[A-Za-z][A-Za-z_ ]{0,60}\}(?!\})|\[(?:Student|Parent|First|Last|Full) Name\]', value))
    return list(dict.fromkeys(fields))


def validate_body(value):
    if len(value) > 20000:
        raise ValidationError("Keep the message under 20,000 characters.")
    value = clean_html(value)
    if not unescape(strip_tags(value)).strip():
        raise ValidationError("Enter a message.")
    return value


def render_tokens(value, values, *, html=False, legacy=False):
    if legacy:
        # Keep existing Enrollment replacement order and exact-token semantics.
        for key, replacement in values.items():
            value = value.replace("{{" + key + "}}", str(replacement))
        return value
    return TOKEN.sub(lambda match: str(escape(values[match[1]])) if html and match[1] in values
        else str(values.get(match[1], match[0])), value)
