"""Opt-in booking email presentation; existing outbox eligibility owns delivery."""
import re
from copy import copy
from datetime import datetime
from html import unescape
from zoneinfo import ZoneInfo

from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import strip_tags, escape

from core.models import SchoolEmailTemplate
from core.services.email_content import clean_html, render_tokens, transport_html
from core.services.email_branding import presentation, enabled, brand as school_brand, brand_preview as school_brand_preview
from core.services.url_builder import app_reverse, demo_reverse


DEFAULTS = {
    "payment_received": ("Payment confirmation", "Your payment has been received", "both", "none",
        "Thank you. We have received your payment for this reservation."),
    "refund_completed": ("Refund confirmation", "Your refund has been completed", "both", "none",
        "The refund amount shown below has been completed. Your bank may take additional time to display it."),
    "booking_canceled": ("Reservation cancellation", "Your reservation has been canceled", "both", "none",
        "Your reservation has been canceled. Please contact us if you would like to book another date."),
    "party_appointment_reminder": ("Party appointment reminder", "Your upcoming party", "party", "none",
        "We look forward to seeing you for your party. Your reservation details are below."),
    "workshop_appointment_reminder": ("Workshop appointment reminder", "Your upcoming workshop", "workshop", "none",
        "We look forward to seeing you for your workshop. Your reservation details are below."),
    "booking_updated": ("Reservation update", "Your reservation has been updated", "both", "none",
        "Please review your updated reservation details below."),
    "party_confirmation": ("Party confirmation", "Your party is confirmed", "party", "guests",
        "Your party is confirmed! We look forward to celebrating with you."),
    "party_reminder": ("Guest-selection reminder", "Your party guest selections are due", "party", "guests",
        "Please complete your guest selections so our team can prepare for your party."),
    "workshop_confirmation": ("Workshop confirmation", "Your workshop is confirmed", "workshop", "guests",
        "We look forward to welcoming you to {{business_name}}!"),
    "payment_request": ("Party payment request", "Payment requested", "party", "payment",
        "Your party space is reserved. Please complete your payment using the link below."),
    "rescheduled": ("Workshop schedule update", "Your workshop time has changed", "workshop", "none",
        "Please review the updated details below. Contact the studio with any questions."),
    "canceled": ("Workshop cancellation", "Your workshop has been canceled", "workshop", "none",
        "Please contact the studio if you have any questions about your canceled workshop."),
}

LINK_CHOICES = (('payment', 'Make payment'), ('guests', 'Guest details / design selections'),
    ('guide', 'Design guide (PDF)'))
DETAIL_TOKENS = (('package_name', 'Package / workshop'), ('starts_at', 'Starts'),
    ('ends_at', 'Ends'), ('room', 'Room'))


def selected_links(template):
    if template.booking_links is not None:
        return [key for key, _ in LINK_CHOICES if key in template.booking_links]
    links = [template.booking_link] if template.booking_link != 'none' and (
        not template.booking_event or template.booking_action_enabled) else []
    if template.booking_event in {'party_confirmation', 'party_reminder', 'workshop_confirmation'} and template.booking_guide_enabled:
        links.append('guide')
    return list(dict.fromkeys(links))


def editable_body(template):
    if not template.booking_event or template.booking_details_in_body:
        return template.body
    label = 'Package' if template.booking_kind == 'party' else 'Workshop'
    return template.body + ('<p><strong>' + label + ':</strong> {{package_name}}</p>'
        '<p><strong>Location:</strong> {{location}}</p><p><strong>Room:</strong> {{room}}</p>'
        '<p><strong>Starts:</strong> {{starts_at}}</p>'
        '<p><strong>Ends:</strong> {{ends_at}}</p><p><strong>Participants:</strong> {{participant_count}}</p>')


def default_template(school, event):
    name, title, kind, link, text = DEFAULTS[event]
    return SchoolEmailTemplate(school=school, purpose="bookings", booking_event=event,
        name=name, subject="{{business_name}}: " + title, heading=title,
        booking_kind=kind, booking_link=link,
        body="<p>Hi {{first_name}},</p><p>" + text + "</p>")


