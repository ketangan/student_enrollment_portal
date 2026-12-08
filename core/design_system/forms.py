"""Opt-in form rendering with Pontora FormField markup.

A form uses it with ``default_renderer = PontoraFormRenderer``; every other form
keeps Django's default rendering, so adopting it is a per-form, visible change.
Pontora's widget templates live in a private folder only this renderer reads.
"""
from pathlib import Path

import django.forms
from django.conf import settings
from django.forms.renderers import DjangoTemplates
from django.utils.functional import cached_property


class PontoraFormRenderer(DjangoTemplates):
    form_template_name = "ui/forms/form.html"
    field_template_name = "ui/forms/field.html"

    @cached_property
    def engine(self):
        return self.backend({
            "APP_DIRS": True,
            "DIRS": [Path(__file__).with_name("form_templates"),
                     Path(django.forms.__file__).parent / "templates",
                     Path(settings.BASE_DIR) / "templates"],
            "NAME": "pontora-forms",
            "OPTIONS": {},
        })
