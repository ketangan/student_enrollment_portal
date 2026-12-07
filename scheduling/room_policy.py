"""Opt-in room suitability; legacy rooms without assignments remain unrestricted."""
from datetime import time
from zoneinfo import ZoneInfo

from django import forms
from django.core.exceptions import ValidationError


def policy(profile):
    from .school_navigation import load_school_config
    config = load_school_config(profile.school.slug)
    raw = (config.raw if config else {}).get('scheduling', {}).get('rooms', {})
    if not isinstance(raw, dict) or set(raw) - {'enabled', 'opens', 'closes'}:
        raise ValidationError('Choose supported room settings.')
    enabled = raw.get('enabled', False)
    if type(enabled) is not bool:
        raise ValidationError('Room management enabled must be true or false.')
    if not enabled:
        return None
    try:
        opens, closes = (time.fromisoformat(raw[key]) for key in ('opens', 'closes'))
    except (KeyError, TypeError, ValueError):
        raise ValidationError('Configure room opening and closing times.') from None
    if opens >= closes or opens.second or closes.second:
        raise ValidationError('Room closing time must follow opening time on the same day.')
    # Configuration may ship before the reviewed catalog migration is activated.
    # Keep the legacy room workflow until then, as with open trial booking.
    if not profile.school.unified_program_catalog:
        return None
    return dict(opens=opens, closes=closes)


def validate_room(profile, room, service=None, capacity=1):
    if not room or not policy(profile):
        return
    if room.location.profile_id != profile.pk or not room.is_active:
        raise ValidationError('Choose an active room in this workspace.')
    programs = list(room.programs.all())
    if programs and (not service or service.program_id not in {p.pk for p in programs}):
        raise ValidationError('Choose a room set up for this program.')
    if capacity and capacity > room.capacity:
        raise ValidationError('The class exceeds this room\'s student capacity.')


def time_error(hours, location, start, end):
    if not hours:
        return ''
    zone = ZoneInfo(location.timezone_name)
    a, b = start.astimezone(zone), end.astimezone(zone)
    if a.date() != b.date() or a.time() < hours['opens'] or b.time() > hours['closes']:
        return 'Choose a time within the room opening hours.'
    return ''


class RoomSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value and hasattr(value, 'instance'):
            room = value.instance
            option['attrs'].update({'data-programs': ' '.join(str(p.pk) for p in room.programs.all()),
                'data-location': str(room.location_id), 'data-capacity': room.capacity})
        return option


def configure_rooms(form, profile, service_field='service'):
    if 'room' not in form.fields or not policy(profile):
        return
    field = form.fields['room']
    field.queryset = field.queryset.filter(is_active=True).select_related('location').prefetch_related('programs')
    field.widget = RoomSelect(attrs={'data-program-room': '', 'data-room-service': service_field}, choices=field.choices)
    field.label_from_instance = lambda room: room.name
    if service_field in form.fields:
        form.fields[service_field].queryset = form.fields[service_field].queryset.select_related('program')
        form.fields[service_field].widget = ProgramSelect(attrs=form.fields[service_field].widget.attrs,
                                                         choices=form.fields[service_field].choices)


class ProgramSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value and hasattr(value, 'instance'):
            option['attrs']['data-program'] = value.instance.program_id or ''
        return option
