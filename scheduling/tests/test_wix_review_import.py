import csv
import io
from copy import deepcopy
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.utils import timezone

from core.models import AdminAuditLog
from core.payments.models import LedgerEntry, PaymentAttempt, PaymentOrder
from scheduling.booking_documents import snapshot
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation, Session, WorkshopRequest, PartyRequest
from scheduling.wix_review_import import import_review, prepare_csv
from .test_reservations import inventory

pytestmark = pytest.mark.django_db


def csv_data(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    stream.seek(0)
    return stream


@pytest.fixture
def import_data(inventory, settings):
    profile, offering, room, _ = inventory
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    profile.school.is_demo = True
    profile.school.save()
    day = (timezone.now() + timedelta(days=30)).strftime("%m/%d/%Y")
    row = {"Session date": day, "Start time": "08:00", "Registration date": "12/01/2026",
        "Booking contact name": "Customer", "Booking contact email": "customer@example.com",
        "Booking contact phone": "555-1234", "Spots filled": "2", "Duration": "2h, 0m",
        "Service name": "Source workshop", "Booking status": "Confirmed", "Payment status": "Partly paid",
        "Form question 1": "Names", "Form answer 1": "Alex; email customer@example.com"}
    mapping = {"Source workshop": {"kind": "workshop", "offering_id": offering.pk, "room_id": room.pk}}
    payload = prepare_csv(csv_data([row]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    return profile, row, mapping, payload


def test_dry_run_commit_retry_and_no_outbound_effects(import_data, mailoutbox):
    profile, _, _, data = import_data
    before = Session.objects.count()
    assert import_review(data, school_slug=profile.school.slug)["created"] == 1
    assert not Reservation.objects.exists()
    assert Session.objects.count() == before
    assert import_review(data, school_slug=profile.school.slug, commit=True)["created"] == 1
    assert import_review(data, school_slug=profile.school.slug, commit=True)["existing"] == 1
    item = Reservation.objects.get()
    log = AdminAuditLog.objects.get(changes__action="imported_review", object_id=str(item.pk))
    assert log.actor_type == "import" and log.actor_label == "Wix import"
    assert log.human_summary == "Reservation imported for review"
    assert item.order.review_only and item.order.account_id is None
    assert item.snapshot["source_import"]["payment_status"] == "Partly paid"
    assert item.workshop_request.purchaser_email.endswith("@example.invalid")
    assert "customer@example.com" not in item.internal_notes
    assert not item.session.is_published
    assert item.quantity == 2 and item.workshop_request.participants.count() == 2
    assert not LedgerEntry.objects.exists() and not PaymentAttempt.objects.exists()
    assert not BookingMessage.objects.exists() and not mailoutbox
    with pytest.raises(ValidationError, match="Imported review"):
        snapshot(item, "statement")
    html = render_to_string("scheduling/reservation_detail_panel.html", {"item": item})
    assert "Payment amounts unavailable" in html and "Partly paid" in html
    assert "Paid in full" not in html and "Record payment" not in html
    assert "Statement</a>" not in html


@pytest.mark.parametrize("environment", ["production", "shared"])
def test_environment_isolation(import_data, settings, environment):
    profile, _, _, data = import_data
    settings.PORTAL_DEPLOYMENT_ENV = environment
    with pytest.raises(ValidationError):
        import_review(data, school_slug=profile.school.slug, commit=True)
    assert not PaymentOrder.objects.exists()


def test_wrong_school_and_unredacted_payload_rejected(import_data):
    profile, _, _, data = import_data
    bad = deepcopy(data)
    bad["school_id"] += 1
    with pytest.raises(ValidationError):
        import_review(bad, school_slug=profile.school.slug, commit=True)
    bad = deepcopy(data)
    bad["records"][0]["notes"] = "Contact original@example.com"
    with pytest.raises(ValidationError):
        import_review(bad, school_slug=profile.school.slug, commit=True)
    assert not PaymentOrder.objects.exists()


def test_party_headcounts_and_validation_rollback(import_data):
    profile, row, mapping, _ = import_data
    mapping["Source workshop"]["kind"] = "party"
    row.update({"Form question 1": "Number of Participants", "Form answer 1": "12-16"})
    data = prepare_csv(csv_data([row]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    assert not data["records"] and data["excluded"][0]["reason"] == "Party headcount needs confirmation"
    row["Form answer 1"] = "20"
    data = prepare_csv(csv_data([row]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    result = import_review(data, school_slug=profile.school.slug, commit=True)
    assert result["created"] == 0 and result["excluded"]
    assert not PartyRequest.objects.exists() and not PaymentOrder.objects.exists()
    row["Form answer 1"] = "4"
    data = prepare_csv(csv_data([row]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    assert import_review(data, school_slug=profile.school.slug, commit=True)["created"] == 1
    assert Reservation.objects.get().quantity == 4


def test_session_grouping_and_source_time(import_data):
    profile, row, mapping, _ = import_data
    second = dict(row, **{"Booking contact email": "second@example.com"})
    data = prepare_csv(csv_data([row, second]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    result = import_review(data, school_slug=profile.school.slug, commit=True)
    assert result["created"] == 2
    assert Reservation.objects.values("session_id").distinct().count() == 1
    from zoneinfo import ZoneInfo
    assert Reservation.objects.first().starts_at.astimezone(ZoneInfo("America/New_York")).hour == 11
    assert not WorkshopRequest.objects.filter(purchaser_email__endswith="@example.com").exists()


def test_changed_snapshot_rejected(import_data):
    profile, _, _, data = import_data
    import_review(data, school_slug=profile.school.slug, commit=True)
    data["batch"] = "different"
    with pytest.raises(ValidationError, match="different import snapshot"):
        import_review(data, school_slug=profile.school.slug, commit=True)


def test_calendar_preserves_status_without_inventing_money(import_data):
    from scheduling.calendar import calendar_detail
    profile, _, _, data = import_data
    import_review(data, school_slug=profile.school.slug, commit=True)
    item = Reservation.objects.get()
    result = calendar_detail(profile, "session", str(item.session_id))
    assert result["summary"]["payment_amounts_unavailable"]
    assert result["summary"]["payments"] == []
    assert result["reservations"][0]["payment_status"] == "Wix: Partly paid"
    assert result["reservations"][0]["received"] is None
    assert result["reservations"][0]["total"] is None


def test_cross_location_mapping_is_rejected(import_data):
    profile, _, _, data = import_data
    data["records"][0]["room_id"] = -1
    with pytest.raises(ValidationError, match="boundary"):
        import_review(data, school_slug=profile.school.slug, commit=True)
    assert not Reservation.objects.exists()


def test_non_demo_school_is_rejected(import_data):
    from scheduling.models import SchedulingProfile
    profile, _, _, data = import_data
    profile.school.is_demo = False
    profile.school.save()
    with pytest.raises(SchedulingProfile.DoesNotExist):
        import_review(data, school_slug=profile.school.slug, commit=True)
    assert not Reservation.objects.exists()


@pytest.mark.parametrize("change,reason", [
    ({"Booking status": "Canceled"}, "Not confirmed"),
    ({"Session date": "1/1/2000"}, "Already started"),
    ({"Duration": "unknown"}, "Unrecognized duration"),
    ({"Duration": "0h, 0m"}, "Invalid duration"),
    ({"Spots filled": "0"}, "Invalid participant count"),
    ({"Spots filled": "two"}, "Invalid participant count"),
    ({"Payment status": "Pending unknown"}, "Unrecognized payment status"),
    ({"Service name": "Unmapped"}, "Missing/invalid source field or service mapping"),
    ({"Booking contact email": "bad"}, "Missing/invalid source field or service mapping"),
    ({"Form answer 1": "x" * 3000}, "Source notes exceed safe import length"),
    ({"Session date": "11/3/2030", "Start time": "01:30"}, "Ambiguous or nonexistent source time"),
    ({"Session date": "3/10/2030", "Start time": "02:30"}, "Ambiguous or nonexistent source time"),
])
def test_source_errors_are_reported_without_customer_data(import_data, change, reason):
    profile, row, mapping, _ = import_data
    row.update(change)
    result = prepare_csv(csv_data([row]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    assert result["records"] == []
    assert result["excluded"] == [{"row": 2, "reason": reason}]


def test_duplicate_identity_is_reported(import_data):
    profile, row, mapping, _ = import_data
    data = prepare_csv(csv_data([row, row]), school_id=profile.school_id,
        source_timezone="America/Los_Angeles", mapping=mapping, cutoff=timezone.now())
    assert len(data["records"]) == 1
    assert data["excluded"][0]["reason"].startswith("Duplicate source identity")


@pytest.mark.parametrize("change", [
    {"batch": "wrong"}, {"kind": "unknown"}, {"email": "real@example.com"},
    {"starts_at": "2030-01-01T10:00:00"},
    {"ends_at": "2000-01-01T10:00:00+00:00"},
])
def test_invalid_prepared_records_fail_closed(import_data, change):
    profile, _, _, data = import_data
    data["records"][0].update(change)
    with pytest.raises(ValidationError):
        import_review(data, school_slug=profile.school.slug, commit=True)
    assert not PaymentOrder.objects.exists()


def test_booking_that_elapsed_after_export_is_skipped(import_data):
    profile, _, _, data = import_data
    data["records"][0].update(starts_at="2000-01-01T10:00:00+00:00", ends_at="2000-01-01T12:00:00+00:00")
    result = import_review(data, school_slug=profile.school.slug, commit=True)
    assert result["created"] == 0 and result["excluded"][0]["reason"] == "Already started"


def test_import_command_defaults_to_dry_run(import_data, monkeypatch, tmp_path):
    import json
    from django.core.management import call_command, CommandError
    profile, _, _, data = import_data
    out = io.StringIO()
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    call_command("import_wix_review", school=profile.school.slug, input="-", stdout=out)
    assert json.loads(out.getvalue())["committed"] is False
    assert not Reservation.objects.exists()
    path = tmp_path / "redacted.json"
    path.write_text(json.dumps(data))
    call_command("import_wix_review", school=profile.school.slug, input=str(path), commit=True, stdout=io.StringIO())
    assert Reservation.objects.count() == 1
    path.write_text("invalid json")
    with pytest.raises(CommandError):
        call_command("import_wix_review", school=profile.school.slug, input=str(path))
