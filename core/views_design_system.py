"""Ops-only living reference of the Pontora components, rendered by the real templates and CSS."""
from django import forms
from django.shortcuts import render
from django.views.decorators.http import require_GET

from core.design_system.forms import PontoraFormRenderer
from core.views_ops import ops_required


class ExampleForm(forms.Form):
    default_renderer = PontoraFormRenderer

    first_name = forms.CharField(label="Student first name")
    phone = forms.CharField(label="Phone number", required=False, help_text="We text reminders the day before.")
    email = forms.EmailField(label="Email")
    location = forms.ChoiceField(label="Location", choices=[("pasadena", "Pasadena, CA"), ("dallas", "Dallas, TX")])
    notes = forms.CharField(label="Notes", required=False, widget=forms.Textarea,
                            help_text="Only staff can see notes.")
    contact = forms.ChoiceField(label="Preferred communication", widget=forms.RadioSelect,
                                choices=[("email", "Email"), ("text", "Text message")])
    policies = forms.BooleanField(label="I have reviewed the studio policies")
    reminders = forms.BooleanField(label="Email reminders", required=False,
                                   widget=forms.CheckboxInput(attrs={"role": "switch"}))


@require_GET
@ops_required
def gallery(request):
    form = ExampleForm({"first_name": "Julian", "email": "julian@", "location": "pasadena",
                        "contact": "email", "policies": "on", "reminders": "on"})
    form.is_valid()  # show the error state for the invalid email
    return render(request, "ops/design_system.html", {"form": form})
