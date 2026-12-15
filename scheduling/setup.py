"""Validated setup writes. All supported writers serialize on the tenant profile."""

import json
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.forms.models import model_to_dict
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.models import AdminAuditLog
from .access import require_location_access, staff_locations, location_restricted
from .capabilities import require_capability, has_capability
from .editing import protect_edit
from .forms import LocationForm, OfferingForm, RoomForm, WorkshopSessionForm
from .models import Location, Offering, PartyPackage, Room, SchedulingProfile, Session
from .party_forms import PartyPackageForm


FORMS = {"locations": LocationForm, "rooms": RoomForm, "workshops": OfferingForm, "sessions": WorkshopSessionForm}
FORMS.update(party_packages=PartyPackageForm)


def records(profile, kind):
    if kind == "party_packages":
        require_capability(profile, "parties")
        return PartyPackage.objects.filter(offering__location__in=staff_locations(profile)).select_related("offering__location")
    if kind in {"workshops", "sessions"}:
        require_capability(profile, "workshops")
    if kind == "locations":
        return staff_locations(profile)
    if kind == "rooms":
        from .room_policy import policy
        rooms = Room.objects.filter(location__in=staff_locations(profile)).select_related("location")
        return rooms.filter(is_active=True) if policy(profile) else rooms
    if kind == "workshops":
        items = Offering.objects.filter(location__in=staff_locations(profile), visit_program__isnull=True).select_related("location")
        return items if has_capability(profile, "camps") else items.filter(camps__isnull=True)
    if kind == "sessions":
        return Session.objects.filter(offering__in=records(profile, "workshops"),
            canceled_at__isnull=True).select_related("offering__location", "room")
    raise Http404("Page not found")


def edit_permission(kind):
    return "sessions.edit" if kind == "sessions" else "setup.edit"


def build_form(profile, kind, data=None, pk=None, offering_pk=None):
    if kind == "locations" and not pk and location_restricted(profile):
        raise Http404("Only school-wide administrators can add locations.")
    objects = records(profile, kind)
    instance = get_object_or_404(objects, pk=pk) if pk else None
    if kind == "sessions":
        offering = instance.offering if instance else get_object_or_404(records(profile, "workshops"), pk=offering_pk)
        with timezone.override(ZoneInfo(offering.location.timezone_name)):
            form = WorkshopSessionForm(data, instance=instance, offering=offering)
    else:
        form_class = FORMS[kind]
        if kind == 'rooms':
            from .room_policy import policy
            if policy(profile):
                from .room_management import ManagedRoomForm
                form_class = ManagedRoomForm
        form = form_class(data, instance=instance, profile=profile)
    form = protect_edit(form, profile)
    if kind == "workshops" and not pk and profile.native_reservations_enabled:
        from .capabilities import has_capability
        from .workshop_schedule import WorkshopScheduleForm
        if has_capability(profile, "reservations"):
            from .group_lessons import scheduling_only, configure_teacher_fields
            if scheduling_only(profile):
                from .workshop_schedule import NewSessionForm
                locations = staff_locations(profile)
                selected = str((data or {}).get("location", ""))
                location = locations.filter(pk=int(selected)).first() if selected.isdecimal() and len(selected) < 19 else locations.first()
                if location:
                    form.instance.location = location
                    form.initial["location"] = location.pk
                    if locations.count() == 1:
                        from django import forms
                        form.fields["location"].disabled = True
                        form.fields["location"].widget = forms.HiddenInput()
                    form.fields['description'].widget.attrs['rows'] = 2
                    form.schedule_form = NewSessionForm(data, offering=form.instance, action="create", split_start=True)
                    configure_teacher_fields(form.schedule_form, profile, required=True)
            else:
                form.schedule_form = WorkshopScheduleForm(data, profile=profile, prefix="schedule")
    return form


