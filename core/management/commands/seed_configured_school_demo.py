"""Non-destructive local fixtures using school-owned YAML and existing services."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import Lead, School, SchoolAdminMembership, SchoolProgram, Submission
from core.services.config_loader import get_program_options, load_school_config
from scheduling import lessons
from scheduling.lesson_forms import SeriesForm
from scheduling.models import (
    LessonAvailability, LessonHousehold, LessonSeries, LessonService, LessonStudent,
    LessonTeacher, Location, Room, SchedulingMembership, SchedulingProfile,
)


def assert_local_preview():
    database = settings.DATABASES["default"]
    if (not settings.DEBUG or database["NAME"] != "pontora_bookings_m1a_preview"
            or database.get("HOST") not in {"127.0.0.1", "localhost"}):
        raise CommandError("This command is restricted to the existing local preview database.")


class Command(BaseCommand):
    help = "Create a local demo from a school's demo_seed configuration; preserve existing practice edits."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)
        parser.add_argument("--password", required=True, help="Initial local account password; existing passwords are not changed.")

    @transaction.atomic
    def handle(self, *args, **options):
        assert_local_preview()
        config = load_school_config(options["school"])
        seed = config.raw.get("demo_seed") if config else None
        if not seed:
            raise CommandError("The school must have a demo_seed configuration.")
        include_scheduling = seed.get("include_scheduling", True)
        if type(include_scheduling) is not bool:
            raise CommandError("demo_seed.include_scheduling must be true or false.")
        school, _ = School.objects.get_or_create(slug=options["school"], defaults={
            "display_name": config.display_name, "website_url": config.raw["school"]["website_url"],
            "source_url": config.raw["school"]["source_url"], "is_demo": True, "plan": "custom",
            "program_field_key": config.raw["program_field_key"], "activity_tracking_enabled": True,
            "feature_flags": {**config.raw.get("provisioning", {}).get("feature_flags", {}),
                "email_notifications_enabled": False},
        })
        if (not school.is_demo or school.smtp_host or school.stripe_customer_id
                or school.app_fee_stripe_secret_key or school.features.email_notifications_enabled):
            raise CommandError("Refusing to modify a live school or a demo with email/payment delivery enabled.")
        admin = self.account(seed["admin_username"], options["password"], school, staff=True)
        SchoolAdminMembership.objects.get_or_create(school=school, user=admin, defaults={"role": "owner"})
        programs = {}
        capacities = {item["code"]: item["capacity"] for item in seed["programs"]}
        for position, item in enumerate(get_program_options(config)):
            programs[item["value"]], _ = SchoolProgram.objects.get_or_create(school=school, code=item["value"], defaults={
                "name": item["label"], "display_order": position, "capacity": capacities[item["value"]],
                "auto_enroll": False,
            })
        self.seed_enrollment(school, programs, seed)
        if include_scheduling:
            self.seed_scheduling(school, admin, seed, options["password"])
        self.stdout.write(self.style.SUCCESS(f"Local demo ready: {school.slug}. Existing records and passwords preserved."))

    def account(self, username, password, school, *, staff):
        user, created = get_user_model().objects.get_or_create(username=username, defaults={"is_staff": staff})
        if (user.is_superuser or SchoolAdminMembership.objects.filter(user=user).exclude(school=school).exists()
                or SchedulingMembership.objects.filter(user=user).exclude(profile__school=school).exists()
                or LessonTeacher.objects.filter(login_user=user).exclude(profile__school=school).exists()):
            raise CommandError("Refusing to reuse an operator or another school's account.")
        if not created and not (SchoolAdminMembership.objects.filter(user=user, school=school).exists()
                or LessonTeacher.objects.filter(login_user=user, profile__school=school).exists()):
            raise CommandError("An unrelated account already has the requested username.")
        if created:
            user.set_password(password)
            user.save(update_fields=["password"])
        return user

    def seed_enrollment(self, school, programs, seed):
        now = timezone.now()
        statuses = ["Enrolled", "Enrolled", "Enrolled", "Enrolled", "Enrolled",
                    "Waitlisted", "In Review", "Needs Follow Up", "New", "New", "New", "New"]
        people = seed["students"]
        codes = list(programs)
        registration_data = seed.get("registration_data", {})
        program_data = seed.get("program_data", {})
        lead_data = seed.get("lead_data", {})
        email_field = seed.get("registration_email_field", "contact_email")
        phone_field = seed.get("registration_phone_field", "contact_phone")
        for index in range(24):
            person = people[index % len(people)]
            code = codes[index % len(codes)]
            email = f"{person['first'].lower()}.{index + 1}@example.invalid"
            sub, created = Submission.objects.get_or_create(school=school, data__demo_key=f"registration-{index}", defaults={
                "status": statuses[index % len(statuses)], "program": programs[code],
                "data": {**registration_data, **program_data.get(code, {}), **person.get("registration_data", {}),
                    "demo_key": f"registration-{index}", "student_first_name": person["first"],
                    "student_last_name": person["last"], school.program_field_key: code,
                    email_field: email, phone_field: f"323555{1000 + index}"},
            })
            if created:
                updates = {"created_at": now - timedelta(days=index * 2)}
                if sub.status == "Needs Follow Up":
                    updates["next_follow_up_at"] = now - timedelta(days=2)
                Submission.objects.filter(pk=sub.pk).update(**updates)
        for index, person in enumerate(people):
            lead, created = Lead.objects.get_or_create(school=school, email=f"inquiry-{index + 1}@example.invalid", defaults={
                "name": f"{person['first']} {person['last']}", "phone": f"323555{1100 + index}",
                "source": "website", "status": "contacted" if index < 3 else "new",
                "interested_in_value": codes[index % len(codes)],
                "interested_in_label": programs[codes[index % len(codes)]].name,
                "data": {**lead_data, school.program_field_key: codes[index % len(codes)]},
            })
            if created and index < 3:
                Lead.objects.filter(pk=lead.pk).update(next_follow_up_at=now - timedelta(days=1))
            if created and index == 0:
                sub = Submission.objects.get(school=school, data__demo_key="registration-0")
                Lead.objects.filter(pk=lead.pk).update(status="enrolled", converted_submission=sub, converted_at=now)

    def seed_scheduling(self, school, admin, seed, password):
        unified = seed.get('unified_program_catalog', False)
        if type(unified) is not bool:
            raise CommandError('demo_seed.unified_program_catalog must be true or false.')
        if unified and not school.unified_program_catalog:
            if LessonService.objects.filter(profile__school=school).exists():
                raise CommandError('Map existing lesson services before enabling the shared program catalog.')
            school.unified_program_catalog = True
            school.save(update_fields=['unified_program_catalog'])
        profile, _ = SchedulingProfile.objects.get_or_create(school=school, defaults={
            "enabled": True, "capabilities": ["lessons"], "lessons_enabled": True,
            "message_preview_enabled": True, "calendar_enabled": True,
        })
        if profile.native_reservations_enabled or profile.party_notifications_enabled or profile.workshop_notifications_enabled:
            raise CommandError("The local fixture must not have live booking or notification settings.")
        host, _ = SchedulingMembership.objects.get_or_create(profile=profile, user=admin, defaults={"role": "owner"})
        location, _ = Location.objects.get_or_create(profile=profile, name=seed["location"], defaults={"timezone_name": seed["timezone"]})
        teachers = seed.get('teachers')
        if teachers:
            for index, teacher_seed in enumerate(teachers):
                self.seed_teacher(school, profile, admin, None, location, teacher_seed,
                    seed['students'][index * 2:index * 2 + 2], index * 2)
            return
        teacher_user = self.account(seed["teacher_username"], password, school, staff=False)
        self.seed_teacher(school, profile, admin, host, location, {
            'name': seed['teacher_name'], 'room': seed['room'],
            'services': [{'name': seed['service'], 'subject': seed['subject'], 'duration_minutes': seed['duration_minutes']}],
            'availability': seed['availability'],
        }, seed['students'][:2], 0, teacher_user=teacher_user)

    def seed_teacher(self, school, profile, admin, host, location, seed, people, offset, *, teacher_user=None):
        room, _ = Room.objects.get_or_create(location=location, name=seed['room'], defaults={'capacity': 2})
        services = []
        for item in seed['services']:
            program = None
            if school.unified_program_catalog:
                program = SchoolProgram.objects.filter(school=school, code=item.get('program_code'),
                    is_active=True, is_deleted=False).first()
                if program is None:
                    raise CommandError(f"Configure an active program_code for {item['name']}.")
            service, _ = LessonService.objects.get_or_create(profile=profile, name=item['name'], defaults={
                'subject': item['subject'], 'duration_minutes': item['duration_minutes'], 'program': program})
            if school.unified_program_catalog and service.program_id != program.pk:
                raise CommandError(f"Review the existing program mapping for {item['name']}.")
            services.append(service)
        service = services[0]
        teacher, _ = LessonTeacher.objects.get_or_create(profile=profile, name=seed["name"], defaults={
            "login_user": teacher_user, "booking_host": host})
        teacher.services.add(*services)
        for window in seed["availability"]:
            LessonAvailability.objects.get_or_create(teacher=teacher, location=location, weekday=window["weekday"],
                start_time=time.fromisoformat(window["start"]), end_time=time.fromisoformat(window["end"]))
        zone = ZoneInfo(location.timezone_name)
        first = timezone.localdate(timezone=zone) + timedelta(days=1)
        while first.weekday() != seed["availability"][0]["weekday"]:
            first += timedelta(days=1)
        for index, person in enumerate(people):
            family, _ = LessonHousehold.objects.get_or_create(profile=profile, email=f"lesson-{offset + index + 1}@example.invalid",
                defaults={"name": f"{person['first']} {person['last']}"})
            student, _ = LessonStudent.objects.get_or_create(household=family, name=family.name)
            if LessonSeries.objects.filter(profile=profile, student=student).exists():
                continue
            starts = datetime.combine(first, time.fromisoformat(seed["availability"][0]["start"])) + timedelta(hours=index)
            data = {"student": student.pk, "teacher": teacher.pk, "service": service.pk,
                "location": location.pk, "room": room.pk, "first_date": str(first),
                "last_date": str(first + timedelta(days=21)), "start_time": starts.strftime("%H:%M"), "interval_weeks": "1"}
            if school.unified_program_catalog:
                data['duration_minutes'] = service.duration_minutes
            form = SeriesForm(data, profile=profile)
            if not form.is_valid():
                raise CommandError(str(form.errors))
            rows = lessons.plan_series(form.cleaned_data)
            token = lessons.preview_token(admin, profile, data, form.cleaned_data, rows)
            lessons.create_series(admin, school.slug, data, token)
