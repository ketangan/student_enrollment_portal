"""Opt-in fictional workshop data; never touches an existing customer's setup."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import School, SchoolAdminMembership
from scheduling.experience_demo.config import configuration
from scheduling.experience_demo import config as demo_config
from scheduling.capabilities import validate_capabilities
from scheduling.experience_demo.workshop_setup import saved, seed_workshops
from scheduling.models import SchedulingMembership, SchedulingProfile


def local_database():
    return demo_config.local_database()


class Command(BaseCommand):
    help = "Seed a fictional booking demo locally, or an explicitly allowlisted hosted demo."

    def add_arguments(self, parser):
        parser.add_argument("slug", choices=["plushumi-demo"])
        parser.add_argument("--password")
        parser.add_argument("--hosted", action="store_true", help="Allow additive setup for an explicitly enabled hosted demo. Does not enable password login.")
        parser.add_argument("--reset", action="store_true", help="Delete only the isolated local Plushumi rehearsal data before seeding.")

    @transaction.atomic
    def handle(self, *args, **options):
        hosted = options.get("hosted", False)
        if hosted:
            if not demo_config.hosted_demo(options["slug"]) or options["reset"] or options["password"]:
                raise CommandError("Hosted setup requires explicit demo configuration; password assignment and reset are forbidden.")
        elif not local_database():
            raise CommandError("Only the isolated loopback preview database is allowed.")
        elif not options["password"]:
            raise CommandError("A local demo password is required.")
        slug, config = options["slug"], configuration(options["slug"])
        school = saved(School, slug=slug, defaults={"display_name": config["name"], "is_demo": True,
            "feature_flags": {"booking_experience_demo": True, "email_notifications_enabled": False, "ai_summary_enabled": False}})
        if (not school.is_demo or school.stripe_customer_id or school.stripe_subscription_id
                or school.smtp_host or school.app_fee_stripe_secret_key
                or school.feature_flags.get("booking_experience_demo") is not True):
            raise CommandError("Refusing a customer or externally connected school.")
        user, created = get_user_model().objects.get_or_create(username=config["owner"],
            defaults={"first_name": "Plushumi", "is_staff": not hosted})
        if user.is_superuser or SchoolAdminMembership.objects.filter(user=user).exists() or SchedulingMembership.objects.filter(user=user).exclude(profile__school=school).exists():
            raise CommandError("Refusing an operator, enrollment or shared account.")
        if hosted:
            if not created and not SchedulingMembership.objects.filter(user=user, profile__school=school).exists():
                raise CommandError("Refusing to adopt an existing account for a hosted demo.")
            if created:
                user.set_unusable_password()
                user.save(update_fields=["password"])
        else:
            user.is_active = user.is_staff = True
            user.set_password(options["password"])
            user.save(update_fields=["password", "is_active", "is_staff"])
        capabilities = config.get("capabilities", ["workshops", "parties", "camps", "reservations", "integrations"])
        validate_capabilities(capabilities)
        profile, profile_created = SchedulingProfile.objects.get_or_create(school=school, defaults={"enabled": True,
            "capabilities": capabilities, "native_reservations_enabled": True})
        saved(SchedulingMembership, profile=profile, user=user, defaults={"role": "owner"})
        if options["reset"]:
            from scheduling.experience_demo.reset import reset_demo
            reset_demo(profile)
        seed_workshops(profile, config)
        from scheduling.experience_demo.inventory_setup import seed_inventory
        seed_inventory(profile, config, user)
        if options["reset"] or (hosted and profile_created):
            from scheduling.experience_demo.material_samples import seed_reservations
            seed_reservations(profile, user, config)
        label = "Hosted" if hosted else "Local"
        self.stdout.write(self.style.SUCCESS(f"{label} booking demo ready: /bookings/{slug}/experience/ | {config['owner']}"))
