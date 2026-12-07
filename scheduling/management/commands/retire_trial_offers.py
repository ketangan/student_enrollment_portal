"""Remove unused legacy trial configuration only for an opted-in workspace."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Count

from scheduling.appointment_models import LessonBookingOffer
from scheduling.models import SchedulingProfile
from scheduling.trial_sessions import enabled


class Command(BaseCommand):
    help = 'Dry-run legacy trial-offer cleanup; --apply deletes only unreferenced records.'

    def add_arguments(self, parser):
        parser.add_argument('--school', required=True)
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        profile = SchedulingProfile.objects.select_for_update().select_related('school').get(
            school__slug=options['school'])
        if not enabled(profile):
            raise CommandError('This workspace has not enabled session-based trial booking.')
        rows = list(LessonBookingOffer.objects.filter(profile=profile).annotate(bookings=Count('lessonbooking')))
        unused = [row.pk for row in rows if not row.bookings]
        for row in rows:
            self.stdout.write(f'{row.pk}: ' + (f'retain historical reference ({row.bookings} bookings)' if row.bookings else 'remove unused offer'))
        if options['apply']:
            LessonBookingOffer.objects.filter(profile=profile, pk__in=unused).delete()
        self.stdout.write(f'{"Applied" if options["apply"] else "Dry run"}: {len(unused)} unused; {len(rows) - len(unused)} historical records retained.')