@transaction.atomic
def seed_defaults(profile, *, events=None):
    """Explicit activation only. Never replace school-authored templates."""
    from .models import SchedulingProfile
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    for event in DEFAULTS if events is None else events:
        from .financial_notifications import EVENTS, enabled as financial_enabled
        if event in EVENTS and not financial_enabled(profile, event):
            continue
        from .notification_preferences import enabled as event_enabled
        if event.endswith('_appointment_reminder') and not event_enabled(profile, event):
            continue
        template = default_template(profile.school, event)
        SchoolEmailTemplate.objects.get_or_create(school=profile.school, purpose="bookings",
            booking_event=event, defaults={field: getattr(template, field)
                for field in ("name", "subject", "heading", "body", "booking_kind", "booking_link")})


def brand(profile):
    return school_brand(profile.school)


def facts(item, event, *, before=None, refund_requested=False, customer_message="", financial=None, money=None):
    from . import guest_lists, workshop_followup
    from .checkout import payment_request_url
    from core.payments.checkout import amount_due
    from core.payments.service import totals
    party = bool(item.party_request_id)
    source = item.party_request if party else item.workshop_request
    offering = source.offering if party else source.session.offering
    zone = ZoneInfo(item.snapshot.get("timezone") or offering.location.timezone_name)
    when = lambda value: timezone.localtime(value, zone).strftime("%b %d, %Y, %I:%M %p %Z")
    location = source.offering_snapshot.get("location") if party else None
    details = [("Package" if party else "Workshop",
        item.snapshot.get("party_package", {}).get("name") or offering.name),
        ("Location", location or offering.location.name)]
    if item.room_id:
        details.append(("Room", item.room.name))
    if before:
        details.append(("Previous time", when(datetime.fromisoformat(before["start"]))))
    details.extend([("Starts", when(item.starts_at)), ("Ends", when(item.ends_at)),
        ("Participants", str(item.quantity))])
    paragraphs, actions = [], []
    school = item.profile.school
    reverse = demo_reverse if school.is_demo else app_reverse
    if event in {"party_confirmation", "party_reminder", "workshop_confirmation"}:
        if offering.inventory_catalog_id:
            if party:
                from .party_notifications import needs_guests
                due = guest_lists.due_at(item)
                if needs_guests(item):
                    paragraphs.append("Please submit your guest selections by " + when(due) + "."
                        if due and due > timezone.now() else "Please submit your guest selections now so the team can prepare.")
            else:
                paragraphs.append("You can choose before your visit or at the studio, subject to availability.")
            actions.append({"kind": "guests", "label": "Add guest details" if party else "Choose your designs",
                "url": reverse("scheduling:guest_list" if party else "scheduling:workshop_selections",
                    kwargs={"school_slug": school.slug, "token": guest_lists.token_for(item) if party else workshop_followup.token_for(item)})})
        if item.profile.design_guides.exists():
            actions.append({"kind": "guide", "label": "Design guide (PDF)", "url": reverse("scheduling:design_guide", kwargs={"school_slug": school.slug})})
    if event == "payment_request" or event == "workshop_confirmation" and item.snapshot.get("staff_workshop"):
        money = totals(item.order)
        currency = item.order.currency.upper()
        details.extend([("Reservation total", f"{currency} {money['total']:.2f}"),
                        ("Balance due", f"{currency} {money['outstanding']:.2f}")])
        if event == "payment_request":
            due = amount_due(item.order)
            details.append(("Deposit due" if due < money["outstanding_cents"] else "Amount due", f"{currency} {due / 100:.2f}"))
            if due < money["outstanding_cents"]:
                paragraphs.append(f"You can also pay the full remaining amount of {currency} {money['outstanding']:.2f}.")
            actions.append({"kind": "payment", "label": "Make payment", "url": payment_request_url(item)})
        else:
            paragraphs.append("Your places are reserved. Please arrange any outstanding payment with the studio.")
    if event == "rescheduled":
        paragraphs.append("Your agreed price and payments have not changed.")
    if not item.order.import_restricted and event in {"booking_updated", "party_appointment_reminder", "workshop_appointment_reminder"}:
        money = money or totals(item.order)
        currency = item.order.currency.upper()
        details.extend([("Reservation total", f"{currency} {money['total']:.2f}"),
            ("Balance due", f"{currency} {money['outstanding']:.2f}")])
    if event in {"canceled", "booking_canceled"} and refund_requested:
        paragraphs.append("A refund has been requested to the original payment method. Processing time depends on the payment provider.")
    if customer_message:
        paragraphs.append(customer_message)
    result = {"details": details, "paragraphs": paragraphs, "actions": actions}
    if financial:
        details.extend(financial["details"])
        paragraphs.extend(financial["paragraphs"])
        result["financial_evidence"] = financial["evidence"]
    return result


