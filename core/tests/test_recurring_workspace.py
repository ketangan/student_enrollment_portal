from concurrent.futures import ThreadPoolExecutor
from itertools import product
from threading import Barrier
from uuid import uuid4

import pytest
from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import AdminAuditLog, PaymentNotification, School, SchoolAdminMembership, Submission
from core.payments import recurring, refunds, requests, service
from core.payments.models import PaymentAccount, PaymentOrder, RecurringAgreement, Refund
from scheduling.models import SchedulingMembership, SchedulingProfile
from .test_payment_workspace import activity, toggle
from .test_recurring_payments import activate, charge, evidence, failed
from .test_standalone_payments import issue, result, studio

pytestmark = pytest.mark.django_db


def url(school, page="list", *ids):
    return reverse("recurring_" + page, args=[school.slug, *ids])


def draft(**overrides):
    return {**dict(key=str(uuid4()), student="new", payer="new", service="new", amount="50.00",
                   student_name="Kai", payer_name="Reese", payer_email="reese@example.test",
                   description="Violin lessons"), **overrides}


def test_staff_create_is_not_authorization(studio, client, settings, mailoutbox):
    actor, school, api = studio
    client.force_login(actor)
    fields = draft(consent="true", status="active", first_charge="1999-01-01")
    path = url(school, "create")
    for bad in [dict(amount="0"), dict(amount="2.005"), dict(student_name=" "), dict(payer_email="invalid"),
                dict(student=str(uuid4())), dict(payer=str(uuid4())), dict(service=str(uuid4()))]:
        assert client.post(path, {**fields, **bad}).status_code == 400
    assert not RecurringAgreement.objects.exists()
    response = client.post(path, fields, follow=True)
    assert response.status_code == 200 and b"Not sent" in response.content
    item = RecurringAgreement.objects.get()
    assert item.status == "pending" and not item.setup_key and not hasattr(item, "authorization")
    assert item.payer_email == fields["payer_email"] and item.amount_cents == 5000
    assert client.post(path, fields).status_code == 302
    assert client.post(path, {**fields, "amount": "30"}).status_code == 400
    assert b"Select the existing" in client.post(path, draft(description="violin   LESSONS")).content
    linked = draft(student=str(item.member_key), service=str(item.service_key), payer=str(item.billing_payer_key))
    assert b"already has an open agreement" in client.post(path, linked).content
    linked.update(service="new", description="Guitar", payer_email="other@example.test", student_name="Wrong")
    assert client.post(path, linked).status_code == 302
    second = RecurringAgreement.objects.exclude(pk=item.pk).get()
    assert (second.student_name, second.payer_email, second.member_key) == ("Kai", item.payer_email, item.member_key)
    assert second.service_key != item.service_key
    assert not Submission.objects.exists() and not PaymentOrder.objects.exists()
    assert not mailoutbox and not api.mock_calls and not PaymentNotification.objects.exists()
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    detail = url(school, "detail", item.public_id)
    assert client.post(detail, dict(action="cancel", expected_status="pending")).status_code == 302
    assert RecurringAgreement.objects.get(pk=item.pk).status == "ended"
    assert RecurringAgreement.objects.get(pk=second.pk).status == "pending"


def test_only_explicit_current_billing_links(studio, client):
    actor, school, _ = studio
    client.force_login(actor)
    path = url(school, "create")
    bills = [issue(actor, school) for _ in range(2)]
    assert b"payer@example.test" not in client.get(path).content
    first, second = [b.order.public_id for b in bills]
    keys = {kind: requests.associate(actor, school, first, kind=kind, anchor_id=second,
                                    expected_group=None, confirmed=True) for kind in ("payer", "student")}
    assert b"payer@example.test" in client.get(path).content
    requests.unlink(actor, school, first, kind="payer", expected_group=keys["payer"])
    assert client.post(path, draft(**keys)).status_code == 400
    assert client.post(path, draft(student=keys["student"])).status_code == 302
    assert RecurringAgreement.objects.get().member_key == keys["student"]


