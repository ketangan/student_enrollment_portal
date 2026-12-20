"""Compare a proposed mapping with the existing readers. No apply mode."""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from core.models import School
from core.payments.models import PaymentAttempt, Refund
from core.services import feature_flags as ff
from core.services.config_loader import load_school_config
from core.services.ops_access import schedule_summary
from core.services.portal_environment import deployment_environment, scope_deployment_schools
from scheduling.inventory_control import inventory_dependencies
from scheduling.message_models import BookingMessage
from scheduling.models import LessonOccurrence, StockLevel
from scheduling.school_navigation import INVENTORY_FLAG


class Command(BaseCommand):
    help = "Read-only module comparison for one business. Never approves or converts rights."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)
        parser.add_argument("--environment", required=True, choices=["local", "demo", "production"])
        for module in ("leads", "scheduling", "inventory"):
            parser.add_argument("--" + module, required=True, choices=["on", "off"])

    def handle(self, *args, **options):
        env = deployment_environment()
        if (env or "local") != options["environment"] or (not env and not settings.DEBUG):
            raise CommandError("Wrong deployment environment.")
        independent = connection.vendor == "postgresql" and not connection.in_atomic_block
        if env and not independent:
            raise CommandError("Run in an independent read-only PostgreSQL transaction.")
        with transaction.atomic():
            if independent:
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            schools = scope_deployment_schools(School.objects.only(
                "slug", "feature_flags", "plan", "is_demo", "is_active", "unified_program_catalog",
                "trial_requires_activation", "trial_started_at", "trial_end_date", "trial_duration_days",
                "payment_grace_ends_at",
            ))
            school = schools.filter(slug=options["school"]).first()
            if school is None:
                raise CommandError("No matching school in this environment.")
            report = compare(school, {key: options[key] == "on" for key in ("leads", "scheduling", "inventory")})
            transaction.set_rollback(True)
        self.stdout.write(json.dumps(report, sort_keys=True))
        if report["review"]:
            raise CommandError("Hold for review. No changes made.")


def compare(school, proposed):
    flags = school.feature_flags
    if school.plan not in ff.ALL_PLANS or not isinstance(flags, dict):
        raise CommandError("Unknown plan or invalid overrides. Hold for review.")
    schedule = schedule_summary(school)
    if schedule and schedule.get("invalid"):
        raise CommandError("Invalid scheduling settings. Hold for review.")
    profile = schedule["profile"] if schedule else None
    current = {
        "leads": school.features.leads_enabled,
        "scheduling": bool(profile and profile.enabled),
        "inventory": bool(schedule and schedule["inventory"]),
    }
    config = load_school_config(school.slug)
    raw = config.raw if config else {}
    counts = {
        "active_enrollment_members": school.admin_memberships.filter(is_active=True, user__is_active=True).count(),
        "current_billing_offers": school.billing_offers.filter(is_current=True).count(),
        "unconverted_leads": school.leads.filter(converted_submission__isnull=True).count(),
        "configured_inquiry_forms": int(bool(raw.get("leads"))) + len(raw.get("lead_forms") or {}),
    }
    attempts = PaymentAttempt.objects.filter(order__school=school, order__purpose__in=["booking", "lesson_booking"])
    commitments = {
        "pending_payments": attempts.filter(state__in=PaymentAttempt.ACTIVE).count(),
        "pending_refunds": Refund.objects.filter(attempt__in=attempts, state__in=Refund.ACTIVE).count(),
    }
    inventory = {}
    if profile:
        inventory = {name: rows.count() for name, rows in inventory_dependencies(profile).items()}
        inventory["stock_levels"] = StockLevel.objects.filter(location__profile=profile).count()
        inventory["catalogs"] = profile.inventory_catalogs.count()
        counts["active_scheduling_members"] = schedule["team"]["active"]
        now = timezone.now()
        commitments.update(
            future_reservations=profile.reservations.filter(ends_at__gt=now, state__in=["held", "review", "confirmed"]).count(),
            future_lessons=LessonOccurrence.objects.filter(
                series__profile=profile, ends_at__gt=now, state__in=["scheduled", "held", "review"]).count(),
            pending_messages=BookingMessage.objects.filter(
                profile=profile, state__in=["queued", "retry", "sending", "uncertain"]).count(),
        )
    counts.update(inventory, **commitments)
    review = [key + "_change" for key in current if current[key] != proposed[key]]
    if any(key in flags and not isinstance(flags[key], bool) for key in (*ff.ALL_FLAGS, INVENTORY_FLAG)):
        review.append("invalid_override")
    if INVENTORY_FLAG in flags and not profile:
        review.append("inventory_without_profile")
    if school.plan in ff.MANUALLY_MANAGED_PLANS or counts["current_billing_offers"]:
        review.append("billing_terms")
    if not school.is_active or school.is_access_expired or school.trial_pending_activation:
        review.append("account_restrictions")
    if proposed["inventory"] and not proposed["scheduling"]:
        review.append("inventory_requires_workspace")
    # Before 2c the workflow hid some controls, but it did not restrict direct staff routes.
    if current["scheduling"] and not proposed["inventory"]:
        review.append("legacy_inventory_route_loss")
    if not (proposed["inventory"] and proposed["scheduling"]) and any(inventory.values()):
        review.append("inventory_records")
    if not proposed["scheduling"] and any(commitments.values()):
        review.append("scheduling_commitments")
    if not proposed["leads"] and (counts["unconverted_leads"] or counts["configured_inquiry_forms"]):
        review.append("inquiry_continuity")
    return {
        "current": current, "proposed": proposed, "review": review, "counts": counts,
        "plan": school.plan, "lead_override": "leads_enabled" in flags,
        "inventory_override": INVENTORY_FLAG in flags,
        "account_active": school.is_active, "access_expired": school.is_access_expired,
        "trial_pending": school.trial_pending_activation,
        "terms_and_exceptions_require_signoff": True,
    }
