"""School-scoped staff composition using the existing reservation outbox."""
import uuid
from zoneinfo import ZoneInfo

from django import forms
from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.html import escape

from core.models import School, SchoolEmailTemplate
from core.services.email_branding import enabled as branding_enabled
from core.payments.checkout import amount_due
from core.payments.models import PaymentOrder
from core.payments.service import totals
from core.services.email_content import clean_html, render_tokens, validate_body
from core.services.url_builder import app_reverse, demo_reverse
from . import import_notifications
from . import guest_lists, messaging, party_notifications, workshop_followup, workshop_notifications
from .access import get_staff_reservation, require_location_access
from .capabilities import has_capability
from .checkout import payment_request_url, validate_booking_checkout
from .lessons import digest
from .models import SchedulingProfile

SALT = "scheduling.manual-email.v1"
LINK_SALT = "scheduling.manual-email-link.v1"
MANUAL_KINDS = ("manual", "manual_payment", "manual_guests", "manual_guide", "manual_links")


def demo_delivery_enabled(profile):
    from .experience_demo.config import available, hosted_demo
    return profile.school.allows_email() and hosted_demo(profile.school.slug) and available(profile)


def demo_confirmation_allowed(item):
    """New test bookings only; never backfill confirmations from copied records."""
    from .notification_preferences import enabled as event_enabled
    profile = item.profile
    return (not item.order.import_restricted and profile.school.is_demo and demo_delivery_enabled(profile)
        and item.order.environment == "test" and item.created_at >= profile.demo_notifications_since
        and ((item.party_request_id and profile.enabled and has_capability(profile, "parties")
              and event_enabled(profile, 'party_confirmation'))
             or (item.workshop_request_id and workshop_notifications.enabled(profile))))


def external_delivery_allowed(item):
    if not enabled(item):
        return False
    if item.profile.school.is_demo:
        return item.order.environment == "test" and demo_delivery_enabled(item.profile)
    return item.order.environment == "live" and party_notifications.live_enabled(item.profile)


def templates_for(item):
    kind = "party" if item.party_request_id else "workshop"
    return SchoolEmailTemplate.objects.filter(school=item.profile.school, purpose="bookings",
        booking_event="", booking_kind__in=["both", kind]).order_by("name", "pk")


def variables(item):
    source = item.party_request if item.party_request_id else item.workshop_request
    name = source.organizer_name if item.party_request_id else source.purchaser_name
    email = source.organizer_email if item.party_request_id else source.purchaser_email
    when = timezone.localtime(item.starts_at, ZoneInfo(item.snapshot.get("timezone", "UTC")))
    location = source.offering.location if item.party_request_id else source.session.offering.location
    offering = source.offering if item.party_request_id else source.session.offering
    ends = timezone.localtime(item.ends_at, when.tzinfo)
    return {"customer_name": name, "business_name": item.profile.school.email_brand_name or item.profile.school.display_name or item.profile.school.slug,
        "full_name": name, "first_name": name.split()[0] if name.split() else "",
        "email": email, "program": item.snapshot.get("workshop", ""), "status": item.get_state_display(),
        "school_name": item.profile.school.display_name or item.profile.school.slug,
        "booking_date": when.strftime("%a, %b %d, %Y"), "booking_time": when.strftime("%I:%M %p %Z"),
        "location": location.name, "participant_count": item.quantity,
        "package_name": item.snapshot.get('party_package', {}).get('name') or offering.name,
        "starts_at": when.strftime('%b %d, %Y, %I:%M %p %Z'),
        "ends_at": ends.strftime('%b %d, %Y, %I:%M %p %Z'),
        "room": item.room.name if item.room_id else ''}


def customer_link(item, kind):
    """Only offer actions that the existing customer pages currently accept."""
    school = item.profile.school
    reverse = demo_reverse if school.is_demo else app_reverse
    kwargs = {"school_slug": school.slug}
    if kind == 'guide' and item.profile.enabled and item.profile.design_guides.exists():
        return {'kind': kind, 'url': reverse('scheduling:design_guide', kwargs=kwargs),
            'label': 'Design guide (PDF)', 'hint': 'Includes the design guide.',
            'signature': digest({'profile': item.profile_id, 'kind': kind})}
    if kind == "payment":
        if item.order.import_restricted:
            return None
        try:
            validate_booking_checkout(item)
        except ValidationError:
            return None
        due = amount_due(item.order)
        if due < 50:
            return None
        url = payment_request_url(item)
        return {"kind": kind, "url": url, "label": f"Pay ${due / 100:.2f}",
            "hint": f"Adds a payment link for ${due / 100:.2f} to this email.",
            "signature": digest({"due": due, "balance": totals(item.order)["outstanding_cents"],
                "account": item.order.account_id, "state": item.state, "order": item.order_id})}
    if kind == "guests" and item.profile.enabled and guest_lists.editable(item):
        offering = item.party_request.offering if item.party_request_id else item.workshop_request.session.offering
        if not offering.inventory_catalog_id or item.stock_allocations.filter(consumed_at__isnull=False).exists():
            return None
        party = bool(item.party_request_id)
        url = reverse("scheduling:guest_list" if party else "scheduling:workshop_selections", kwargs={
            **kwargs, "token": guest_lists.token_for(item) if party else workshop_followup.token_for(item)})
        label = "Add guest details" if party else "Update participant selections"
        return {"kind": kind, "url": url, "label": label,
            "hint": f'Adds an "{label}" button to this email.',
            "signature": digest({"reservation": item.pk, "state": item.state,
                "start": item.starts_at.isoformat(), "catalog": offering.inventory_catalog_id})}
    return None


