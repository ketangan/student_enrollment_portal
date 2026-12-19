"""Provision form-based schools without copying local or demonstration data."""
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from core.models import School, SchoolAdminMembership
from core.services.config_loader import load_school_config
from core.services.feature_flags import ALL_FLAGS, ALL_PLANS, SCHOOL_EMAIL_FLAG
from core.services.portal_environment import deployment_environment
from scheduling.models import LessonTeacher, SchedulingMembership


class Command(BaseCommand):
    help = "Provision inquiry/registration forms and an owner; never import sample customers or send email."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)
        parser.add_argument("--environment", required=True, choices=["local", "demo", "production"])
        parser.add_argument("--admin-username", required=True)
        parser.add_argument("--admin-email", required=True)
        parser.add_argument("--password-env", default="PONTORA_INITIAL_ADMIN_PASSWORD")
        parser.add_argument("--plan", choices=ALL_PLANS)
        parser.add_argument("--enable-email", action="store_true", help="Enable at creation only. Resume existing schools in Ops.")
        parser.add_argument("--notification-email", help="Staff recipient for new inquiries and registrations.")
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        environment = options["environment"]
        actual = deployment_environment()
        if environment == "local":
            if actual is not None or not settings.DEBUG:
                raise CommandError("Local setup requires DEBUG and the shared local environment.")
            from core.management.commands.seed_configured_school_demo import assert_local_preview
            assert_local_preview()
        elif actual != environment:
            raise CommandError("Requested environment does not match PORTAL_DEPLOYMENT_ENV.")
        if environment == "production" and not options["plan"]:
            raise CommandError("Production setup requires an explicitly approved --plan.")
        try:
            validate_email(options["admin_email"])
            if options["notification_email"]:
                validate_email(options["notification_email"])
            config = load_school_config(options["school"])
        except (ValidationError, FileNotFoundError) as exc:
            raise CommandError(str(exc)) from exc
        if config is None or not isinstance(config.raw.get("provisioning"), dict):
            raise CommandError("The school needs an explicit provisioning configuration.")
        policy = config.raw["provisioning"]
        if type(policy.get("demo_only", False)) is not bool:
            raise CommandError("provisioning.demo_only must be true or false.")
        if policy.get("demo_only") and environment == "production":
            raise CommandError("This configuration is for demo review only, not production onboarding.")
        flags = policy.get("feature_flags", {})
        if not isinstance(flags, dict) or any(key not in ALL_FLAGS or type(value) is not bool for key, value in flags.items()):
            raise CommandError("provisioning.feature_flags must contain known boolean feature settings.")
        field_key = config.raw.get("program_field_key", "")
        if not field_key:
            raise CommandError("Configure program_field_key before provisioning this school.")
        school_config = config.raw.get("school", {})
        school, created = School.objects.get_or_create(slug=options["school"], defaults={
            "display_name": config.display_name,
            "website_url": school_config.get("website_url", ""),
            "source_url": school_config.get("source_url", ""),
            "is_demo": environment != "production", "plan": options["plan"] or "custom",
            "program_field_key": field_key,
            "feature_flags": {**flags, SCHOOL_EMAIL_FLAG: options["enable_email"]},
            "notification_to_emails": options["notification_email"] or "",
            "leads_notify_to_emails": options["notification_email"] or "",
        })
        if school.is_demo != (environment != "production"):
            raise CommandError("Refusing to convert a school across demo/production boundaries.")
        if options["enable_email"] and not created:
            if school.smtp_host:
                raise CommandError("Custom SMTP is configured. Choose Pontora email in Settings before enabling it here.")
            if not school.allows_email():
                raise CommandError("Use School Email Delivery in Ops to resume an existing school.")
        if school.program_field_key and school.program_field_key != field_key:
            raise CommandError("Existing program field differs from configuration; review before proceeding.")
        user, new_user = get_user_model().objects.get_or_create(username=options["admin_username"], defaults={
            "email": options["admin_email"], "is_staff": True,
        })
        membership = SchoolAdminMembership.objects.filter(school=school, user=user)
        if (user.is_superuser
                or SchoolAdminMembership.objects.filter(user=user).exclude(school=school).exists()
                or SchedulingMembership.objects.filter(user=user).exclude(profile__school=school).exists()
                or LessonTeacher.objects.filter(login_user=user).exclude(profile__school=school).exists()
                or (not new_user and not membership.filter(role="owner").exists())):
            raise CommandError("Refusing to reuse an unrelated, non-owner, or cross-school account.")
        if new_user:
            password = os.environ.get(options["password_env"], "")
            if not password or (environment != "local" and len(password) < 12):
                raise CommandError("Set the initial password environment variable (12+ characters for hosted accounts).")
            if environment != "local":
                try:
                    validate_password(password, user)
                except ValidationError as exc:
                    raise CommandError(str(exc)) from exc
            user.set_password(password)
            user.save(update_fields=["password"])
        SchoolAdminMembership.objects.get_or_create(school=school, user=user, defaults={"role": "owner"})
        call_command("seed_school_programs_from_yaml", school=school.slug, stdout=self.stdout)
        if options["notification_email"]:
            school.notification_to_emails = options["notification_email"]
            school.leads_notify_to_emails = options["notification_email"]
            school.save(update_fields=["notification_to_emails", "leads_notify_to_emails"])
        if options["dry_run"]:
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(
            f"{'Dry run rolled back' if options['dry_run'] else 'Provisioned'}: {school.slug} ({environment}). "
            "Existing passwords/settings preserved unless explicitly requested; no sample data or emails sent."
        ))
