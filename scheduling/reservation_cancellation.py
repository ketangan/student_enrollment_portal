"""Staff-requested individual cancellation notices, using the booking outbox."""
from copy import copy
from django import forms
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import AdminAuditLog, School
from core.payments.models import PaymentOrder
from core.payments.service import totals
from . import cancellation, messaging, reservation_email
from .access import get_staff_reservation
from .booking_update_notifications import state
from .lessons import digest
from .message_models import BookingMessage
from .reservation_forms import CancellationForm
from .reservations import locked_profile
from . import staff_notifications

KIND = 'booking_canceled'
SALT = 'scheduling.reservation-cancellation.v1'


def form_for(user, item, data=None):
    form = CancellationForm(data, unpaid=totals(item.order)['net_cents'] <= 0)
    form.fields['email_customers'] = forms.BooleanField(required=False, label='Email a cancellation notice')
    form.fields['customer_message'] = forms.CharField(required=False, max_length=2000,
        widget=forms.Textarea(attrs={'rows': 2}))
    form.fields['cancellation_token'] = forms.CharField(required=False, widget=forms.HiddenInput,
        initial=signing.dumps({'user': user.pk, 'item': str(item.public_id), 'revision': digest(state(item))}, salt=SALT))
    staff_notifications.configure(form, item.profile, KIND, 'party' if item.party_request_id else 'workshop', 'email_customers')
    return form


def signature(item):
    values = reservation_email.variables(item)
    return digest({key: values[key] for key in ('customer_name', 'email', 'package_name', 'starts_at', 'ends_at', 'participant_count', 'status')})


def content(item, *, customer_message='', refund_requested=False, notification_template=None):
    from .booking_email_templates import payload
    item = copy(item)
    item.state = 'canceled'
    values = reservation_email.variables(item)
    title = 'Your reservation has been canceled'
    body = '\n'.join([f"Hi {values['customer_name']},", '', title + '.', values['package_name'],
        f"Starts: {values['starts_at']}", f"Ends: {values['ends_at']}", f"Participants: {item.quantity}",
        'A refund has been requested to the original payment method. Processing time depends on the payment provider.' if refund_requested else ''])
    return payload(item, KIND, f"{values['business_name']}: {title}", body,
        customer_message=customer_message, refund_requested=refund_requested, notification_template=notification_template)


def deliverable(message, item):
    return (reservation_email.enabled(item) and item.state == 'canceled'
        and message.profile_id == item.profile_id and message.notice_signature == signature(item)
        and message.recipient == reservation_email.variables(item)['email'])


@transaction.atomic
def save(user, slug, public_id, values):
    profile = locked_profile(user, slug)
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    School.objects.select_for_update().get(pk=profile.school_id)
    PaymentOrder.objects.select_for_update().get(pk=item.order_id)
    item = get_staff_reservation(profile, public_id, exclude_visits=True)
    choice = {'notify': bool(values.get('email_customers')), 'message': values.get('customer_message', '').strip()}
    if values.get('notification_template'):
        choice['template'] = values['notification_template']
        staff_notifications.selected_template(profile, KIND, 'party' if item.party_request_id else 'workshop', choice['template'])
        if choice['notify'] and choice['template'] == 'custom' and not choice['message']:
            raise ValidationError('Write a message, or pick a saved template.')
    previous = AdminAuditLog.objects.filter(model_label='scheduling.reservation', object_id=str(item.pk),
        changes__action='cancellation_decision', extra__cancellation_key=str(values['key'])).first()
    if previous:
        if previous.extra.get('notification', {'notify': False, 'message': ''}) != choice:
            raise ValidationError('This cancellation was already submitted with different email details.')
    else:
        token = values.get('cancellation_token')
        # Existing non-email clients retain their cancellation contract. The new
        # form always supplies a revision; sending email requires that revision.
        if token or choice['notify']:
            try:
                evidence = signing.loads(token or '', salt=SALT, max_age=7200)
                expected = {'user': user.pk, 'item': str(item.public_id), 'revision': digest(state(item))}
                if evidence != expected:
                    raise signing.BadSignature
            except signing.BadSignature:
                raise ValidationError('The reservation or payment changed. Reopen it to review the latest details.') from None
        if BookingMessage.objects.filter(reservation=item, state__in=['sending', 'uncertain']).exists():
            raise ValidationError('Resolve the in-progress customer email before canceling this reservation.')
        if choice['notify'] and (not reservation_email.enabled(item) or not reservation_email.variables(item)['email']):
            raise ValidationError('Email notifications are unavailable for this reservation. Turn off email to continue.')
    eligible = item.state == 'confirmed' or totals(item.order)['net_cents'] > 0
    if choice['notify'] and not previous and not eligible:
        raise ValidationError('Only confirmed or paid reservations can receive cancellation notices.')
    item, refunds = cancellation.cancel(user, slug, public_id, key=values['key'],
        resolution=values['resolution'], reason=values['reason'])
    if previous:
        return item, refunds
    audit = AdminAuditLog.objects.get(model_label='scheduling.reservation', object_id=str(item.pk),
        changes__action='cancellation_decision', extra__cancellation_key=str(values['key']))
    audit.extra['notification'] = choice
    audit.save(update_fields=['extra'])
    if choice['notify']:
        message = messaging.capture(profile, event_key=f"booking-cancel:{item.public_id}:{values['key']}",
            group_key=f'booking-cancel:{item.public_id}', recipient=reservation_email.variables(item)['email'],
            **content(item, customer_message=choice['message'], refund_requested=bool(refunds),
                notification_template=choice.get('template')))
        message.reservation, message.notice_kind, message.created_by = item, KIND, user
        message.notice_signature = signature(item)
        if reservation_email.external_delivery_allowed(item):
            message.state = 'queued'
        message.save()
    return item, refunds