def draft_options(item):
    values = variables(item)
    links = {kind: customer_link(item, kind) for kind in ("payment", "guests", "guide")}
    options = {"": {"name": "Blank message", "subject": "", "body": "", "link": None}}
    for template in templates_for(item):
        link = links.get(template.booking_link)
        unavailable = template.booking_link != 'none' and not link
        if branding_enabled(item.profile.school):
            from .booking_email_templates import selected_links
            selected = selected_links(template)
            actions = [links[kind] for kind in selected if links[kind]]
            unavailable = any(not links[kind] for kind in selected)
            link = {'kind': 'links', 'actions': actions,
                'signature': digest([(a['kind'], a['signature']) for a in actions]),
                'hint': ', '.join(a['label'] for a in actions)} if actions else None
        options[str(template.pk)] = {"name": template.name, "subject": render_tokens(template.subject, values),
            "heading": render_tokens(template.heading, values),
            "body": clean_html(render_tokens(template.body, values, html=True)), "link": link,
            "unavailable": unavailable}
    return options


class TemplateSelect(forms.Select):
    def __init__(self, unavailable):
        super().__init__()
        self.unavailable = unavailable

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if str(value) in self.unavailable:
            option["attrs"]["disabled"] = True
        return option


class ComposeForm(forms.Form):
    template = forms.ChoiceField(required=False, label="Template")
    recipient = forms.EmailField(label="To", max_length=254)
    subject = forms.CharField(max_length=200)
    body = forms.CharField(label="Message", max_length=20000, widget=forms.Textarea(attrs={"rows": 10}))
    email_token = forms.CharField(widget=forms.HiddenInput)
    link_token = forms.CharField(required=False, widget=forms.HiddenInput)
    document = forms.ChoiceField(required=False, label="Attachment", choices=[
        ("", "None"), ("statement", "Booking statement (PDF)"), ("receipt", "Payment receipt (PDF)")])

    def __init__(self, *args, item, options=None, **kwargs):
        super().__init__(*args, **kwargs)
        if item.order.import_restricted:
            self.fields["document"].choices = [("", "None")]
        self.options = draft_options(item) if options is None else options
        self.fields["template"].widget = TemplateSelect({key for key, option in self.options.items() if option.get("unavailable")})
        self.fields["template"].choices = [(key, option["name"]) for key, option in self.options.items()]

    def clean_template(self):
        key = self.cleaned_data["template"]
        if self.options[key].get("unavailable"):
            raise ValidationError("One or more selected email links are unavailable for this reservation. Choose another template.")
        return key

    def clean_subject(self):
        subject = self.cleaned_data["subject"]
        if "\r" in subject or "\n" in subject:
            raise ValidationError("Enter a single-line subject.")
        return subject

    def clean_body(self):
        return validate_body(self.cleaned_data["body"])

    def clean(self):
        data = super().clean()
        for field in ("subject", "body"):
            if "{{" in data.get(field, "") or "}}" in data.get(field, ""):
                self.add_error(field, "Replace the remaining template fields before sending.")
        return data


def context_for(user, item, form=None):
    if not import_notifications.allowed(item) or not (item.party_request_id or item.workshop_request_id):
        return {}
    values = variables(item)
    initial = {"recipient": values["email"], "email_token": signing.dumps({
        "user": user.pk, "reservation": item.pk, "key": str(uuid.uuid4())}, salt=SALT)}
    options = draft_options(item)
    for option in options.values():
        link = option["link"]
        option["link_hint"] = link["hint"] if link else ""
        option["link_token"] = signing.dumps({"user": user.pk, "reservation": item.pk, **link}, salt=LINK_SALT) if link else ""
        # URLs are signed server-side; the UI displays only the action description.
        option.pop("link")
    return {"email_form": form if form is not None else ComposeForm(item=item, options=options, initial=initial),
        "email_options": options, "email_customer_name": values["first_name"] or "customer"}


def enabled(item):
    if not import_notifications.allowed(item):
        return False
    profile = item.profile
    if demo_delivery_enabled(profile):
        return has_capability(profile, "parties" if item.party_request_id else "workshops")
    from .notification_preferences import staff_available
    return staff_available(profile, 'party' if item.party_request_id else 'workshop')


