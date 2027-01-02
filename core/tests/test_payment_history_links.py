"""Staff-only billing history; never an authority to collect or view family data."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.parse import urlsplit

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.test.utils import CaptureQueriesContext

from core.models import AdminAuditLog, School, SchoolAdminMembership
from core.payments import customer, requests
from core.payments.models import BillAssociation, LedgerEntry, PaymentAttempt
from scheduling.models import SchedulingProfile
from .test_payment_workspace import paid, toggle
from .test_standalone_payments import issue, studio

pytestmark = pytest.mark.django_db


def link(actor, school, bill, anchor, kind="payer", group=None, confirmed=True):
    return requests.associate(actor, school, bill.order.public_id, kind=kind, anchor_id=anchor.order.public_id,
                              expected_group=group, confirmed=confirmed)


def members(actor, school, bill, kind="payer"):
    data = requests.linked_history(actor, school, bill.order.public_id, kind=kind)
    assert data["kind"] == kind
    return {row["request"].pk for row in data["rows"]}


def test_siblings_and_separate_payers_are_independent(studio, client, settings, mailoutbox):
    actor, school, api = studio
    first, _ = paid(actor, school)
    second = issue(actor, school, student_name="Sibling", description="Private expense", amount_cents=3333)
    third = issue(actor, school, payer_name="Other parent", description="Separate bill")
    assert first.payer_email == second.payer_email == third.payer_email
    assert members(actor, school, first) == {first.pk}
    for confirmation in (False, None, "true", 1):
        with pytest.raises(ValidationError):
            link(actor, school, first, second, confirmed=confirmation)
    payer = link(actor, school, second, first)
    student = link(actor, school, third, first, "student")
    assert payer != student
    assert link(actor, school, second, first) == payer
    assert members(actor, school, first) == {first.pk, second.pk}
    assert members(actor, school, first, "student") == {first.pk, third.pk}
    assert members(actor, school, second, "student") == {second.pk}
    assert members(actor, school, third) == {third.pk}
    guest = client.get(urlsplit(customer.payment_url(first)).path)
    assert b"Payment received" in guest.content
    assert b"Private expense" not in guest.content and b"Separate bill" not in guest.content
    assert b"$33.33" not in guest.content
    assert str(payer).encode() not in guest.content and str(student).encode() not in guest.content
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    requests.unlink(actor, school, first.order.public_id, kind="payer", expected_group=payer)
    assert members(actor, school, first) == {first.pk}
    assert members(actor, school, second) == {second.pk}
    assert members(actor, school, first, "student") == {first.pk, third.pk}
    assert BillAssociation.objects.filter(revoked_by=actor, revoked_at__isnull=False).count() == 2
    assert AdminAuditLog.objects.filter(extra__name="payment_payer_linked").count() == 2
    assert AdminAuditLog.objects.filter(extra__name="payment_payer_unlinked").count() == 2
    second.refresh_from_db()
    assert second.student_name == "Sibling" and second.payer_name == "Payer"
    assert LedgerEntry.objects.count() == PaymentAttempt.objects.count() == 1
    assert not api.mock_calls and not mailoutbox


def test_relink_keeps_original_confirmation_and_rejects_stale_unlink(studio):
    actor, school, _ = studio
    first, second = issue(actor, school), issue(actor, school)
    key = link(actor, school, first, second)
    args = actor, school, first.order.public_id
    requests.unlink(*args, kind="payer", expected_group=key)
    with pytest.raises(ValidationError):
        requests.unlink(*args, kind="payer", expected_group=key)
    replacement = link(actor, school, second, first)
    assert replacement != key
    with pytest.raises(ValidationError):
        requests.unlink(*args, kind="payer", expected_group=key)
    assert BillAssociation.objects.filter(group_key=key, revoked_by=actor).count() == 2
    assert members(actor, school, first) == {first.pk, second.pk}


def test_no_implicit_merges_or_stale_corrections(studio):
    actor, school, _ = studio
    a, b, c, d, e = [issue(actor, school) for _ in range(5)]
    first = link(actor, school, a, b)
    other = link(actor, school, c, d)
    for source, target, group in [(a, a, first), (a, d, other), (e, b, None), (e, b, other)]:
        with pytest.raises(ValidationError):
            link(actor, school, source, target, group=group)
    assert link(actor, school, e, a, group=first) == first
    requests.unlink(actor, school, b.order.public_id, kind="payer", expected_group=first)
    assert members(actor, school, e) == {a.pk, e.pk}
    assert link(actor, school, b, d, group=other) == other
    with pytest.raises(ValidationError):
        requests.unlink(actor, school, b.order.public_id, kind="payer", expected_group=first)
    assert members(actor, school, b) == {b.pk, c.pk, d.pk}
    with pytest.raises(ValidationError):
        link(actor, school, a, c, kind="guardian")


def test_unauthorized_or_other_school_history_is_not_available(studio, settings):
    actor, school, _ = studio
    other = School.objects.create(slug="other", is_demo=True)
    SchoolAdminMembership.objects.create(user=actor, school=other, role="owner")
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True, other.pk: True}
    first, second = issue(actor, school), issue(actor, school)
    group = link(actor, school, first, second)
    for target in (other, school):
        if target == school:
            SchoolAdminMembership.objects.filter(user=actor, school=school).update(is_active=False)
        with pytest.raises(PermissionDenied):
            members(actor, target, first)
        with pytest.raises(PermissionDenied):
            link(actor, target, first, second)
        with pytest.raises(PermissionDenied):
            requests.unlink(actor, target, first.order.public_id, kind="payer", expected_group=group)
    assert BillAssociation.objects.filter(revoked_at=None).count() == 2


def test_history_query_cost_and_repeated_module_switches(studio):
    actor, school, _ = studio
    first, second = issue(actor, school), issue(actor, school)
    group = link(actor, school, first, second)
    profile = SchedulingProfile.objects.create(school=school, enabled=False)
    with CaptureQueriesContext(connection) as two:
        assert len(members(actor, school, second)) == 2
    for index in range(6):
        toggle(school, profile, index % 2 == 0, index % 2 == 1, index % 3 == 0)
        link(actor, school, issue(actor, school), first, group=group)
        assert len(members(actor, school, second)) == index + 3
    with CaptureQueriesContext(connection) as eight:
        assert len(members(actor, school, second)) == 8
    assert len(two) == len(eight)


@pytest.mark.django_db(transaction=True)
def test_simultaneous_different_associations_do_not_merge_groups(studio):
    actor, school, _ = studio
    shared, a, b = [issue(actor, school) for _ in range(3)]
    ready = Barrier(2, timeout=10)

    def attach(anchor):
        try:
            ready.wait()
            return link(actor, school, shared, anchor)
        except ValidationError:
            return None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(bool(key) for key in pool.map(attach, [a, b])) == 1
    assert len(members(actor, school, shared)) == 2
    assert BillAssociation.objects.count() == 2