def payload(item, event, subject=None, body=None, **context):
    from .reservation_email import variables
    selection = context.pop('notification_template', None)
    if selection:
        from .staff_notifications import selected_template
        template = selected_template(item.profile, event, 'party' if item.party_request_id else 'workshop', selection)
        if selection == 'custom':
            values = {**variables(item), 'business_name': brand(item.profile)['brand']}
            return {'subject': render_tokens(template.subject, values).replace('\r', ' ').replace('\n', ' ')[:200],
                'body': '<p>' + str(escape(context.get('customer_message', '').strip())).replace('\n', '<br>') + '</p>',
                'email_layout': {**brand(item.profile), 'heading': '', 'details': [], 'paragraphs': [], 'actions': []}}
        if template.booking_kind == 'both':
            template = copy(template)
            template.booking_kind = 'party' if item.party_request_id else 'workshop'
        context['customer_message'] = ''
        details = facts(item, event, **context)
        from .reservation_email import customer_link
        event_actions = {action['kind']: action for action in details['actions']}
        details['actions'] = [link for kind in selected_links(template)
            if (link := event_actions.get(kind) or customer_link(item, kind))]
        values = {**variables(item), 'business_name': brand(item.profile)['brand']}
        data = render_payload(item.profile, template, values, details)
        data['email_layout']['staff_message'] = clean_html(render_tokens(template.body, values, html=True))
        return data
    template = SchoolEmailTemplate.objects.filter(school=item.profile.school, purpose="bookings",
        booking_event=event).first()
    if template and not template.is_active:
        template = None
    replacement = context.get('customer_message', '').strip() if event in {'canceled', 'booking_canceled'} else ''
    if template is None:
        # Only callers with a complete, already rendered plain-text notice have a legacy fallback.
        if subject is not None and body is not None and not enabled(item.profile.school) and not replacement:
            return {"subject": subject, "body": body}
        template = default_template(item.profile.school, event)
    from .reservation_email import customer_link
    if event in {'booking_canceled', 'payment_received', 'refund_completed'} and template.booking_kind == 'both':
        template = copy(template)
        template.booking_kind = 'party' if item.party_request_id else 'workshop'
    details = facts(item, event, **{**context, 'customer_message': ''} if replacement else context)
    event_actions = {action['kind']: action for action in details['actions']}
    details['actions'] = [link for kind in selected_links(template)
        if (link := event_actions.get(kind) or customer_link(item, kind))]
    for action in details['actions']:
        if action['kind'] == 'payment':
            action['label'] = 'Make payment'
    data = render_payload(item.profile, template, variables(item), details, replacement=replacement)
    if event == 'workshop_appointment_reminder':
        from .appointment_reminders import selection_layout, selection_link
        data['email_layout'] = selection_layout(data['email_layout'], selection_link(item))
    return data


