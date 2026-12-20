"""School-owned booking choices. Staff defaults are not delivery permissions."""

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

AUTOMATIC = {
    'party_confirmation': ('party_notifications_enabled', 'When a party is booked'),
    'party_reminder': ('party_notifications_enabled', 'Reminds the host to finish the guest list'),
    'workshop_confirmation': ('workshop_notifications_enabled', 'When someone books a workshop'),
    'party_appointment_reminder': ('appointment_reminders_enabled', '24 hours before a party'),
    'workshop_appointment_reminder': ('appointment_reminders_enabled', '24 hours before a workshop'),
    'payment_received': ('payment_confirmations_enabled', 'When an additional payment is received'),
    'refund_completed': ('refund_confirmations_enabled', 'After a refund is completed'),
}
STAFF = {
    'rescheduled': (True, 'Default when staff edit a session'),
    'canceled': (False, 'Default when staff cancel a session'),
    'booking_updated': (True, 'Default when staff edit a reservation'),
    'booking_canceled': (False, 'Default when staff cancel a reservation'),
}


def validate_preferences(value):
    if not isinstance(value, dict) or any(key not in (*AUTOMATIC, *STAFF) or type(flag) is not bool for key, flag in value.items()):
        raise ValidationError('Choose valid booking notification preferences.')


def enabled(profile, event):
    values = profile.notification_preferences
    if event in STAFF:
        return values.get(event, STAFF[event][0]) is True
    return event in AUTOMATIC and isinstance(values, dict) and values.get(event) is True


def event_allowed(profile, event, occurred_at):
    from core.services.notifications import event_allowed as allowed
    return bool(occurred_at and profile.school.allows_email(occurred_at) and event in AUTOMATIC and
                allowed(profile.notification_preferences, profile.notification_event_since, event, occurred_at))


def staff_available(profile, kind):
    from .capabilities import has_capability
    capability = {'party': 'parties', 'workshop': 'workshops'}.get(kind)
    return bool(capability and profile.school.allows_email() and profile.enabled and has_capability(profile, capability))


class NotificationPreferencesForm(forms.Form):
    def __init__(self, data=None, *, profile):
        from .booking_email_templates import DEFAULTS
        # Only unversioned grouped posts are legacy. Never interpret new keys as blank old ones.
        version = data.get('notification_preferences_version') if data is not None else None
        legacy_fields = {flag for flag, _ in AUTOMATIC.values()}
        self.invalid_version = data is not None and (
            version not in (None, '1') or
            (version is None and bool(data.keys() & (AUTOMATIC.keys() | STAFF.keys()))) or
            (version == '1' and bool(data.keys() & legacy_fields))
        )
        if data is not None and version is None:
            data = {event: data.get(flag, '') for event, (flag, _) in AUTOMATIC.items()} | {
                event: enabled(profile, event) for event in STAFF}
        super().__init__(data)
        for event in (*AUTOMATIC, *STAFF):
            self.fields[event] = forms.BooleanField(required=False, label=DEFAULTS[event][0],
                initial=enabled(profile, event))

    def clean(self):
        if self.invalid_version:
            raise ValidationError('Notification settings changed. Refresh and try again.')
        return super().clean()


@transaction.atomic
def save(user, profile, values):
    from .models import SchedulingProfile
    from .access import require_access
    from .setup import _audit
    from .booking_email_templates import seed_defaults
    current = SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    require_access(user, profile.school.slug, 'setup.edit', capability='workshops')
    validate_preferences(values)
    if set(values) != set(AUTOMATIC) | set(STAFF):
        raise ValidationError('Choose all booking notification preferences.')
    before = {event: enabled(current, event) for event in (*AUTOMATIC, *STAFF)}
    fields = ['notification_preferences']
    from .financial_notifications import PREFIX
    now = timezone.now()
    for event in AUTOMATIC:
        if not values[event] or before[event]:
            continue
        if event in PREFIX:
            # Financial workers filter directly on these existing timestamp columns.
            field = PREFIX[event] + '_confirmations_since'
            setattr(current, field, now)
            fields.append(field)
        else:
            current.notification_event_since[event] = now.isoformat()
    fields.append('notification_event_since')
    current.notification_preferences = values
    # Keep compatibility columns as summaries, not a second editable preference.
    for flag in {row[0] for row in AUTOMATIC.values()}:
        setattr(current, flag, any(values[event] for event, row in AUTOMATIC.items() if row[0] == flag))
        fields.append(flag)
    current.save(update_fields=fields)
    seed_defaults(current, events=[event for event in AUTOMATIC if values[event]])
    _audit(user, current, current, before, 'change')
    return current
