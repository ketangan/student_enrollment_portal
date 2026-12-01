"""Shared staff-action email choices; booking services still own event delivery."""
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.urls import reverse

from core.models import SchoolEmailTemplate


def templates(profile, event, kind):
    return SchoolEmailTemplate.objects.filter(school=profile.school, purpose='bookings',
        booking_kind__in=[kind, 'both']).filter(Q(booking_event=event) | Q(booking_event='')).order_by('name', 'pk')


def selected_template(profile, event, kind, selection):
    from .booking_email_templates import default_template
    if selection in ('default', 'custom'):
        return templates(profile, event, kind).filter(booking_event=event).first() or default_template(profile.school, event)
    if not str(selection).isdigit():
        raise ValidationError('Choose an available email template.')
    template = templates(profile, event, kind).filter(pk=selection).first()
    if template is None:
        raise ValidationError('This email template is no longer available. Choose another template.')
    return template


class NotificationFormMixin:
    def clean(self):
        values = super().clean()
        if hasattr(self, 'notification'):
            selected = values.get('notification_template')
            notify = values.get(self.notification['field'])
            if notify not in (False, '0', None) and selected == 'custom' and not values.get('customer_message', '').strip():
                if not getattr(self, 'notification_preview', False):
                    self.add_error('customer_message', 'Write a message, or pick a saved template.')
        return values


def configure(form, profile, event, kind, field):
    from .booking_email_templates import DEFAULTS, default_template
    from core.services.email_branding import plain_text
    available = list(templates(profile, event, kind))
    choices = [('default', DEFAULTS[event][0] + ' (default)')]
    choices.extend((str(template.pk), template.name) for template in available
                   if not template.booking_event)
    choices.append(('custom', 'Write a custom message'))
    # Omitted selection preserves older callers' message contract. New forms always
    # submit an explicit mode; automated triggers never use this component.
    form.fields['notification_template'] = forms.ChoiceField(required=False, initial='default', label='Template', choices=choices)
    form.fields.setdefault('customer_message', forms.CharField(required=False, max_length=2000,
        widget=forms.Textarea(attrs={'rows': 3})))
    form.fields['customer_message'].label = 'Your message'
    from .notification_preferences import enabled
    if event in profile.notification_preferences:
        choice = enabled(profile, event)
        form.initial[field] = ('1' if choice else '0') if field == 'notify_customers' else choice
    form.notification = {'field': field, 'event': event, 'kind': kind,
        'default_message': plain_text(next((template for template in available if template.booking_event == event),
            default_template(profile.school, event)).body),
        'manage_url': reverse('scheduling:email_settings', args=[profile.school.slug])}


def context(form, recipients, *, heading):
    field = form.notification['field']
    value = form[field].value()
    return {'notification': {**form.notification, 'toggle': form[field],
        'enabled': value not in (False, '0', None, ''), 'heading': heading,
        'recipients': recipients,
        'hidden_toggle': field == 'notify_customers'}}


def recipient(item):
    from .reservation_email import variables
    values = variables(item)
    return {'id': item.pk, 'name': values['customer_name'], 'email': values['email']}


def preview_response(data):
    from .booking_email_templates import preview_content
    from core.services.email_branding import plain_text
    return {**preview_content(data), 'message': plain_text(
        data.get('email_layout', {}).get('staff_message', data['body']))}
