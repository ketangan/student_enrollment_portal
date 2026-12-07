"""Add configured, isolated review examples without touching existing content."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.forms_email import EmailBrandPresetForm
from core.management.commands.seed_configured_school_demo import Command as Seeder, assert_local_preview
from core.models import School, SchoolAdminMembership, SchoolEmailTemplate
from core.services.config_loader import load_school_config
from core.services.portal_environment import deployment_environment
from scheduling.models import SchedulingProfile


class Command(BaseCommand):
    help = 'Prepare configured branding, sample templates and teacher schedules in an isolated review demo.'

    def add_arguments(self, parser):
        parser.add_argument('--school', required=True)
        parser.add_argument('--admin-username', required=True)
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--with-trials', action='store_true', help='Add configured trial examples without collecting payment or sending email.')
        parser.add_argument('--enable-group-classes', action='store_true', help='Enable the shared class/session seat editor in this isolated review only.')
        parser.add_argument('--refresh-lesson-durations', action='store_true', help='Apply configured durations to fictional future lessons and separate trial offers; fail on conflicts.')

    @transaction.atomic
    def handle(self, *args, **options):
        environment = deployment_environment()
        if environment == 'production':
            raise CommandError('Review examples cannot be installed in production.')
        if environment != 'demo':
            assert_local_preview()
            if settings.EMAIL_BACKEND != 'django.core.mail.backends.locmem.EmailBackend':
                raise CommandError('Local review requires captured email delivery.')
        school = School.objects.select_for_update().get(slug=options['school'])
        config = load_school_config(school.slug)
        if not config or config.raw.get('provisioning', {}).get('demo_only') is not True:
            raise CommandError('An explicit demo-only review configuration is required.')
        if (not school.is_demo or not school.is_active or school.features.email_notifications_enabled
                or school.smtp_host or school.stripe_customer_id or school.stripe_subscription_id
                or school.app_fee_stripe_secret_key or school.app_fee_stripe_public_key):
            raise CommandError('Use an active isolated demo with automatic delivery and payments disconnected.')
        membership = SchoolAdminMembership.objects.select_related('user').filter(
            school=school, user__username=options['admin_username'], user__is_active=True, role='owner').first()
        if membership is None or membership.user.is_superuser:
            raise CommandError('Use an existing ordinary owner of this review school.')
        review = config.raw.get('review_setup')
        if not isinstance(review, dict):
            raise CommandError('Configure review_setup first.')
        # Capability access and sample presentation are explicit, not live defaults.
        # A repeated run must not reset the owner's branding preferences.
        if not school.features.enable_email_branding:
            form = EmailBrandPresetForm(review['branding'], instance=school)
            if not form.is_valid():
                raise CommandError(str(form.errors))
            form.save()
            school.use_email_branding = True
            school.feature_flags = {**school.feature_flags, 'enable_email_branding': True}
            school.save(update_fields=['use_email_branding', 'feature_flags'])
        for item in review.get('templates', []):
            SchoolEmailTemplate.objects.get_or_create(school=school, purpose='enrollment', name=item['name'],
                defaults={'subject': item['subject'], 'body': item['body'], 'is_active': True})
        seed = config.raw['demo_seed']
        if seed.get('teachers') and not SchedulingProfile.objects.filter(school=school).exists():
            Seeder().seed_scheduling(school, membership.user, seed, None)
        if 'trial_fee_cents' in review:
            from scheduling.appointment_models import LessonBookingOffer
            from scheduling.lesson_models import LessonTeacher
            from scheduling.models import Location, Room
            from scheduling.trial_intake import require_enabled
            require_enabled(school)
            fee = review['trial_fee_cents']
            if type(fee) is not int or not 50 <= fee <= 100000:
                raise CommandError('Trial fee must be an integer between 50 and 100000 cents.')
            profile = SchedulingProfile.objects.get(school=school)
            location = Location.objects.get(profile=profile, name=seed['location'])
            # Existing offers may have been edited, renamed or unpublished by staff.
            from scheduling.trial_sessions import enabled
            teacher_seeds = [] if enabled(profile) or LessonBookingOffer.objects.filter(profile=profile).exists() else seed.get('teachers', [])
            for teacher_seed in teacher_seeds:
                teacher = LessonTeacher.objects.get(profile=profile, name=teacher_seed['name'])
                room = Room.objects.get(location=location, name=teacher_seed['room'])
                for service in teacher.services.all():
                    service = self.trial_service(profile, teacher, service, review.get('trial_duration_minutes'))
                    LessonBookingOffer.objects.get_or_create(profile=profile, teacher=teacher,
                        service=service, location=location, room=room, defaults={
                            'title': f'{service.subject} trial lesson', 'published': True,
                            'public_trials': True, 'fee_cents': fee,
                            'duration_minutes': review.get('trial_duration_minutes')})
        if options.get('refresh_lesson_durations'):
            self.refresh_lesson_durations(school, seed, review)
        if options['with_trials']:
            self.seed_trials(school, membership.user, review.get('trials', []))
        if options.get('enable_group_classes'):
            profile = SchedulingProfile.objects.select_for_update().get(school=school)
            profile.capabilities = sorted(set(profile.capabilities) | {'lessons', 'workshops', 'reservations', 'group_lessons'})
            profile.native_reservations_enabled = True
            profile.full_clean()
            profile.save(update_fields=['capabilities', 'native_reservations_enabled'])
        if options['dry_run']:
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(
            f"{'Dry run rolled back' if options['dry_run'] else 'Prepared'}: {school.slug}. "
            'Existing templates and preferences preserved. No messages sent or teacher logins created.'))

    def trial_service(self, profile, teacher, service, minutes):
        from scheduling.lesson_models import LessonService
        if minutes is None or service.duration_minutes == minutes:
            return service
        if type(minutes) is not int or not 10 <= minutes <= 180:
            raise CommandError('Trial duration must be an integer between 10 and 180 minutes.')
        if profile.school.unified_program_catalog:
            return service
        trial, _ = LessonService.objects.get_or_create(profile=profile,
            name=f'{service.subject} trial lesson', defaults={'subject': service.subject,
                'duration_minutes': minutes, 'program': service.program})
        if trial.duration_minutes != minutes or trial.subject != service.subject:
            raise CommandError('The existing trial lesson type differs from the configured example. Review it first.')
        teacher.services.add(trial)
        return trial

    def refresh_lesson_durations(self, school, seed, review):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        from django.utils import timezone
        from scheduling import lessons
        from scheduling.appointment_models import LessonBookingOffer
        from scheduling.lesson_models import LessonSeries, LessonService

        profile = SchedulingProfile.objects.select_for_update().get(school=school)
        specs = {item['name']: item for teacher in seed.get('teachers', []) for item in teacher['services']}
        for name, spec in specs.items():
            service = LessonService.objects.get(profile=profile, name=name)
            service.duration_minutes = spec['duration_minutes']
            service.full_clean()
            service.save(update_fields=['duration_minutes'])
        from scheduling.trial_sessions import enabled
        offers = LessonBookingOffer.objects.none() if enabled(profile) else LessonBookingOffer.objects.filter(
            profile=profile, public_trials=True, family_booking=False).select_related('service', 'teacher')
        for offer in offers:
            offer.service = self.trial_service(profile, offer.teacher, offer.service, review.get('trial_duration_minutes'))
            if school.unified_program_catalog:
                offer.duration_minutes = review.get('trial_duration_minutes')
            offer.full_clean()
            offer.save(update_fields=['service', 'duration_minutes'])
        emails = [f'lesson-{index + 1}@example.invalid' for index in range(len(seed.get('teachers', [])) * 2)]
        series_rows = list(LessonSeries.objects.filter(profile=profile, student__household__email__in=emails,
            service__name__in=specs).select_related('service', 'teacher', 'location', 'room', 'student'))
        future = []
        from scheduling.appointments import source_booking
        for series in series_rows:
            if source_booking(series):
                raise CommandError('A sample student has a booking/payment agreement. Its duration was not changed.')
            minutes = series.service.duration_minutes
            rows = list(series.occurrences.filter(state='scheduled', starts_at__gt=timezone.now()))
            if not rows:
                continue
            series.snapshot = {**series.snapshot, 'duration_minutes': minutes}
            series.save(update_fields=['snapshot'])
            for row in rows:
                end = row.starts_at + timedelta(minutes=minutes)
                if row.ends_at != end:
                    row.ends_at = end
                    row.version += 1
                    row.save(update_fields=['ends_at', 'version'])
                future.append((series, row))
        # Validate the final combined schedule, not each new duration against stale times.
        for series, row in future:
            data = dict(service=series.service, teacher=series.teacher, location=series.location,
                        room=series.room, student=series.student)
            wall = row.starts_at.astimezone(ZoneInfo(series.snapshot['timezone'])).replace(tzinfo=None)
            planned = lessons.plan_dates(data, [wall], duration_minutes=series.snapshot['duration_minutes'], exclude_ids=[row.pk])
            if planned[0]['state'] != 'scheduled':
                raise CommandError(f"Duration change conflicts for {series.snapshot['student']}: {planned[0]['reason']}. Nothing changed.")
        self.stdout.write(f'Checked {len(future)} future fictional lessons; trial bookings and payment records preserved.')

    def seed_trials(self, school, owner, examples):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        from django.utils import timezone
        from scheduling import appointments
        from scheduling.appointment_models import LessonBooking

        profile = SchedulingProfile.objects.get(school=school)
        from scheduling.trial_sessions import enabled
        if enabled(profile):
            return self.seed_session_trials(school, owner, examples, profile)
        for example in examples:
            email = example['email']
            if not email.endswith('@example.invalid'):
                raise CommandError('Trial examples require an example.invalid email address.')
            if LessonBooking.objects.filter(series__profile=profile, contact_email=email).exists():
                continue
            offer = appointments.offers(profile).get(teacher__name=example['teacher'], service__subject=example['instrument'])
            zone = ZoneInfo(offer.location.timezone_name)
            first = timezone.localdate(timezone=zone) + timedelta(days=example.get('starts_in_days', 1))
            row = None
            for offset in range(min(14, offer.horizon_days)):
                day = first + timedelta(days=offset)
                if day > timezone.localdate(timezone=zone) + timedelta(days=offer.horizon_days):
                    break
                slots = appointments.day_slots(offer, day)
                row = next((slot for slot in slots if slot['starts_at'].astimezone(zone).strftime('%H:%M') == example['time']), None)
                if row:
                    break
            if row is None:
                raise CommandError('No conflict-free time found for a configured trial example. Nothing was changed.')
            session = {}
            token = appointments.quote(offer, row, None, None, appointments.browser_secret(session))
            appointments.confirm_booking(school.slug, session, token, {
                'contact_name': example['contact'], 'contact_email': email,
                'student_name': example['student'], 'authority': True}, actor=owner)

    def seed_session_trials(self, school, owner, examples, profile):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        from django.utils import timezone
        from scheduling import appointments, session_editor
        from scheduling.appointment_models import LessonBooking
        from scheduling.lesson_models import LessonTeacher
        from scheduling.models import Location, Room
        from scheduling.session_editor_forms import SessionEditorForm
        from scheduling.session_trial_catalog import get
        config = load_school_config(school.slug).raw
        seed = config['demo_seed']
        location = Location.objects.get(profile=profile, name=seed['location'])
        zone = ZoneInfo(location.timezone_name)
        for example in examples:
            if not example['email'].endswith('@example.invalid'):
                raise CommandError('Trial examples require an example.invalid email address.')
            if LessonBooking.objects.filter(series__profile=profile, contact_email=example['email']).exists():
                continue
            teacher = LessonTeacher.objects.get(profile=profile, name=example['teacher'])
            service = teacher.services.get(subject=example['instrument'])
            spec = next(t for t in seed['teachers'] if t['name'] == example['teacher'])
            room = Room.objects.get(location=location, name=spec['room'])
            first = timezone.localdate(timezone=zone) + timedelta(days=example.get('starts_in_days', 1))
            for offset in range(14):
                day = first + timedelta(days=offset)
                data = dict(service=service.pk, teacher=teacher.pk, location=location.pk, room=room.pk,
                    first_date=str(day), start_time=example['time'],
                    duration_minutes=config['review_setup'].get('trial_duration_minutes', 30), repeats='once',
                    revision=session_editor.revision_token(owner, profile, 'trial'))
                form = SessionEditorForm(data, profile=profile, session_format='trial')
                if not form.is_valid():
                    raise CommandError(str(form.errors))
                if any(row['state'] != 'scheduled' for row in session_editor.plan(form)):
                    continue
                series = session_editor.save(owner, school.slug, 'trial', data)
                choice = get(profile, series.public_id)
                row = appointments.day_slots(choice, day)[0]
                session = {}
                token = appointments.quote(choice, row, None, None, appointments.browser_secret(session))
                appointments.confirm_booking(school.slug, session, token, {
                    'contact_name': example['contact'], 'contact_email': example['email'],
                    'student_name': example['student'], 'authority': True}, actor=owner)
                break
            else:
                raise CommandError('No conflict-free time found for a configured trial example.')
