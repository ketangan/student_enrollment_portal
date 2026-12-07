"""Explicit, additive mapping with optional local-only catalog activation."""
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import School, SchoolProgram
from core.services.portal_environment import deployment_environment
from scheduling.lesson_models import LessonService
from scheduling.models import SchedulingProfile


class Command(BaseCommand):
    help = "Preview explicit demo service-to-program mappings; --apply saves only program references."

    def add_arguments(self, parser):
        parser.add_argument("--mapping", required=True, type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--activate-local", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        environment = deployment_environment()
        if options["activate_local"] and (not options["apply"] or not settings.DEBUG or environment in ("production", "demo")):
            raise CommandError("Activation requires --apply in a local debug environment.")
        if environment == "production" or not (environment == "demo" or settings.DEBUG):
            raise CommandError("Only local preview or demo environments are allowed.")
        try:
            manifest = json.loads(options["mapping"].read_text())
        except (OSError, ValueError) as exc:
            raise CommandError("Cannot read the mapping JSON file.") from exc
        if not isinstance(manifest, dict) or set(manifest) != {"school", "services"}:
            raise CommandError("Expected school and services in the mapping file.")
        if not isinstance(manifest["school"], str) or not isinstance(manifest["services"], list):
            raise CommandError("School must be a slug and services must be a list.")
        school = School.objects.select_for_update().filter(slug=manifest["school"], is_demo=True).first()
        if school is None:
            raise CommandError("Choose an existing demo school.")
        profile = SchedulingProfile.objects.select_for_update().filter(school=school).first()
        if profile is None:
            raise CommandError("This school has no scheduling profile.")
        services = {s.pk: s for s in LessonService.objects.select_for_update().filter(profile=profile)}
        programs = {p.code: p for p in SchoolProgram.objects.select_for_update().filter(
            school=school, is_deleted=False)}
        seen, changes, rows = set(), [], []
        for entry in manifest["services"]:
            required = {"service_id", "expected_name", "expected_subject", "expected_duration_minutes", "program_code"}
            if not isinstance(entry, dict) or set(entry) != required:
                raise CommandError("Each mapping must include service_id, expected_name, expected_subject, expected_duration_minutes and program_code.")
            pk, code = entry["service_id"], entry["program_code"]
            if type(pk) is not int or not isinstance(code, str) or pk in seen or pk not in services:
                raise CommandError("Service IDs must be unique and belong to this school.")
            seen.add(pk)
            service, program = services[pk], programs.get(code)
            if program is None:
                raise CommandError(f"Unknown or deleted program code: {code}.")
            if (service.name, service.subject, service.duration_minutes) != (
                    entry["expected_name"], entry["expected_subject"], entry["expected_duration_minutes"]):
                raise CommandError(f"Service {pk} changed or belongs to a different dataset. Review the mapping.")
            if service.program_id not in (None, program.pk):
                raise CommandError(f"Service {pk} is already linked to a different program.")
            changed = service.program_id is None
            rows.append({"service_id": pk, "service": service.name, "program_code": code,
                         "program": program.name, "change": changed})
            if changed:
                service.program = program
                changes.append(service)
        if seen != set(services):
            raise CommandError("Mapping must explicitly cover every service in this school; no changes saved.")
        if options["apply"]:
            LessonService.objects.bulk_update(changes, ["program"])
            if options["activate_local"]:
                school.unified_program_catalog = True
                school.save(update_fields=["unified_program_catalog"])
        groups = {}
        for row in rows:
            groups.setdefault(row['program_code'], []).append(row['service_id'])
        self.stdout.write(json.dumps({"school": school.slug, "applied": options["apply"],
            "changed" if options["apply"] else "would_change": len(changes), "mappings": rows,
            "shared_references": {code: sorted(ids) for code, ids in groups.items() if len(ids) > 1},
            "preserved": "Existing services, teacher assignments, schedules, offers and payment references are not rewritten."}, indent=2))
