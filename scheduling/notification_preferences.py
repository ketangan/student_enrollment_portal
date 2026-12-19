"""Per-event booking preferences, with unchanged defaults for older workspaces."""
from datetime import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.models import SchoolEmailTemplate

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


def enabled(profile, event, *, templates=None):
    if event in profile.notification_preferences:
        return profile.notification_preferences[event] is True
    if event in STAFF:
        return STAFF[event][0]
    if not getattr(profile, AUTOMATIC[event][0]):
        return False
    if event in {'party_confirmation', 'party_reminder', 'workshop_confirmation'}:
        # Previously, inactive wording fell back to the standard confirmation.
        return True
    if templates is not None:
        return not any(t.booking_event == event and not t.is_active for t in templates)
    return not SchoolEmailTemplate.objects.filter(school_id=profile.school_id, purpose='bookings',
        booking_event=event, is_active=False).exists()


def event_allowed(profile, event, occurred_at):
    """A delayed worker must not treat an old event as new after a preference change."""
    if not occurred_at or not profile.school.allows_email(occurred_at) or not enabled(profile, event):
        return False
    if not isinstance(profile.notification_event_since, dict):
        return False
    if event not in profile.notification_event_since:
        return True
    try:
        return occurred_at > datetime.fromisoformat(profile.notification_event_since[event])
    except (TypeError, ValueError):
        return False


def staff_available(profile, kind):
    from .capabilities import has_capability
    flag = 'party_notifications_enabled' if kind == 'party' else 'workshop_notifications_enabled'
    return profile.school.allows_email() and profile.enabled and has_capability(profile, 'parties' if kind == 'party' else 'workshops') and (
        bool(profile.notification_preferences) or getattr(profile, flag))


class NotificationPreferencesForm(forms.Form):
    def __init__(self, data=None, *, profile, templates):
        from .booking_email_templates import DEFAULTS
        # Older clients may still post the former grouped controls.
        if data is not None and data.get('notification_preferences_version') != '1':
            data = {event: data.get(flag, '') for event, (flag, _) in AUTOMATIC.items()} | {
                event: enabled(profile, event, templates=templates) for event in STAFF}
        super().__init__(data)
        for event in (*AUTOMATIC, *STAFF):
            self.fields[event] = forms.BooleanField(required=False, label=DEFAULTS[event][0],
                initial=enabled(profile, event, templates=templates))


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
    templates = list(SchoolEmailTemplate.objects.filter(school=current.school, purpose='bookings'))
    before = {event: enabled(current, event, templates=templates) for event in (*AUTOMATIC, *STAFF)}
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
