"""One-time upgrade for schools that predate explicit automatic mail settings."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import School
from core.services.email_settings import initial_preferences
from core.services.portal_environment import deployment_environment, scope_deployment_schools
from scheduling.message_models import BookingMessage
from scheduling.trial_notifications import eligible_profile


class Command(BaseCommand):
    help = "Preview one school's automatic email choices. Never resumes delivery or sends messages."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)
        parser.add_argument("--environment", choices=["local", "demo", "production"], required=True)
        parser.add_argument("--approve", help="Exact comma-separated list of enabled choices, or none.")
        parser.add_argument("--continue-trials", type=int, help="Reviewed count of already queued trial receipts.")

    @transaction.atomic
    def handle(self, *args, **options):
        env = deployment_environment()
        if (env or "local") != options["environment"] or (not env and not settings.DEBUG):
            raise CommandError("Wrong deployment environment.")
        schools = scope_deployment_schools(School.objects.all())
        if options["approve"] is not None:
            schools = schools.select_for_update()
        school = schools.filter(slug=options["school"]).first()
        if not school:
            raise CommandError("No matching school in this environment.")
        pending = BookingMessage.objects.filter(profile__school=school,
            state__in=["sending", "queued", "retry", "uncertain"])
        trials = pending.filter(lessonbookingnotice__booking__intake__isnull=False,
            lessonbookingnotice__event_key__in=["confirmed", "payment_review"])
        queued = trials.filter(state__in=["queued", "retry"]).count()
        unresolved = trials.filter(state__in=["sending", "uncertain"]).count()
        choices = school.automatic_email_preferences or initial_preferences(school)
        enabled = {key for key, value in choices.items() if value is True}
        self.stdout.write(f"School delivery: {school.allows_email()}; pending booking messages: {pending.count()}")
        self.stdout.write(f"Trial receipts queued/retrying: {queued}; in flight/uncertain: {unresolved}")
        self.stdout.write("Enabled preferences: " + (",".join(sorted(enabled)) or "none"))
        if options["approve"] is None:
            return
        if school.automatic_email_preferences or school.automatic_email_since:
            raise CommandError("Already configured. Use Email Settings.")
        approved = options["approve"]
        if not approved or (set() if approved == "none" else set(approved.split(","))) != enabled:
            raise CommandError("Approval does not match the proposed settings.")
        if unresolved:
            raise CommandError("Reconcile in-flight or uncertain trial receipts before transitioning.")
        if queued or options["continue_trials"] is not None:
            profile = getattr(school, "scheduling_profile", None)
            if (not queued or options["continue_trials"] != queued or "trial_updates" not in enabled
                    or not profile or not eligible_profile(profile)):
                raise CommandError("Review queued trial receipts and confirm the continuing stream and exact count.")
        school.automatic_email_preferences = choices
        # A one-time snapshot preserves active streams. A paused school must never backfill.
        if not school.allows_email():
            school.automatic_email_since = {key: timezone.now().isoformat() for key in enabled}
        school.save(update_fields=["automatic_email_preferences", "automatic_email_since"])
        self.stdout.write("Preferences saved. Delivery switch unchanged.")
