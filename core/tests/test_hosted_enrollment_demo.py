from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.exceptions import ValidationError
from django.test import override_settings

from core.models import Lead, School, SchoolProgram, Submission
from scheduling.models import SchedulingProfile


pytestmark = pytest.mark.django_db
SLUG = "learn-french-with-brigitte"


@pytest.fixture
def school():
    school = School.objects.create(slug=SLUG, is_demo=True, plan="custom",
        program_field_key="interested_in", feature_flags={"email_notifications_enabled": False})
    call_command("seed_school_programs_from_yaml", school=SLUG, stdout=StringIO())
    return school


def run(**kwargs):
    with override_settings(PORTAL_DEPLOYMENT_ENV="demo"):
        call_command("seed_hosted_enrollment_demo", school=SLUG, stdout=StringIO(), **kwargs)


def test_clean_records_and_repeat_preserves_edits(school, mailoutbox):
    other = School.objects.create(slug="other", is_demo=False)
    before = School.objects.filter(pk=other.pk).values().get()
    programs = list(SchoolProgram.objects.filter(school=school).values())
    run()
    records = Submission.objects.filter(school=school)
    assert records.count() == 24
    assert len({(s.data["student_first_name"], s.data["student_last_name"]) for s in records}) == 24
    assert all(s.data["contact_email"].endswith("@example.invalid") for s in records)
    assert Lead.objects.filter(school=school).count() == 24
    assert Lead.objects.filter(school=school, converted_submission__isnull=False).count() == 1
    record = records.first()
    record.status = "Archived"
    record.save(update_fields=["status"])
    run()
    record.refresh_from_db()
    assert record.status == "Archived"
    assert records.count() == 24
    assert Lead.objects.filter(school=school).count() == 24
    assert list(SchoolProgram.objects.filter(school=school).values()) == programs
    assert School.objects.filter(pk=other.pk).values().get() == before
    assert not SchedulingProfile.objects.filter(school=school).exists()
    assert not mailoutbox


def test_dry_run_rolls_back(school):
    run(dry_run=True)
    assert not Submission.objects.filter(school=school).exists()
    assert not Lead.objects.filter(school=school).exists()


@pytest.mark.parametrize("environment", ["production", "shared", "local", ""])
def test_wrong_environment(school, environment):
    with override_settings(PORTAL_DEPLOYMENT_ENV=environment), pytest.raises((CommandError, ValidationError)):
        call_command("seed_hosted_enrollment_demo", school=SLUG)
    assert not Submission.objects.exists()


@pytest.mark.parametrize("field,value", [("is_demo", False), ("is_active", False),
    ("smtp_host", "smtp.example.invalid"), ("stripe_customer_id", "cus_example"),
    ("stripe_subscription_id", "sub_example"), ("app_fee_stripe_public_key", "pk_example"),
    ("app_fee_stripe_secret_key", "sk_example"),
    ("feature_flags", {"email_notifications_enabled": True})])
def test_unsafe_school(school, field, value):
    setattr(school, field, value)
    school.save()
    with pytest.raises(CommandError):
        run()
    assert not Submission.objects.exists()


def test_wrong_config_file_is_rejected(school, tmp_path):
    path = tmp_path / "other.yaml"
    path.write_text("school:\n  slug: other\n")
    with pytest.raises(CommandError, match="selected school"):
        run(config_file=str(path))


def test_missing_programs_rejected(school):
    SchoolProgram.objects.filter(school=school).first().delete()
    with pytest.raises(CommandError, match="configured programs"):
        run()
    assert not Submission.objects.exists()


@pytest.mark.parametrize("people", [None, [], [{"first": "Maya", "last": "Laurent"}] * 24])
def test_invalid_people_rejected(school, tmp_path, people):
    import yaml
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump({"school": {"slug": SLUG}, "demo_seed": {"hosted_students": people}}))
    with pytest.raises(CommandError, match="24 distinct"):
        run(config_file=str(path))
    assert not Submission.objects.exists()
