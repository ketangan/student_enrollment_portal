"""Migrated regular/trial references share choices without rewriting history."""
import io
import json

import pytest
from django.core.management import call_command

from scheduling import lessons, session_editor, session_trial_catalog
from scheduling.lesson_models import LessonService
from scheduling.lesson_forms import SeriesForm
from scheduling.program_catalog import adapter, choices, teacher_offers
from scheduling.tests.test_lessons import music, book
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog
from scheduling.tests.test_session_editor import editor, data
from scheduling.tests.test_group_session_editor import group, values

pytestmark = pytest.mark.django_db


@pytest.fixture
def shared(editor):
    s = editor
    alias = LessonService.objects.create(profile=s.profile, program=s.service.program,
        name='Old piano trial', subject='Piano', duration_minutes=30)
    s.teacher.services.set([alias])
    return s, alias


def test_one_choice_and_program_eligibility_without_rewriting_assignments(shared):
    s, alias = shared
    assert list(choices(s.profile)) == [s.service]
    assert adapter(s.profile, alias.program) == s.service
    assert teacher_offers(s.teacher, s.service)
    assert list(s.teacher.services.all()) == [alias]
    form = SeriesForm(profile=s.profile)
    assert list(form.fields['service'].queryset) == [s.service]
    assert f'data-services="{s.service.pk} {alias.pk}"' in str(form['teacher'])
    s.profile.school.unified_program_catalog = False
    assert not teacher_offers(s.teacher, s.service)
    assert set(choices(s.profile)) == {s.service, alias}


def test_teacher_choice_metadata_does_not_query_per_instructor(shared, django_assert_num_queries):
    from scheduling.lesson_models import LessonTeacher
    s, alias = shared
    for index in range(6):
        teacher = LessonTeacher.objects.create(profile=s.profile, name=f'Instructor {index}')
        teacher.services.add(alias)
    form = SeriesForm(profile=s.profile)
    # Teachers, prefetched assignments, and one cached program-reference lookup.
    with django_assert_num_queries(3):
        html = str(form['teacher'])
    assert html.count(f'data-services="{s.service.pk} {alias.pk}"') == 7


@pytest.mark.parametrize('kind', ['trial', 'private'])
def test_new_and_existing_sessions_keep_shared_eligibility_and_history(shared, kind):
    s, alias = shared
    series = session_editor.save(s.user, s.slug, kind, data(s, kind))
    # Simulate an existing series using the other explicitly mapped reference.
    series.service = alias
    series.save(update_fields=['service'])
    item = series.occurrences.get()
    original = dict(series.snapshot)
    response = s.client.get(url(s, 'session_editor_edit', session_format=kind, pk=item.pk))
    assert response.status_code == 200
    form = response.context['form']
    assert list(form.fields['service'].queryset) == [alias]
    assert s.teacher in form.fields['teacher'].queryset
    if kind == 'trial':
        assert [c.series.pk for c in session_trial_catalog.choices(s.profile)] == [series.pk]
    series.refresh_from_db()
    assert series.snapshot == original and series.service_id == alias.pk


def test_teacher_edit_keeps_existing_alias_assignments(shared):
    s, alias = shared
    initial = lessons.setup_form(s.profile, 'teachers', pk=s.teacher.pk)
    form = lessons.setup_form(s.profile, 'teachers', pk=s.teacher.pk, data={
        'name': s.teacher.name, 'programs': [alias.program_id],
        'formats': ['private', 'trial'], 'buffer_minutes': 0, 'travel_minutes': 0,
        'is_active': 'on', 'edit_revision': initial['edit_revision'].value()})
    assert form.is_valid(), form.errors
    form.save()
    assert set(s.teacher.services.values_list('pk', flat=True)) == {alias.pk}
    assert lessons.setup_form(s.profile, 'teachers', pk=s.teacher.pk).initial['programs'] == [alias.program_id]