def sender_authorized(message, item, permission):
    if item.profile_id != message.profile_id or not message.created_by_id or not enabled(item):
        return False
    try:
        profile, _ = require_location_access(message.created_by, item.profile.school.slug, permission, capability="reservations")
        get_staff_reservation(profile, item.public_id, exclude_visits=True)
    except Http404:
        return False
    return True


def deliverable(message, item):
    if not sender_authorized(message, item, "sessions.edit"):
        return False
    if message.notice_kind == 'manual_links':
        actions = message.email_layout.get('actions', [])
        current = [customer_link(item, a['kind']) for a in actions]
        return bool(current and all(current) and message.notice_signature ==
            digest([(a['kind'], a['signature']) for a in current]))
    if message.notice_kind in {"manual_payment", "manual_guests", "manual_guide"}:
        link = customer_link(item, message.notice_kind.removeprefix("manual_"))
        return bool(link and message.notice_signature == link["signature"])
    return True


@transaction.atomic
def send(user, slug, public_id, data):
    profile, _ = require_location_access(user, slug, "sessions.edit", capability="reservations")
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    profile, _ = require_location_access(user, slug, "sessions.edit", capability="reservations")
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    school = School.objects.select_for_update().get(pk=profile.school_id)
    item.order = PaymentOrder.objects.select_for_update(of=("self",)).select_related("account").get(pk=item.order_id)
    form = ComposeForm(data, item=item)
    if not school.allows_email():
        form.is_valid()
        form.add_error(None, "Email is disabled for this school.")
        return form, None
    if not import_notifications.allowed(item):
        form.is_valid()
        form.add_error(None, "Emails are disabled for imported bookings.")
        return form, None
    if not form.is_valid():
        return form, None
    try:
        token = signing.loads(form.cleaned_data["email_token"], salt=SALT, max_age=7200)
        key = uuid.UUID(token["key"])
        if token["user"] != user.pk or token["reservation"] != item.pk:
            raise ValueError
    except (signing.BadSignature, KeyError, ValueError, TypeError):
        form.add_error(None, "This draft has expired. Refresh the reservation before sending.")
        return form, None
    link = form.options[form.cleaned_data["template"]]["link"]
    body = form.cleaned_data["body"]
    if not link and form.cleaned_data["link_token"]:
        form.add_error(None, "The included link is no longer available. Review this email before sending again.")
        return form, None
    if link:
        try:
            supplied = signing.loads(form.cleaned_data["link_token"], salt=LINK_SALT, max_age=7200)
            if (supplied["user"] != user.pk or supplied["reservation"] != item.pk or
                    supplied["kind"] != link["kind"] or supplied["signature"] != link["signature"]):
                raise ValueError
        except (signing.BadSignature, KeyError, ValueError, TypeError):
            form.add_error(None, "The included link or payment amount changed. Review the link below before sending again.")
            return form, None
        if link['kind'] != 'links':
            css = '' if link['kind'] == 'guide' else ' class="booking-email-action"'
            body += f'<p><a{css} href="{escape(supplied["url"])}">{escape(link["label"])}</a></p>'
    live = external_delivery_allowed(item)
    if not live and not (settings.DEBUG and item.order.environment == "test"):
        form.add_error(None, "Email delivery is disabled for this workspace. Check Guest communication settings.")
        return form, None
    try:
        from . import booking_documents
        from .booking_email_templates import brand
        from .message_models import BookingMessage
        event_key = f"manual:{item.public_id}:{key}"
        existing = BookingMessage.objects.filter(profile=profile, event_key=event_key).first()
        kind = form.cleaned_data["document"]
        document = {}
        if kind:
            # Retrying an accepted submission keeps its original financial snapshot.
            document = (existing.document_snapshot if existing and existing.document_snapshot.get("kind") == kind
                        else booking_documents.snapshot(item, kind))
        message = messaging.capture(profile, event_key=event_key, group_key=f"manual:{key}",
            recipient=form.cleaned_data["recipient"], subject=form.cleaned_data["subject"], body=body,
            document_snapshot=document, email_layout=(existing.email_layout if existing else
                {**brand(profile), "heading": form.options[form.cleaned_data["template"]].get("heading", ""),
                    "actions": link.get('actions', []) if link else []}
                if branding_enabled(profile.school) else None))
    except ValidationError as exc:
        form.add_error(None, exc)
        return form, None
    # A repeated POST must never requeue a message already accepted or being processed.
    if not message.reservation_id:
        message.reservation = item
        message.created_by = user
        message.notice_kind = "manual_" + link["kind"] if link else "manual"
        message.notice_signature = link["signature"] if link else ""
        message.is_html = True
        message.state = "queued" if live else "draft"
        message.save()
    return form, message
