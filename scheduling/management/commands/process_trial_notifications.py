from django.core.management.base import BaseCommand, CommandError

from core.services.portal_environment import scope_deployment_schools
from scheduling.models import SchedulingProfile
from scheduling.trial_notifications import enabled, process


class Command(BaseCommand):
    help = 'Deliver queued, explicitly enabled demo trial notifications; never backfill old drafts.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=20)

    def handle(self, *args, **options):
        if not 1 <= options['limit'] <= 20:
            raise CommandError('Limit must be between 1 and 20.')
        count = failures = 0
        profiles = scope_deployment_schools(SchedulingProfile.objects.filter(
            enabled=True, lessons_enabled=True).select_related('school'), 'school__')
        for profile in profiles.iterator(chunk_size=100):
            try:
                if enabled(profile):
                    count += process(profile.pk, options['limit'])
            except Exception:
                failures += 1
                self.stderr.write(f'Trial email processing failed for school ID {profile.school_id}.')
        if failures:
            raise CommandError(f'{failures} school(s) failed; review the outbox before retrying.')
        self.stdout.write(f'Processed {count} trial notification(s).')
