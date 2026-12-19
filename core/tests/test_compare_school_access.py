import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from core.models import AdminAuditLog, SchoolBillingOffer
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory
from scheduling.message_models import BookingMessage
from scheduling.tests.test_inventory import reserve, stock
from scheduling.tests.test_school_workflow_policy import configure

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def local(settings):
    settings.DEBUG = True
    settings.PORTAL_DEPLOYMENT_ENV = "shared"


def report(school, *, hold=False, **proposal):
    options = dict(school=school.slug, environment="local", leads="on", scheduling="off", inventory="off")
    out = StringIO()
    if hold:
        with pytest.raises(CommandError, match="Hold for review"):
            call_command("compare_school_access", stdout=out, **{**options, **proposal})
    else:
        call_command("compare_school_access", stdout=out, **{**options, **proposal})
    assert "sentinel" not in out.getvalue()
    return json.loads(out.getvalue())


def test_foundation_uses_actual_override_and_preserves_terms(mailoutbox):
    school = SchoolFactory(plan="growth", feature_flags={"leads_enabled": False, "extension": "sentinel"})
    SchoolAdminMembershipFactory(school=school)
    before = report(school, leads="off")
    assert before["current"] == before["proposed"] == dict(leads=False, scheduling=False, inventory=False)
    assert before["counts"]["active_enrollment_members"] == 1
    assert before["terms_and_exceptions_require_signoff"]
    SchoolBillingOffer.objects.create(school=school, mode="test", label="sentinel", base_price={"id": "sentinel"})
    after = report(school, hold=True)
    assert set(after["review"]) == {"leads_change", "billing_terms"}
    school.refresh_from_db()
    assert school.plan == "growth" and school.feature_flags == {"leads_enabled": False, "extension": "sentinel"}
    assert not AdminAuditLog.objects.exists() and not mailoutbox


def test_inventory_route_and_commitments_counted_per_school(stock, configure):
    reserve(stock)
    BookingMessage.objects.create(profile=stock.profile, state="queued", body="sentinel")
    assert report(stock.school, scheduling="on", inventory="on")["review"] == []
    configure(workflows={"optional_features": []})
    result = report(stock.school, hold=True, scheduling="on")
    assert result["current"] == result["proposed"]
    assert set(result["review"]) == {"legacy_inventory_route_loss", "inventory_records"}
    for key in ("stock_claims", "linked_offerings", "stock_levels", "catalogs"):
        assert result["counts"][key] == 1
    assert result["counts"]["open_deliveries"] == 0
    blocked = report(stock.school, hold=True)
    assert "scheduling_commitments" in blocked["review"]
    assert blocked["counts"]["future_reservations"] == 1
    assert blocked["counts"]["pending_messages"] == 1
    assert blocked["counts"]["unfinished_materials"] == 1
    other = report(SchoolFactory(plan="growth"))
    assert "stock_claims" not in other["counts"]


def test_configured_forms_remain_separate_from_staff_lead_access(monkeypatch):
    from types import SimpleNamespace
    school = SchoolFactory(plan="growth", feature_flags={"leads_enabled": False})
    monkeypatch.setattr("core.management.commands.compare_school_access.load_school_config",
                        lambda slug: SimpleNamespace(raw={"lead_forms": {"inquiry": {}}}))
    assert report(school, leads="off", hold=True)["review"] == ["inquiry_continuity"]


def test_ambiguous_rights_and_invalid_combination_are_not_approved():
    school = SchoolFactory(plan="custom", feature_flags={"leads_enabled": "sentinel"})
    result = report(school, hold=True, inventory="on")
    assert {"inventory_requires_workspace", "invalid_override", "billing_terms"} <= set(result["review"])


@pytest.mark.parametrize("environment", ["demo", "production"])
def test_wrong_environment_refused(environment):
    with pytest.raises(CommandError, match="Wrong deployment"):
        report(SchoolFactory(), environment=environment)


@pytest.mark.django_db(transaction=True)
def test_read_only_snapshot_and_deployment_boundary(settings, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL read-only transaction check")
    from core.management.commands import compare_school_access as command

    demo = SchoolFactory(is_demo=True, plan="growth")
    other = SchoolFactory(is_demo=False)
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    original = command.compare

    def inspect(school, proposed):
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            assert cursor.fetchone() == ("on",)
        return original(school, proposed)

    monkeypatch.setattr(command, "compare", inspect)
    assert report(demo, environment="demo")["review"] == []
    with pytest.raises(CommandError, match="No matching school"):
        report(other, environment="demo")