def render_payload(profile, template, values, details, *, replacement=''):
    values = {**values, 'customer_name': values.get('customer_name', values.get('full_name', '')),
        'business_name': brand(profile)['brand']}
    details = {**details, 'actions': [a for a in details.get('actions', [])
        if a.get('kind') in selected_links(template)]}
    if template.booking_event and not replacement:
        details['details'] = [(label, value) for label, value in details.get('details', [])
            if label not in {'Package', 'Workshop', 'Location', 'Room', 'Starts', 'Ends', 'Participants'}]
    subject = render_tokens(template.subject, values).replace("\r", " ").replace("\n", " ")
    body = clean_html(render_tokens(editable_body(template), values, html=True))
    if replacement:
        # Staff text is literal, never rich HTML or a second template language.
        body = '<p>Hi ' + str(escape(values.get('first_name', values['customer_name']))) + ',</p><p>' + str(escape(replacement)).replace('\n', '<br>') + '</p>'
    return {"subject": subject[:200], "body": body,
        "email_layout": {**brand(profile), "branded": enabled(profile.school),
            "heading": render_tokens(template.heading, values), **details}}




def make_email(message, legacy_factory, **kwargs):
    from .appointment_reminders import refresh_selection_prompt
    refresh_selection_prompt(message)
    if not message.email_layout:
        email = legacy_factory(subject=message.subject, body=message.body, **kwargs)
        if message.is_html:
            email.body = transport_html(message.body)
            email.content_subtype = "html"
        return email
    text, html = presentation(message.body, message.email_layout)
    email = EmailMultiAlternatives(subject=message.subject, body=text, **kwargs)
    email.attach_alternative(html, "text/html")
    return email


def preview_content(data):
    html = (presentation(data['body'], data['email_layout'], preview=True)[1]
        if data.get('email_layout') else '<div style="white-space:pre-wrap;font:16px/1.5 sans-serif;padding:16px">' + str(escape(data['body'])) + '</div>')
    return {'subject': data['subject'], 'html': html}


def preview(profile, template):
    values = {"first_name": "Maya", "full_name": "Maya Chen", "school_name": profile.school.display_name or profile.school.slug,
        "email": "maya@example.invalid", "program": "Workshop", "status": "Confirmed",
        "booking_date": "Nov 24, 2026", "booking_time": "10:00 AM PST", "location": "Studio", "participant_count": 3}
    values.update(package_name='Party package' if template.booking_kind == 'party' else 'Workshop',
        starts_at='Nov 24, 2026, 10:00 AM PST', ends_at='Nov 24, 2026, 12:00 PM PST', room='Studio')
    details = {"details": [("Workshop", "Workshop"), ("Starts", "Nov 24, 2026, 10:00 AM PST"),
        ("Participants", "3")], "paragraphs": [], "actions": []}
    if template.booking_kind == "party":
        details["details"][0] = ("Package", "Party package")
    if template.booking_event in ("payment_request", "booking_updated", "party_appointment_reminder", "workshop_appointment_reminder"):
        details["details"].extend([("Reservation total", "USD 500.00"), ("Balance due", "USD 350.00")])
    if template.booking_event == "rescheduled":
        details["details"].insert(1, ("Previous time", "Nov 24, 2026, 9:00 AM PST"))
        details["paragraphs"].append("Your agreed price and payments have not changed.")
    if template.booking_event == "payment_received":
        details["details"].extend([("Payment received", "USD 150.00"), ("Balance due", "USD 350.00")])
    if template.booking_event == "refund_completed":
        details["details"].append(("Amount refunded", "USD 150.00"))
    if not template.booking_event:
        details["details"] = []
    details['actions'] = [{'kind': key, 'label': ('Add guest details' if template.booking_kind == 'party'
        else 'Update participant selections') if key == 'guests' else label, 'url': 'https://example.invalid/preview'}
        for key, label in LINK_CHOICES if key in selected_links(template)]
    data = render_payload(profile, template, values, details)
    if template.booking_event == "workshop_appointment_reminder":
        from .appointment_reminders import selection_layout
        data['email_layout'] = selection_layout(data['email_layout'],
            {'kind': 'guests', 'label': 'Complete design selections', 'url': 'https://example.invalid/preview'})
    return {"subject": data["subject"], "html": presentation(data["body"], data["email_layout"], preview=True)[1]}


def brand_preview(profile):
    return school_brand_preview(profile.school)