def setup_snapshot(instance):
    state = model_to_dict(instance)
    for field in instance._meta.many_to_many:
        state[field.name] = sorted(value.pk for value in state.get(field.name, []))
    return state


def _audit(user, profile, instance, before, action):
    after = json.loads(json.dumps(setup_snapshot(instance), cls=DjangoJSONEncoder))
    before = json.loads(json.dumps(before, cls=DjangoJSONEncoder))
    AdminAuditLog.objects.create(
        actor=user, actor_type="customer" if user is None else "staff", action=action, model_label=instance._meta.label_lower,
        object_id=str(instance.pk), object_repr=str(instance),
        changes={key: {"from": before.get(key), "to": value} for key, value in after.items() if before.get(key) != value},
        extra={"scheduling_profile_id": profile.pk, "school_slug": profile.school.slug},
    )


@transaction.atomic
def save_setup(user, school_slug, kind, data, pk=None, offering_pk=None):
    profile, _ = require_location_access(user, school_slug, edit_permission(kind))
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    # Re-check access after waiting for another setup writer.
    profile, _ = require_location_access(user, school_slug, edit_permission(kind))
    form = build_form(profile, kind, data, pk, offering_pk)
    before = setup_snapshot(form.instance) if pk else {}
    zone = form.instance.offering.location.timezone_name if kind == "sessions" else "UTC"
    with timezone.override(ZoneInfo(zone)):
        if form.is_valid():
            schedule = getattr(form, "schedule_form", None)
            if schedule:
                schedule.offering = form.instance
                if not schedule.is_valid():
                    form.add_error(None, "Please correct the schedule below.")
                    return form
                if schedule.cleaned_data.get("mode"):
                    from core.models import School
                    School.objects.select_for_update().get(pk=profile.school_id)
            try:
                # ModelForm omits server-owned fields from constraint validation.
                form.instance.full_clean()
            except ValidationError as exc:
                for field, errors in exc.message_dict.items():
                    form.add_error(field if field in form.fields else None, errors)
            else:
                try:
                    # Roll back the workshop too if any proposed session conflicts.
                    with transaction.atomic():
                        instance = form.save()
                        if schedule and schedule.cleaned_data.get("mode"):
                            from .workshop_schedule import creation_plan
                            sessions = creation_plan(instance, schedule.cleaned_data)
                            for session in sessions:
                                session.save()
                                _audit(user, profile, session, {}, "add")
                            from .group_lessons import scheduling_only
                            if scheduling_only(profile):
                                instance.is_published = True
                                instance.save(update_fields=["is_published"])
                except ValidationError as exc:
                    form.instance.pk = None
                    form.add_error(None, exc.messages)
                    return form
                if kind == "locations":
                    from .models import Material, StockLevel
                    for material in Material.objects.filter(profile=profile):
                        StockLevel.objects.get_or_create(material=material, location=instance)
                _audit(user, profile, instance, before, "change" if pk else "add")
    return form


@transaction.atomic
def set_publication(user, school_slug, kind, pk, publish):
    if kind not in {"workshops", "sessions"}:
        raise Http404("Page not found")
    profile, _ = require_location_access(user, school_slug, edit_permission(kind))
    SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
    profile, _ = require_location_access(user, school_slug, edit_permission(kind))
    instance = get_object_or_404(records(profile, kind), pk=pk)
    if instance.is_published == publish:
        return instance
    before = model_to_dict(instance)
    if publish:
        if kind == "workshops" and not instance.accepts_party_requests and not instance.sessions.filter(is_published=True, starts_at__gt=timezone.now()).exists():
            raise ValidationError("Publish at least one upcoming session before publishing this workshop.")
        if kind == "sessions" and instance.starts_at <= timezone.now():
            raise ValidationError("A session that has already started cannot be published.")
    instance.is_published = publish
    instance.full_clean()
    instance.save(update_fields=["is_published"])
    _audit(user, profile, instance, before, "change")
    return instance
