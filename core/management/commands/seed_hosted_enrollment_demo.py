"""Explicit, enrollment-only fixture import for an existing hosted demo."""
from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.management.commands.seed_configured_school_demo import Command as LocalSeeder
from core.models import Lead, School, SchoolProgram, Submission
from core.services.config_loader import load_school_config
from core.services.portal_environment import deployment_environment


class Command(BaseCommand):
    help = "Import configured sample enrollment records into an existing demo; never create accounts or schedules."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)
        parser.add_argument("--config-file", help="Reviewed school YAML, when running an operator job before deployment.")
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        if deployment_environment() != "demo":
            raise CommandError("This import requires PORTAL_DEPLOYMENT_ENV=demo.")
        school = School.objects.select_for_update().filter(slug=options["school"], is_demo=True, is_active=True).first()
        if school is None:
            raise CommandError("Provision an active demo school first.")
        if (school.features.email_notifications_enabled or school.smtp_host
                or school.stripe_customer_id or school.stripe_subscription_id
                or school.app_fee_stripe_secret_key or school.app_fee_stripe_public_key):
            raise CommandError("Disable delivery and disconnect payments before importing sample records.")
        if options.get("config_file"):
            raw = yaml.safe_load(Path(options["config_file"]).read_text())
        else:
            config = load_school_config(school.slug)
            raw = config.raw if config else None
        if not isinstance(raw, dict) or raw.get("school", {}).get("slug") != school.slug:
            raise CommandError("The fixture configuration must belong to the selected school.")
        seed = raw.get("demo_seed", {})
        if not isinstance(seed, dict):
            raise CommandError("Configure demo_seed before importing sample records.")
        people = seed.get("hosted_students", [])
        if (not isinstance(people, list) or len(people) != 24 or any(not isinstance(p, dict)
                or not all(isinstance(p.get(k), str) and p[k].strip() for k in ("first", "last")) for p in people)
                or len({(p["first"].casefold(), p["last"].casefold()) for p in people}) != 24):
            raise CommandError("Configure 24 distinct hosted_students with first and last names.")
        programs = {p.code: p for p in SchoolProgram.objects.filter(school=school).order_by("display_order", "pk")}
        expected_codes = {item["code"] for item in seed.get("programs", [])}
        if not programs or set(programs) != expected_codes:
            raise CommandError("Provision the configured programs before importing sample records.")
        before = (Submission.objects.filter(school=school).count(), Lead.objects.filter(school=school).count())
        # Share the established idempotent record builder, not its local account/scheduling setup.
        LocalSeeder().seed_enrollment(school, programs, {**seed, "students": people})
        after = (Submission.objects.filter(school=school).count(), Lead.objects.filter(school=school).count())
        if options.get("dry_run"):
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(
            f"{'Dry run rolled back' if options.get('dry_run') else 'Imported'}: {school.slug}; "
            f"{after[0] - before[0]} registrations, {after[1] - before[1]} inquiries added. "
            "Existing edits, accounts and programs preserved; no email or scheduling changes."
        ))
