from types import SimpleNamespace
from pathlib import Path

import pytest
from django.core.exceptions import ValidationError

from scheduling.terminology import staff_terms
from scheduling.tests.test_lessons import music
from scheduling.tests.test_school_workspace import school_workspace, url
from scheduling.tests.test_unified_program_catalog import catalog


def test_scheduling_templates_compile():
    from django.template.loader import get_template
    for path in Path('templates/scheduling').rglob('*.html'):
        get_template(str(path.relative_to('templates')))


def test_legacy_and_configured_terms_are_isolated(monkeypatch):
    config = SimpleNamespace(raw={"scheduling": {"terminology": {
        "instructor": "Coach", "instructors": "Coaches"}}})
    monkeypatch.setattr("scheduling.terminology.load_school_config",
                        lambda slug: config if slug == "custom" else None)
    assert staff_terms(SimpleNamespace(slug="custom"))["plural"] == "Coaches"
    assert staff_terms(SimpleNamespace(slug="legacy"))["plural"] == "Teachers"
    from scheduling.terminology import staff_message
    assert staff_message(SimpleNamespace(slug='custom'), 'Teacher and teachers') == 'Coach and coaches'
    assert staff_message(SimpleNamespace(slug='legacy'), 'Teacher and teachers') == 'Teacher and teachers'


@pytest.mark.parametrize("value", [None, [], {"instructor": "Coach"},
    {"unknown": "Coach"}, {"instructor": "", "instructors": "Coaches"},
    {"instructor": "<b>Coach</b>", "instructors": "Coaches"},
    {"instructor": "Coach\n", "instructors": "Coaches"},
    {"instructor": 4, "instructors": "Coaches"}])
def test_invalid_terminology_rejected(monkeypatch, value):
    monkeypatch.setattr("scheduling.terminology.load_school_config", lambda _: SimpleNamespace(
        raw={"scheduling": {"terminology": value}}))
    with pytest.raises(ValidationError):
        staff_terms(SimpleNamespace(slug="custom"))


@pytest.mark.django_db
def test_shared_pages_use_configured_terms(school_workspace, catalog, monkeypatch):
    s = school_workspace
    s.policy["schedule_sections"] = True
    s.config.raw["scheduling"]["terminology"] = {"instructor": "Instructor", "instructors": "Instructors"}
    monkeypatch.setattr("scheduling.terminology.load_school_config", lambda _: s.config)
    for route, kwargs in [("school_schedule", {}), ("lesson_setup", {}),
            ("lesson_setup_new", {"kind": "teachers"}),
            ("lesson_setup_edit", {"kind": "teachers", "pk": s.teacher.pk}),
            ("teacher_delete", {"pk": s.teacher.pk})]:
        page = s.client.get(url(s, route, **kwargs))
        assert page.status_code == 200
        assert b">Instructors</a>" in page.content
        assert b">Teachers</a>" not in page.content
    from scheduling.lesson_forms import SeriesForm
    from scheduling.views_appointments import _public_trial_context
    assert SeriesForm(profile=s.profile).fields["teacher"].label == "Instructor"
    assert _public_trial_context(s.profile)["staff_terms"]["singular"] == "Instructor"