def test_toggle_matrix_and_role_boundaries(studio, client, settings, mailoutbox):
    actor, school, api = studio
    profile = SchedulingProfile.objects.create(school=school, enabled=True)
    scheduler = User.objects.create(username="schedule-owner", is_staff=True)
    membership = SchedulingMembership.objects.create(profile=profile, user=scheduler, role="owner", all_locations=True)
    client.force_login(actor)
    binding = activate(actor, school)
    bill = recurring.record_invoice(school, failed(charge(binding)))
    detail = url(school, "detail", binding.agreement_id)
    invoice = url(school, "invoice", binding.agreement_id, bill.public_id)
    creation = url(school, "create")
    states = list(product([True, False], repeat=3))
    for switches in states + states[::-1]:
        toggle(school, profile, *switches)
        client.force_login(actor)
        for enabled in (True, False):
            settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
            response = client.get(url(school))
            assert response.status_code == 200 and response.context["monthly"] == 50
            assert (b"Set up recurring payment" in response.content) == enabled
            assert client.get(creation).status_code == (200 if enabled else 403)
            if not enabled:
                assert client.post(creation, draft()).status_code == 403
            assert b"Payment failed" in client.get(detail).content
            assert b"Payment failed" in client.get(invoice).content
        settings.PAYMENT_REQUEST_FIXTURES = {}
        for path in [url(school), detail, invoice, creation]:
            assert client.get(path).status_code == 404
        assert client.post(creation, draft()).status_code == 404
        settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True}
        client.force_login(scheduler)
        assert client.get(url(school)).status_code == (200 if switches[1] else 404)
    membership.all_locations = False
    membership.save()
    assert client.post(creation, draft()).status_code == 404
    assert not mailoutbox and not api.mock_calls and not PaymentNotification.objects.exists()


def test_scoped_to_school_and_agreement(studio, client, settings):
    actor, school, _ = studio
    other = School.objects.create(slug="second", display_name="Other", is_demo=True)
    SchoolAdminMembership.objects.create(school=other, user=actor, role="owner")
    PaymentAccount.objects.create(school=other, scope="platform_demo", enabled=True, reference="acct_synthetic")
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: True, other.pk: True}
    client.force_login(actor)
    client.post(url(school, "create"), draft())
    item = RecurringAgreement.objects.get()
    assert item.payer_email.encode() not in client.get(url(other, "create")).content
    assert client.post(url(other, "create"), draft(student=item.member_key)).status_code == 400
    assert client.get(url(other, "detail", item.public_id)).status_code == 404
    bill = recurring.record_invoice(school, charge(activate(actor, school)))
    bad = url(school, "invoice", item.public_id, bill.public_id)
    refund = dict(action="refund", amount="10.00", expected_net_cents=5000, key=uuid4())
    assert client.post(bad, refund).status_code == 404
    assert client.post(url(other, "invoice", bill.agreement.public_id, bill.public_id), refund).status_code == 403
    assert not Refund.objects.exists()
    SchoolAdminMembership.objects.filter(school=school).update(is_active=False)
    assert client.post(url(school, "detail", item.public_id), dict(action="cancel", expected_status="pending")).status_code == 404


@pytest.mark.parametrize("mode", ["immediate", "period_end"])
def test_cancel_is_not_settlement_and_refund_is_not_cancellation(studio, client, settings, mode):
    actor, school, api = studio
    client.force_login(actor)
    binding = activate(actor, school)
    payment = charge(binding)
    bill = recurring.record_invoice(school, failed(payment))
    detail = url(school, "detail", binding.agreement_id)
    invoice = url(school, "invoice", binding.agreement_id, bill.public_id)
    settings.PAYMENT_REQUEST_FIXTURES = {school.pk: False}
    assert b"still due" in client.get(detail).content
    stop = dict(action="cancel", expected_status="active", mode=mode, reason="Moving")
    assert b"This agreement changed" in client.post(detail, {**stop, "expected_status": "pending"}).content
    assert client.post(detail, {**stop, "mode": "bad"}).status_code == 400
    assert client.post(detail, stop).status_code == 302
    assert b"This agreement changed" in client.post(detail, stop).content
    item = RecurringAgreement.objects.get()
    assert (item.status, item.cancel_mode, item.cancellation_reason) == ("cancel_pending", mode, "Moving")
    assert b"Cancellation pending" in client.get(detail).content
    assert service.totals(bill.order)["outstanding_cents"] == 5000
    recurring.record_invoice(school, payment)
    assert b"Payment failed" in client.get(invoice).content
    refund = dict(action="refund", key=uuid4(), amount="12.00", expected_net_cents=5000)
    assert client.post(invoice, {**refund, "amount": "55"}).status_code == 400
    for _ in range(2):
        assert client.post(invoice, refund).status_code == 302
    assert b"Refund pending" in client.get(invoice).content
    approved = Refund.objects.get()
    refunds.apply_snapshot(approved, result(approved))
    assert client.post(invoice, {**refund, "key": uuid4()}).status_code == 400
    assert client.get(detail).context["bills"][0]["amounts"] == service.totals(bill.order)
    assert service.totals(bill.order)["net_cents"] == 3800
    assert RecurringAgreement.objects.get().status == "cancel_pending" and not api.mock_calls


