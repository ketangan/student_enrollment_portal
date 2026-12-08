from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command

from core.models import AdminAuditLog, School, SchoolAdminMembership, Submission
from core.payments.models import PaymentAccount
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, SubmissionFactory

pytestmark = pytest.mark.django_db


def run(*args):
    out = StringIO()
    call_command("retire_school_rows", *args, stdout=out)
    return out.getvalue()


@pytest.fixture
def retired():
    school = SchoolFactory(slug="retired-demo", is_demo=True)
    SubmissionFactory.create_batch(2, school=school)
    stranded = SchoolAdminMembershipFactory(school=school).user
    shared = SchoolAdminMembershipFactory(school=school).user
    SchoolAdminMembershipFactory(user=shared, school=SchoolFactory(slug="still-active"))
    return school, stranded, shared


def test_dry_run_reports_everything_and_changes_nothing(retired):
    school, stranded, shared = retired
    output = run("retired-demo")
    assert "core.School: 1" in output and "core.Submission: 2" in output
    assert "core.SchoolAdminMembership: 2" in output
    assert f"(not deleted): {stranded.username}" in output and shared.username not in output
    assert "Dry run only" in output
    assert School.objects.filter(pk=school.pk).exists() and Submission.objects.count() == 2
    assert not AdminAuditLog.objects.exists()


def test_apply_deletes_school_rows_keeps_accounts_and_audits(retired):
    school, stranded, shared = retired
    output = run("retired-demo", "--apply")
    assert "Deleted 1 school(s)" in output
    assert not School.objects.filter(slug="retired-demo").exists()
    assert not Submission.objects.filter(school_id=school.pk).exists()
    assert get_user_model().objects.filter(pk__in=[stranded.pk, shared.pk]).count() == 2
    assert SchoolAdminMembership.objects.filter(user=shared).count() == 1
    log = AdminAuditLog.objects.get()
    assert (log.action, log.object_id, log.object_repr) == ("delete", str(school.pk), "retired-demo")
    assert log.extra["batch_counts"]["core.Submission"] == 2


@pytest.mark.parametrize("change, reason", [
    ({"slug": "enrollment-request-demo"}, "configuration still exists"),
    ({"is_demo": False}, "not a demo school"),
    ({"stripe_customer_id": "cus_123"}, "linked to Stripe billing"),
    ({"stripe_subscription_id": "sub_123"}, "linked to Stripe billing"),
])
def test_refuses_configured_customer_or_billed_schools(change, reason):
    school = SchoolFactory(**{"slug": "retired-demo", "is_demo": True, **change})
    with pytest.raises(CommandError, match=reason):
        run(school.slug, "--apply")
    assert School.objects.filter(pk=school.pk).exists()


def test_refuses_unknown_slugs_before_touching_known_ones(retired):
    with pytest.raises(CommandError, match="Unknown school slugs: missing-demo"):
        run("retired-demo", "missing-demo", "--apply")
    assert School.objects.filter(slug="retired-demo").exists()


def test_protected_payment_evidence_blocks_deletion(retired):
    school = retired[0]
    PaymentAccount.objects.create(school=school, reference="acct_retired")
    with pytest.raises(CommandError, match="other records protect"):
        run("retired-demo", "--apply")
    assert School.objects.filter(pk=school.pk).exists()


def test_school_without_members_lists_no_stranded_accounts():
    SchoolFactory(slug="retired-demo", is_demo=True)
    assert "Accounts left" not in run("retired-demo")
