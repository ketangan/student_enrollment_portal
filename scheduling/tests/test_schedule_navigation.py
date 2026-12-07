import pytest
from django.core.exceptions import ValidationError

from scheduling.school_navigation import navigation_policy
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog

pytestmark = pytest.mark.django_db


def test_schedule_navigation_is_opt_in(school_workspace, catalog):
    s = school_workspace
    route = url(s, 'school_schedule')
    old = s.client.get(route)
    assert b'aria-label="Schedule sections"' not in old.content
    assert b'Teachers &amp; availability' in old.content
    s.policy['schedule_sections'] = True
    page = s.client.get(route)
    assert page.status_code == 200
    assert b'aria-label="Schedule sections"' in page.content
    assert b'class="settings-tabs schedule-sections"' in page.content
    assert b'schedule-sections-label' not in page.content
    assert b'?view=calendar" aria-current="page"' in page.content
    assert b'Teachers &amp; availability' not in page.content
    assert b'aria-disabled="true"' in page.content
    assert b'>Rooms</span>' in page.content
    assert b'>Rooms</a>' not in page.content


@pytest.mark.parametrize('route, kwargs', [
    ('lesson_setup', {}), ('lesson_setup_new', {'kind':'teachers'}),
    ('lesson_setup_edit', {'kind':'teachers'}), ('teacher_delete', {})])
def test_teacher_pages_keep_teachers_selected(school_workspace, catalog, route, kwargs):
    s = school_workspace
    s.policy['schedule_sections'] = True
    if route in ('lesson_setup_edit', 'teacher_delete'):
        kwargs = {**kwargs, 'pk':s.teacher.pk}
    page = s.client.get(url(s, route, **kwargs))
    assert page.status_code == 200
    assert b'?section=teachers" aria-current="page"' in page.content
    assert b'?view=calendar" aria-current="page"' not in page.content


def test_navigation_does_not_grant_edit_access(school_workspace, catalog):
    s = school_workspace
    s.policy['schedule_sections'] = True
    s.member.role = 'viewer'
    s.member.save()
    assert s.client.get(url(s, 'lesson_setup')).status_code == 200
    assert s.client.get(url(s, 'lesson_setup_new', kind='teachers')).status_code == 404
    assert s.client.get(url(s, 'lesson_setup_edit', kind='teachers', pk=s.teacher.pk)).status_code == 404


def test_navigation_configuration_requires_boolean(school_workspace):
    s = school_workspace
    s.policy['schedule_sections'] = 'true'
    with pytest.raises(ValidationError, match='schedule_sections must be true or false'):
        navigation_policy(s.profile.school)
