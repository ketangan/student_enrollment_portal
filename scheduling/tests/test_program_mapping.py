import io
import json

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError

from core.models import School, SchoolProgram
from scheduling.lesson_models import LessonService, LessonTeacher
from scheduling.models import SchedulingProfile

pytestmark = pytest.mark.django_db


@pytest.fixture
def mapping(tmp_path, settings):
    settings.DEBUG = True
    settings.PORTAL_DEPLOYMENT_ENV = "shared"
    school = School.objects.create(slug="catalog-review", is_demo=True)
    profile = SchedulingProfile.objects.create(school=school)
    program = SchoolProgram.objects.create(school=school, name="Piano", code="piano")
    service = LessonService.objects.create(profile=profile, name="Piano trial", subject="Piano", duration_minutes=30)
    teacher = LessonTeacher.objects.create(profile=profile, name="Teacher")
    teacher.services.add(service)
    path = tmp_path / "mapping.json"
    manifest = {"school": school.slug, "services": [{"service_id": service.pk,
        "expected_name": service.name, "expected_subject": service.subject,
        "expected_duration_minutes": 30, "program_code": program.code}]}
    path.write_text(json.dumps(manifest))
    return school, program, service, teacher, path, manifest


def run(path, apply=False):
    output = io.StringIO()
    call_command("map_lesson_programs", mapping=path, apply=apply, stdout=output)
    return json.loads(output.getvalue())


def test_dry_run_then_repeatable_apply_preserves_existing_values(mapping):
    school, program, service, teacher, path, _ = mapping
    assert run(path)["would_change"] == 1
    service.refresh_from_db()
    assert service.program_id is None
    assert run(path, True)["changed"] == 1
    assert run(path, True)["changed"] == 0
    service.refresh_from_db()
    assert service.program == program
    assert (service.name, service.subject, service.duration_minutes) == ("Piano trial", "Piano", 30)
    assert list(teacher.services.values_list("pk", flat=True)) == [service.pk]
    assert not service.profile.enabled


@pytest.mark.parametrize("change", ["missing", "duplicate", "stale", "foreign", "unknown_program", "conflict"])
def test_invalid_mapping_writes_nothing(mapping, change):
    school, program, service, teacher, path, manifest = mapping
    entry = manifest["services"][0]
    if change == "missing":
        manifest["services"] = []
    elif change == "duplicate":
        manifest["services"].append(dict(entry))
    elif change == "stale":
        entry["expected_duration_minutes"] = 60
    elif change == "foreign":
        entry["service_id"] += 1000
    elif change == "unknown_program":
        entry["program_code"] = "missing"
    else:
        other = SchoolProgram.objects.create(school=school, name="Other", code="other")
        service.program = other
        service.save(update_fields=["program"])
    before = service.program_id
    path.write_text(json.dumps(manifest))
    with pytest.raises(CommandError):
        run(path, True)
    service.refresh_from_db()
    assert service.program_id == before


def test_production_and_non_demo_schools_are_rejected(mapping, settings):
    school, _, service, _, path, _ = mapping
    settings.PORTAL_DEPLOYMENT_ENV = "production"
    with pytest.raises(CommandError):
        run(path, True)
    settings.PORTAL_DEPLOYMENT_ENV = "shared"
    school.is_demo = False
    school.save(update_fields=["is_demo"])
    with pytest.raises(CommandError):
        run(path, True)
    service.refresh_from_db()
    assert service.program_id is None


def test_model_rejects_cross_school_program(mapping):
    _, _, service, _, _, _ = mapping
    foreign = School.objects.create(slug="foreign-catalog")
    service.program = SchoolProgram.objects.create(school=foreign, name="Piano", code="piano")
    with pytest.raises(ValidationError, match="Choose a program in this school"):
        service.clean()


def test_explicit_many_to_one_mapping_preserves_compatibility_records(mapping):
    school, program, service, teacher, path, manifest = mapping
    other = LessonService.objects.create(profile=service.profile, name="Piano regular", subject="Piano", duration_minutes=60)
    manifest['services'].append(dict(service_id=other.pk, expected_name=other.name,
        expected_subject=other.subject, expected_duration_minutes=60, program_code=program.code))
    path.write_text(json.dumps(manifest))
    teacher.services.add(other)
    before = list(teacher.services.values_list('pk', flat=True))
    report = run(path)
    assert report['would_change'] == 2
    assert report['shared_references'] == {program.code: [service.pk, other.pk]}
    assert not LessonService.objects.filter(profile=service.profile, program__isnull=False).exists()
    assert run(path, True)['changed'] == 2
    assert run(path, True)['changed'] == 0
    assert list(teacher.services.values_list('pk', flat=True)) == before
    assert list(LessonService.objects.filter(profile=service.profile).order_by('pk').values_list(
        'duration_minutes', 'program_id')) == [(30, program.pk), (60, program.pk)]


def test_activation_requires_explicit_local_apply(mapping, settings):
    school, _, _, _, path, _ = mapping
    with pytest.raises(CommandError):
        call_command('map_lesson_programs', mapping=path, activate_local=True)
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    with pytest.raises(CommandError):
        call_command('map_lesson_programs', mapping=path, apply=True, activate_local=True)
    settings.PORTAL_DEPLOYMENT_ENV = 'shared'
    call_command('map_lesson_programs', mapping=path, apply=True, activate_local=True, stdout=io.StringIO())
    school.refresh_from_db()
    assert school.unified_program_catalog