def test_failed_and_review_states_and_query_count(studio, client):
    actor, school, _ = studio
    client.force_login(actor)
    binding = activate(actor, school)
    snapshot = charge(binding)
    recurring.record_invoice(school, failed(snapshot))
    with CaptureQueriesContext(connection) as one:
        response = client.get(url(school))
    assert b"Payment failed" in response.content and response.context["monthly"] == 50
    for _ in range(4):
        recurring.record_invoice(school, charge(activate(actor, school)))
    with CaptureQueriesContext(connection) as five:
        response = client.get(url(school))
    assert len(five) == len(one) and response.context["monthly"] == 250
    assert len(client.get(url(school), {"status": "failed"}).context["page"]) == 1
    assert len(client.get(url(school), {"search": "missing"}).context["page"]) == 0
    item = RecurringAgreement.objects.get(public_id=binding.agreement_id)
    recurring._review(item, "changed_cancellation", binding)
    response = client.get(url(school))
    assert b"Needs review" in response.content and response.context["monthly"] == 200


def test_activity_one_row_per_obligation_and_review_not_collectible(studio, client, settings):
    actor, school, _ = studio
    client.force_login(actor)
    issue(actor, school, amount_cents=2500)
    snapshot = charge(activate(actor, school))
    for _ in range(2):
        recurring.record_invoice(school, failed(snapshot))
    def counts(expected):
        measurements = {}
        for enabled in (False, True):
            settings.PAYMENT_REQUEST_FIXTURES = {school.pk: enabled}
            with CaptureQueriesContext(connection) as captured:
                response = client.get(activity(school))
            assert response.context["outstanding"] == expected
            measurements[enabled] = len(captured)
        return measurements

    small = counts(75)
    response = client.get(activity(school))
    assert len(response.context["page"]) == 2
    assert b"Recurring, period starts" in response.content
    assert client.get(activity(school), {"status": "attention"}).context["outstanding"] == 50
    assert client.get(activity(school), {"search": "Monthly"}).context["outstanding"] == 50
    for _ in range(4):
        recurring.record_invoice(school, failed(charge(activate(actor, school))))
    assert counts(275) == small
    assert not client.get(activity(school), {"dates": "last"}).context["page"]
    invoice = recurring.record_invoice(school, snapshot)
    assert client.get(activity(school)).context["outstanding"] == 225
    assert len(client.get(activity(school), {"status": "paid"}).context["page"]) == 1
    assert recurring.history(actor, school, invoice.agreement.public_id).count() == 1
    ambiguous = charge(activate(actor, school))
    due = recurring.record_invoice(school, failed(ambiguous))
    recurring._review(due.agreement, "void", ambiguous.binding, snapshot=ambiguous)
    assert client.get(activity(school)).context["outstanding"] == 225
    assert client.get(url(school, "detail", due.agreement.public_id)).context["balance"] == 0


@pytest.mark.django_db(transaction=True)
def test_concurrent_draft_retries(studio):
    actor, school, _ = studio
    payload = draft()
    barrier = Barrier(2)

    def submit():
        try:
            client = Client()
            client.force_login(actor)
            barrier.wait(timeout=10)
            return client.post(url(school, "create"), payload).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: submit(), range(2))) == [302, 302]
    assert RecurringAgreement.objects.count() == 1
    assert AdminAuditLog.objects.filter(extra__name="recurring_offered").count() == 1
