from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml
from django import forms
from django.conf import settings

from core.services.config_loader import load_school_config
from scheduling import terminology


@pytest.mark.parametrize('path', sorted((Path(settings.BASE_DIR) / 'configs/schools').glob('*.yaml')),
                         ids=lambda path: path.stem)
def test_all_school_configs_match_safe_python_parser(path):
    with path.open(encoding='utf-8') as source:
        expected = yaml.safe_load(source) or {}
    assert load_school_config(path.stem).raw == expected


def test_config_is_fresh_and_unsafe_objects_are_rejected(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    root = tmp_path / 'configs/schools'
    root.mkdir(parents=True)
    path = root / 'example.yaml'
    path.write_text('school: {slug: example}\nvalue: first\n')
    first = load_school_config('example')
    first.raw['value'] = 'changed in caller'
    assert load_school_config('example').raw['value'] == 'first'
    path.write_text('school: {slug: example}\nvalue: second\n')
    assert load_school_config('example').raw['value'] == 'second'
    path.write_text('!!python/object/apply:builtins.str [unsafe]')
    with pytest.raises(yaml.constructor.ConstructorError):
        load_school_config('example')


def test_safe_python_fallback(tmp_path, settings, monkeypatch):
    settings.BASE_DIR = tmp_path
    root = tmp_path / 'configs/schools'
    root.mkdir(parents=True)
    (root / 'fallback.yaml').write_text('value: true')
    monkeypatch.delattr(yaml, 'CSafeLoader', raising=False)
    assert load_school_config('fallback').raw == {'value': True}


def test_teacher_field_loads_terminology_once(monkeypatch):
    lookup = Mock(return_value={'singular': 'Instructor', 'singular_lower': 'instructor',
                               'plural_lower': 'instructors'})
    monkeypatch.setattr(terminology, 'staff_terms', lookup)
    form = forms.Form()
    form.fields['teacher'] = forms.CharField()
    school = object()
    terminology.label_teacher_field(form, school)
    lookup.assert_called_once_with(school)
    assert form.fields['teacher'].label == 'Instructor'
    assert form.fields['teacher'].widget.attrs['data-staff-plural'] == 'instructors'
