from types import SimpleNamespace

import pytest
from django.urls import reverse

from scheduling.lesson_models import LessonOccurrence
from scheduling.lessons import current_occurrences
from scheduling.tests.test_lessons import book, music
from scheduling.tests.test_lesson_changes import change_data, move

pytestmark = pytest.mark.django_db


def test_repeated_moves_resolve_current_rows_in_batches_and_preserve_history(music, django_assert_num_queries):
    m = music
    series = book(m)
    originals = list(series.occurrences.all())
    first = move(m, originals[0]).occurrences.get()
    latest = move(m, first, change_data(first, first_date='2030-01-09', start_time='12:00')).occurrences.get()
    other = move(m, originals[1], change_data(originals[1], first_date='2030-01-16')).occurrences.get()
    with django_assert_num_queries(3):
        rows = current_occurrences(series)
        assert {row.pk for row in rows} == {latest.pk, other.pk, originals[2].pk}
        assert all(row.series.snapshot['timezone'] for row in rows)
        assert all(not hasattr(row, 'issued_credit') for row in rows)
    originals[0].refresh_from_db()
    assert originals[0].state == 'rescheduled' and originals[0].replacement_id == first.pk
    latest.state = 'canceled'
    latest.save(update_fields=['state'])
    assert next(row for row in current_occurrences(series) if row.pk == latest.pk).state == 'canceled'


def test_simplified_detail_refresh_shows_new_time_and_actions_but_legacy_keeps_history(music, client, monkeypatch):
    m = music
    series = book(m)
    original = series.occurrences.first()
    new = move(m, original).occurrences.get()
    client.force_login(m['user'])
    url = reverse('scheduling:lesson_series', kwargs={'school_slug':m['slug'], 'public_id':series.public_id})
    monkeypatch.setattr('scheduling.school_navigation.load_school_config', lambda slug: SimpleNamespace(raw={
        'scheduling': {'navigation': {'layout':'school', 'simplified':True, 'features':['lessons']}}}))
    page = client.get(url)
    assert page.status_code == 200
    assert {row.pk for row in page.context['items']} == {new.pk, *series.occurrences.exclude(pk=original.pk).values_list('pk', flat=True)}
    assert b'View new time' not in page.content
    for name in ('lesson_change', 'lesson_cancel'):
        assert reverse('scheduling:'+name, kwargs={'school_slug':m['slug'], 'pk':new.pk}).encode() in page.content
        assert reverse('scheduling:'+name, kwargs={'school_slug':m['slug'], 'pk':original.pk}).encode() not in page.content
    monkeypatch.setattr('scheduling.school_navigation.load_school_config', lambda slug: None)
    legacy = client.get(url)
    assert original.pk in {row.pk for row in legacy.context['items']}
    assert b'Moved to' in legacy.content


def test_current_rows_never_follow_foreign_school_replacement(music):
    from core.models import School
    from scheduling.models import SchedulingProfile
    m = music
    series = book(m)
    original = series.occurrences.first()
    other = move(m, original).occurrences.get()
    profile = SchedulingProfile.objects.create(school=School.objects.create(slug='foreign-schedule'))
    other.series.profile = profile
    other.series.save(update_fields=['profile'])
    assert original.pk in {row.pk for row in current_occurrences(series)}
    assert LessonOccurrence.objects.filter(pk=original.pk, replacement=other).exists()
