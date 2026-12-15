"""Strict, operator-only import of one Wix snapshot for isolated demo review.

No normal checkout/intake service is called: those services allocate inventory,
queue confirmations and interpret zero quotes as free bookings. Imported orders
are protected from creation, and zero storage values are never payment evidence.
"""
import csv
import hashlib
import json
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.payments.models import PaymentOrder
from .import_privacy import review_email
from .models import (Offering, PartyRequest, RequestParticipant, Reservation, Room,
                     SchedulingProfile, Session, WorkshopRequest)
from .reservations import _audit, ensure_capacity, party_reservation_item, workshop_reservation_item

EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}")
STATUSES = {"Paid", "Partly paid", "Not paid", "Exempt"}


def prepare_csv(stream, *, school_id, source_timezone, mapping, cutoff):
    """Return redacted records and row-number-only exclusions, never raw emails."""
    zone = ZoneInfo(source_timezone)
    rows = list(csv.DictReader(stream))
    batch = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    records, excluded, seen = [], [], set()
    for index, row in enumerate(rows, 2):
        def clean(value):
            return EMAIL.sub(lambda m: review_email(school_id, m.group()), value.strip())

        try:
            if row["Booking status"].lower() != "confirmed":
                raise ValueError("Not confirmed")
            naive = datetime.strptime(row["Session date"] + " " + row["Start time"], "%m/%d/%Y %H:%M")
            start = naive.replace(tzinfo=zone)
            if (start.utcoffset() != start.replace(fold=1).utcoffset()
                    or start.astimezone(dt_timezone.utc).astimezone(zone).replace(tzinfo=None) != naive):
                raise ValueError("Ambiguous or nonexistent source time")
            if start <= cutoff:
                raise ValueError("Already started")
            duration = re.fullmatch(r"(\d+)h,?\s*(\d+)m", row["Duration"].strip())
            if not duration:
                raise ValueError("Unrecognized duration")
            minutes = int(duration[1]) * 60 + int(duration[2])
            if not 1 <= minutes <= 1440:
                raise ValueError("Invalid duration")
            target = mapping[row["Service name"]]
            questions = [(row.get(f"Form question {i}", ""), row.get(f"Form answer {i}", "")) for i in range(1, 11)]
            quantity = row["Spots filled"].strip()
            if target["kind"] == "party":
                quantity = next((answer.strip() for question, answer in questions if question == "Number of Participants"), "")
                count = re.fullmatch(r"(\d+)(?: people\b.*)?", quantity)
                if not count:
                    raise ValueError("Party headcount needs confirmation")
                quantity = count[1]
            if not quantity.isdigit() or not 1 <= int(quantity) <= 10000:
                raise ValueError("Invalid participant count")
            if row["Payment status"] not in STATUSES:
                raise ValueError("Unrecognized payment status")
            email = review_email(school_id, row["Booking contact email"])
            identity = [row["Registration date"], row["Service name"], start.isoformat(), email]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            if key in seen:
                raise ValueError("Duplicate source identity; reconcile in Wix")
            seen.add(key)
            notes = "\n\n".join(clean(q) + ": " + clean(a) for q, a in questions
                                  if q and q != "Unknown" and a and a != "Unknown"
                                  and not q.startswith("By checking"))
            if len(notes) > 2800:
                raise ValueError("Source notes exceed safe import length")
            records.append({"row": index, "key": key, "batch": batch,
                "offering_id": target["offering_id"], "room_id": target["room_id"],
                "kind": target["kind"], "exclusive": target.get("exclusive", False),
                "starts_at": start.isoformat(), "ends_at": (start.astimezone(dt_timezone.utc) + timedelta(minutes=minutes)).isoformat(),
                "quantity": int(quantity), "name": clean(row["Booking contact name"]), "email": email,
                "phone": clean(row["Booking contact phone"]), "notes": notes,
                "service": row["Service name"], "payment_status": row["Payment status"],
                "source_timezone": source_timezone})
        except (KeyError, ValueError, ValidationError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "Missing/invalid source field or service mapping"
            excluded.append({"row": index, "reason": reason})
    return {"version": 1, "school_id": school_id, "batch": batch, "records": records, "excluded": excluded}


@transaction.atomic
def import_review(payload, *, school_slug, commit=False):
    if settings.PORTAL_DEPLOYMENT_ENV != "demo":
        raise ValidationError("Review imports require the isolated demo environment.")
    profile = SchedulingProfile.objects.select_for_update().select_related("school").get(
        school__slug=school_slug, school__is_demo=True)
    if payload.get("version") != 1 or payload.get("school_id") != profile.school_id:
        raise ValidationError("Import target does not match the approved demo school.")
    previous = Reservation.objects.filter(profile=profile, order__review_only=True)
    if previous.exclude(snapshot__source_import__batch=payload["batch"]).exists():
        raise ValidationError("A different import snapshot already exists; reconcile it before importing again.")
    offerings = {o.pk: o for o in Offering.objects.filter(location__profile=profile).select_related("location")}
    rooms = {r.pk: r for r in Room.objects.filter(location__profile=profile, is_active=True)}
    result = {"created": 0, "existing": 0, "excluded": list(payload.get("excluded", [])), "payment_statuses": Counter()}
    sessions = {}
    for row in payload["records"]:
        if row["batch"] != payload["batch"] or row["kind"] not in {"party", "workshop"}:
            raise ValidationError("Invalid import record.")
        if not re.fullmatch(r"customer-[0-9a-f]{32}@example\.invalid", row["email"]):
            raise ValidationError("Import email addresses must be redacted.")
        for address in EMAIL.findall(json.dumps(row)):
            if not address.endswith("@example.invalid"):
                raise ValidationError("Unredacted email found in import data.")
        offering, room = offerings.get(row["offering_id"]), rooms.get(row["room_id"])
        if not offering or not room or room.location_id != offering.location_id:
            raise ValidationError("Import mapping crosses a studio or location boundary.")
        source_key = "wix-review:" + row["key"]
        existing = previous.filter(order__source_key=source_key).first()
        if existing:
            result["existing"] += 1
            continue
        start, end = datetime.fromisoformat(row["starts_at"]), datetime.fromisoformat(row["ends_at"])
        if timezone.is_naive(start) or timezone.is_naive(end) or end <= start:
            raise ValidationError("Imported times must include valid time zones.")
        if start <= timezone.now():
            result["excluded"].append({"row": row["row"], "reason": "Already started"})
            continue
        try:
            with transaction.atomic():
                common = {"submission_key": uuid.uuid4(), "submission_digest": row["key"], "browser_digest": "wix-review"}
                snap = {"workshop": row["service"], "location": offering.location.name,
                    "timezone": offering.location.timezone_name, "starts_at": start.isoformat(), "ends_at": end.isoformat()}
                if row["kind"] == "party":
                    source = PartyRequest(offering=offering, room=room, organizer_name=row["name"],
                        organizer_email=row["email"], organizer_phone=row["phone"],
                        starts_at=start, ends_at=end, group_size=row["quantity"],
                        space="exclusive" if row["exclusive"] else "shared", offering_snapshot=snap,
                        preparation_notes=row["notes"], **common)
                    source.full_clean()
                    source.save()
                    item = party_reservation_item(profile, source)
                else:
                    session_key = (offering.pk, start, end)
                    session = sessions.get(session_key)
                    if session is None:
                        session = Session(offering=offering, starts_at=start, ends_at=end,
                            capacity=room.capacity, is_published=False)
                        session.full_clean()
                        session.save()
                    source = WorkshopRequest(session=session, purchaser_name=row["name"], purchaser_email=row["email"],
                        purchaser_phone=row["phone"], session_snapshot=snap, **common)
                    source.full_clean()
                    source.save()
                    RequestParticipant.objects.bulk_create([RequestParticipant(request=source,
                        name=f"Participant {n + 1} (see imported notes)", position=n,
                        selections_deferred=bool(offering.inventory_catalog_id)) for n in range(row["quantity"])])
                    item = workshop_reservation_item(profile, source)
                    item.snapshot["staff_workshop"] = True
                item.state = "confirmed"
                item.hold_until = start
                item.internal_notes = row["notes"]
                if offering.inventory_catalog_id:
                    item.snapshot.update(material_catalog_id=offering.inventory_catalog_id,
                        material_location_id=offering.location_id, materials=[])
                    item.snapshot["workshop_selections_pending" if row["kind"] == "workshop" else "guest_selections_pending"] = True
                item.snapshot["source_import"] = {"provider": "wix", "batch": row["batch"], "key": row["key"],
                    "row": row["row"], "source_timezone": row["source_timezone"],
                    "payment_status": row["payment_status"], "payment_amounts_available": False}
                ensure_capacity(item)
                item.order = PaymentOrder.objects.create(school=profile.school, purpose="booking",
                    source_key=source_key, environment="test", merchant_reference="review-import", account=None,
                    total_cents=0, deposit_cents=0, description=row["service"], review_only=True)
                item.full_clean()
                item.save()
                _audit(None, item, "imported_review", actor_type="import", source="wix", batch=row["batch"], source_row=row["row"])
                if row["kind"] == "workshop":
                    sessions[session_key] = session
                result["created"] += 1
                result["payment_statuses"][row["payment_status"]] += 1
        except ValidationError:
            result["excluded"].append({"row": row["row"], "reason": "Booking validation/capacity requires review"})
    if not commit:
        transaction.set_rollback(True)
    return result
