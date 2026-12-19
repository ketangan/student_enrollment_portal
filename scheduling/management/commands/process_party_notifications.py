from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.utils import timezone
from django.db.models import Q

from scheduling.models import SchedulingProfile
from scheduling.message_models import BookingMessage
from scheduling.party_notifications import capture_for_reservation, process, live_enabled
from scheduling.reservation_email import demo_delivery_enabled
from core.services.portal_environment import scope_deployment_schools


class Command(BaseCommand):
    help = "Capture party confirmations/reminders and process the existing outbox. Live delivery is explicitly gated."

    def add_arguments(self, parser):
        scope = parser.add_mutually_exclusive_group(required=True)
        scope.add_argument("--school")
        scope.add_argument("--all-schools", action="store_true")
        parser.add_argument("--limit", type=int, default=20)

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 20:
            raise CommandError("Limit must be between 1 and 20.")
        demo_slugs = getattr(settings, "BOOKING_HOSTED_DEMO_SLUGS", ())
        profiles = SchedulingProfile.objects.select_related("school").filter(
            ~Q(notification_preferences={})
            | Q(pk__in=BookingMessage.objects.filter(reservation__isnull=False,
                state__in=['queued', 'retry', 'sending'], created_by__isnull=False).values('profile_id'))
            | Q(school__is_demo=True, school__slug__in=demo_slugs), enabled=True)
        profiles = scope_deployment_schools(profiles, "school__")
        if options["all_schools"]:
            if settings.DEBUG or not (settings.BOOKINGS_PARTY_EMAIL_ENABLED or
                    demo_slugs and getattr(settings, "BOOKING_HOSTED_DEMO_HOSTS", ())):
                self.stdout.write("Party email delivery is disabled; no schools processed.")
                return
            if not settings.BOOKINGS_PARTY_EMAIL_ENABLED:
                profiles = profiles.filter(school__is_demo=True)
        else:
            profiles = profiles.filter(school__slug=options["school"])
            if not profiles.exists():
                raise CommandError("Enable party notifications for this school first.")
        count = 0
        failures = 0
        for profile in profiles.iterator(chunk_size=100):
            if options["all_schools"] and not (live_enabled(profile) or demo_delivery_enabled(profile)):
                continue
            try:
                from scheduling.financial_notifications import capture_due
                capture_due(profile)
                reservations = profile.reservations.filter(Q(party_request__isnull=False) | Q(workshop_request__isnull=False),
                    state="confirmed", starts_at__gt=timezone.now())
                if profile.school.is_demo:
                    reservations = reservations.filter(order__environment="test", created_at__gte=profile.demo_notifications_since)
                elif options["all_schools"]:
                    reservations = reservations.filter(order__environment="live")
                for pk in reservations.values_list("pk", flat=True).iterator(chunk_size=200):
                    capture_for_reservation(pk)
                count += process(profile.pk, options["limit"])
            except Exception:
                # One school's failure must not starve the remaining schools.
                failures += 1
                self.stderr.write(f"Party email processing failed for school ID {profile.school_id}.")
        if failures:
            raise CommandError(f"{failures} school(s) failed; review the booking outbox before retrying.")
        self.stdout.write(f"Processed {count} message(s). Review the outbox for acceptance status.")