def test_adapter_reuses_retired_reference_without_reactivating_it(shared):
    s, alias = shared
    s.service.name = f'program:{s.service.program_id}'
    s.service.is_active = False
    s.service.save(update_fields=['name', 'is_active'])
    alias.is_active = False
    alias.save(update_fields=['is_active'])
    count = LessonService.objects.count()
    assert adapter(s.profile, s.service.program).pk == s.service.pk
    s.service.refresh_from_db()
    assert not s.service.is_active
    assert LessonService.objects.count() == count
    assert not choices(s.profile).exists()


def test_group_editor_uses_one_program_and_preserves_existing_reference(group):
    from scheduling import group_session_editor as groups
    from scheduling.models import Session
    s = group
    alias = LessonService.objects.create(profile=s.profile, program=s.service.program,
        name='Old group piano', subject='Piano', duration_minutes=60)
    s.teacher.services.set([alias])
    groups.save(s.user, s.slug, values(s))
    item = Session.objects.get()
    item.lesson_service = alias
    item.save(update_fields=['lesson_service'])
    response = s.client.get(url(s, 'session_editor_edit', session_format='group', pk=item.pk))
    assert response.status_code == 200
    form = response.context['form']
    assert list(form.fields['service'].queryset) == [alias]
    assert s.teacher in form.fields['teacher'].queryset
    assert groups.save(s.user, s.slug, values(s, item), item.pk)[0]['saved']
    item.refresh_from_db()
    assert item.lesson_service_id == alias.pk


def test_scheduling_toggle_preserves_mapped_sessions_and_editor_access(shared):
    s, alias = shared
    series = session_editor.save(s.user, s.slug, 'trial', data(s))
    original = dict(series.snapshot)
    endpoint = url(s, 'session_editor_new', session_format='trial')
    for enabled in (True, False, True, False, True):
        s.profile.enabled = enabled
        s.profile.save(update_fields=['enabled'])
        assert s.client.get(endpoint).status_code == (200 if enabled else 404)
        assert s.client.get(url(s, 'lesson_setup'), {'section': 'teachers'}).status_code == (200 if enabled else 404)
        series.refresh_from_db()
        assert series.snapshot == original and series.occurrences.count() == 1
        assert list(s.teacher.services.all()) == [alias]


def test_public_trials_group_aliases_and_respect_program_deactivation(shared):
    s, alias = shared
    first = session_editor.save(s.user, s.slug, 'trial', data(s))
    second = session_editor.save(s.user, s.slug, 'trial', data(s, start_time='12:00'))
    second.service = alias
    second.save(update_fields=['service'])
    grouped = session_trial_catalog.group_choices(session_trial_catalog.choices(s.profile))
    assert len(grouped) == 1 and set(grouped[0].series_ids) == {first.pk, second.pk}
    program = alias.program
    program.is_active = False
    program.save(update_fields=['is_active'])
    assert not choices(s.profile).exists()
    assert session_trial_catalog.choices(s.profile) == []
    assert first.occurrences.count() == second.occurrences.count() == 1


def test_mapping_preserves_existing_series_snapshot_and_references(music, catalog, tmp_path, settings):
    settings.DEBUG = True
    settings.PORTAL_DEPLOYMENT_ENV = 'shared'
    m = music
    series = book(m)
    snapshot = dict(series.snapshot)
    before = list(series.occurrences.values_list('pk', 'starts_at', 'ends_at', 'state'))
    alias = LessonService.objects.create(profile=m['profile'], name='Piano trial', subject='Piano', duration_minutes=30)
    m['teacher'].services.add(alias)
    rows = [dict(service_id=v.pk, expected_name=v.name, expected_subject=v.subject,
        expected_duration_minutes=v.duration_minutes, program_code=catalog.code) for v in (m['service'], alias)]
    path = tmp_path / 'mapping.json'
    path.write_text(json.dumps(dict(school=catalog.school.slug, services=rows)))
    catalog.school.is_demo = True
    catalog.school.save(update_fields=['is_demo'])
    for apply in (False, True, True):
        call_command('map_lesson_programs', mapping=path, apply=apply, stdout=io.StringIO())
        series.refresh_from_db()
        assert series.snapshot == snapshot and series.service_id == m['service'].pk
        assert list(series.occurrences.values_list('pk', 'starts_at', 'ends_at', 'state')) == before
    alias.refresh_from_db()
    assert alias.program_id == catalog.pk
