"""Workshop locations, rooms, offerings, choices and sessions for a fictional booking demo."""
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone

from scheduling.capabilities import has_capability
from scheduling.models import Camp, ChoiceGroup, ChoiceOption, Location, Offering, Room, Session


def saved(model, defaults=None, **lookup):
    return model.objects.get_or_create(**lookup, defaults=defaults or {})[0]


def seed_workshops(profile, config):
    """Idempotent: a second run keeps existing dates and staff edits."""
    first = timezone.localdate() + timedelta(days=1)
    while first.weekday() != 5:
        first += timedelta(days=1)
    for position, place in enumerate(config["locations"]):
        location = saved(Location, profile=profile, name=place["name"], defaults={"timezone_name": place["zone"]})
        room = saved(Room, location=location, name="Workshop studio", defaults={"capacity": 12})
        offering = saved(Offering, location=location, name="Plushie-making workshop", defaults={"is_published": True,
            "price_per_participant": Decimal(config["price_cents"]) / 100,
            "accepts_requests": True, "accepts_party_requests": True, "description": "Choose your design and color, then create together."})
        Offering.objects.filter(pk=offering.pk, price_per_participant__isnull=True).update(
            price_per_participant=Decimal(config["price_cents"]) / 100)
        groups = [(config["design_group"], config["designs"]), (config["color_group"], config["colors"]),
            (config["age_group"], [{"name": value} for value in ["Under 5", *map(str, range(5, 18)), "Adult", "Prefer not to say"]])]
        for order, (name, values) in enumerate(groups):
            group = saved(ChoiceGroup, offering=offering, name=name, defaults={"position": order,
                "reference_image": config["design_image"] if order == 0 else ""})
            for index, choice in enumerate(values):
                saved(ChoiceOption, group=group, label=choice["name"], defaults={"position": index,
                    "swatch": choice.get("hex", ""), "image_url": choice.get("image_url", "")})
        # Preserve dates and practice changes when the setup is run a second time.
        if not offering.sessions.exists():
            for days in (0, 7, 14):
                for hour in (10, 13, 16):
                    start = datetime.combine(first+timedelta(days=days), time(hour), ZoneInfo(place["zone"]))
                    saved(Session, offering=offering, starts_at=start, defaults={"ends_at": start+timedelta(hours=2),
                        "room": room, "capacity": 12, "is_published": True})
        if position == 0 and has_capability(profile, "camps"):
            camp_offering = saved(Offering, location=location, name="Creative plushie camp", defaults={"is_published": True})
            camp, created = Camp.objects.get_or_create(offering=camp_offering, name="Three-day creative camp",
                defaults={"price": "195.00", "deposit": "0.00", "online": False, "is_open": True})
            if created:
                dates = []
                for days in (2, 3, 4):
                    start = datetime.combine(first+timedelta(days=days), time(10), ZoneInfo(place["zone"]))
                    dates.append(saved(Session, offering=camp_offering, starts_at=start, defaults={"ends_at": start+timedelta(hours=2),
                        "room": room, "capacity": 12, "is_published": True}))
                camp.sessions.set(dates)
