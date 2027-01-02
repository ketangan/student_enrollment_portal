"""Local staff forms. History references are choices, never charging credentials."""
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4, uuid5

from django import forms
from django.db import transaction
from django.utils import timezone

from core.design_system.forms import PontoraFormRenderer
from . import recurring, requests
from .models import BillAssociation, RecurringAgreement
from .views import CancelForm, _submit


@dataclass(frozen=True)
class Reference:
    key: UUID
    name: str
    context: str = ""

    def label(self):
        return f"{self.name} ({self.context})" if self.context else self.name


def references(school):
    """Expose only explicitly linked snapshots, not every bill or matching email."""
    students, payers, services = {}, {}, {}
    for link in requests._links(school, BillAssociation.Kind.STUDENT).select_related("bill").order_by("-pk"):
        students.setdefault(link.group_key, Reference(link.group_key, link.bill.student_name, link.bill.payer_name))
    for link in requests._links(school, BillAssociation.Kind.PAYER).select_related("bill").order_by("-pk"):
        payers.setdefault(link.group_key, Reference(link.group_key, link.bill.payer_name, link.bill.payer_email))
    for item in RecurringAgreement.objects.filter(school=school).exclude(
            ended_at__isnull=False, authorization__isnull=True).order_by("-pk"):
        students.setdefault(item.member_key, Reference(item.member_key, item.student_name, item.payer_name))
        services.setdefault(item.service_key, Reference(item.service_key, item.description))
        if item.billing_payer_key:
            payers.setdefault(item.billing_payer_key, Reference(item.billing_payer_key, item.payer_name, item.payer_email))
    return {"student": students, "payer": payers, "service": services}


class AgreementForm(forms.Form):
    default_renderer = PontoraFormRenderer
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
    student = forms.ChoiceField()
    student_name = forms.CharField(required=False, max_length=100)
    payer = forms.ChoiceField()
    payer_name = forms.CharField(required=False, max_length=100)
    payer_email = forms.EmailField(required=False, max_length=254)
    service = forms.ChoiceField()
    description = forms.CharField(label="Service name", required=False, max_length=200)
    amount = forms.DecimalField(label="Monthly amount, USD", min_value=Decimal("0.50"), max_digits=8, decimal_places=2)

    def __init__(self, data, school):
        super().__init__(data)
        self.refs = references(school)
        for field, items in self.refs.items():
            choices = [(str(key), item.label()) for key, item in items.items()]
            self.fields[field].choices = [("", "Select " + field), *choices, ("new", "New " + field)]
            if not choices:
                self.initial[field] = "new"

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        new = {field for field in self.refs if data[field] == "new"}
        for field, key, name in (("student", "member_key", "student_name"),
                                 ("payer", "billing_payer_key", "payer_name"),
                                 ("service", "service_key", "description")):
            value = data.pop(field)
            if value == "new":
                # Derive stable, distinct references for retries of this form, never from contact data.
                data[key] = uuid5(data["key"], field)
                for part in ([name, "payer_email"] if field == "payer" else [name]):
                    if not data[part]:
                        self.add_error(part, "This field is required.")
            else:
                item = self.refs[field][UUID(value)]
                data[key], data[name] = item.key, item.name
                if field == "payer":
                    data["payer_email"] = item.context
        if not self.errors:
            for field, name, key in (("student", "student_name", "member_key"),
                                      ("service", "description", "service_key")):
                if field not in new:
                    continue
                # Never silently merge names. Require a distinguishable label or explicit selection.
                label = " ".join(data[name].split()).casefold()
                if any(ref.key != data[key] and " ".join(ref.name.split()).casefold() == label
                       for ref in self.refs[field].values()):
                    self.add_error(name, f"Select the existing {field} or enter a distinct name.")
        return data


@transaction.atomic
def create_offer(actor, school, post):
    # Serialize with association edits before resolving any submitted references.
    school = requests._school(actor, school)
    form = AgreementForm(post, school)
    # Today's test adapter requires a same-day provider anchor. Never promise
    # collection on that date or shift a prior offer's agreed terms on retry.
    if not form.is_valid():
        return form, None
    prior = RecurringAgreement.objects.filter(school=school, public_id=form.cleaned_data["key"]).first()
    anchor = prior.first_charge if prior else timezone.now().date()
    return form, _submit(form, recurring.offer, actor, school, first_charge=anchor)


class StopForm(CancelForm):
    expected_status = forms.ChoiceField(choices=[("active", "Active"), ("pending", "Pending")], widget=forms.HiddenInput)
    mode = forms.ChoiceField(label="When", widget=forms.RadioSelect, initial="period_end",
                             choices=[("period_end", "At the end of the billing period"),
                                      ("immediate", "Immediately after provider confirmation")])
    field_order = ["mode", "reason"]

    def __init__(self, data, agreement):
        super().__init__(data, initial={"expected_status": agreement.status})
        if agreement.status != "active":
            del self.fields["mode"]


class InvoiceRefundForm(CancelForm):
    key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
    expected_net_cents = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    amount = forms.DecimalField(label="Amount, USD", min_value=Decimal("0.01"), max_digits=8, decimal_places=2)
    field_order = ["amount", "reason"]
