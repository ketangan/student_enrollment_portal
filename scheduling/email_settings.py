"""Bookings access to the school email configuration shared with Enrollment."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.urls import reverse

from core.admin.audit import log_admin_audit
from core.models import School, SchoolEmailTemplate
from core.forms_email import SchoolEmailSettingsForm, EmailBrandForm, clear_delivery
from core.services.email_settings import update_branding, send_template_test as shared_send_test
from core.services.portal_environment import scope_schools
from core.services.email_content import BOOKING_TOKENS, TOKENS, TOKEN, validate_body
from .access import require_access
from .models import SchedulingProfile
from .views import _context
from . import booking_email_templates as booking_templates

BOOKING_EDITOR_TOKENS = tuple(({'school_name': 'business_name', 'full_name': 'customer_name'}.get(key, key), label)
    for key, label in BOOKING_TOKENS) + booking_templates.DETAIL_TOKENS


BookingBrandForm = EmailBrandForm


def uses_template_workspace(profile):
    return profile.school.features.enable_email_branding or SchoolEmailTemplate.objects.filter(
        school=profile.school, purpose='bookings').exclude(booking_event='').exists()


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def settings(request, school_slug):
    profile, role = require_access(request.user, school_slug, "setup.edit", capability="workshops")
    get_object_or_404(scope_schools(SchedulingProfile.objects.all(), request, "school__"), pk=profile.pk)
    school = profile.school
    form = SchoolEmailSettingsForm(instance=school)
    brand_form = BookingBrandForm(instance=school)
    tab = request.GET.get("tab", "templates")
    if request.method == "POST":
        action = request.POST.get("action")
        if action == 'test_delivery':
            from core.services.email_settings import test_delivery
            return test_delivery(request, school)
        if action in {'save_brand_mode', 'save_brand', 'preview_brand'}:
            result = update_branding(request, school)
            if result is not None:
                if action == 'save_brand_mode' and result.status_code == 200 and request.POST.get('branded_booking_email') == 'true':
                    booking_templates.seed_defaults(profile)
                return result
            messages.success(request, 'Email branding saved.')
            return redirect(request.path + '?tab=branding')
        if action not in {'save', 'clear'}:
            return HttpResponseBadRequest('Choose a valid email settings action.')
        if action in {"save", "clear"}:
            tab = "delivery"
            with transaction.atomic():
                school = School.objects.select_for_update().get(pk=school.pk)
                require_access(request.user, school_slug, "setup.edit", capability="workshops")
                if action == "clear":
                    clear_delivery(school)
                else:
                    form = SchoolEmailSettingsForm(request.POST, instance=school)
                    if form.is_valid():
                        school = form.save(commit=False)
                if action == "clear" or not form.errors:
                    school.save(update_fields=SchoolEmailSettingsForm.Meta.fields)
                    log_admin_audit(request=request, action="action", obj=school, changes={},
                        extra={"name": "clear_smtp" if action == "clear" else "update_smtp"})
                    messages.success(request, "Email settings saved." if action == "save" else "Default email service restored.")
                    return redirect(request.path + "?tab=delivery")
    context = _context(request, profile, role, "email_settings")
    context["dashboard_location_form"] = None
    if tab == 'branding' and not school.features.enable_email_branding:
        raise Http404
    context.update(school=school, can_manage_branding=True, email_form=form, delivery_test_url=request.path,
                   custom_delivery=bool(profile.school.smtp_host),
                   email_settings_url=request.path, email_tab_prefix='?tab=', email_scope_label='Booking and template emails',
                   brand_form=brand_form, email_tab=tab,
                   brand_preview=booking_templates.brand_preview(profile),
                   email_templates=SchoolEmailTemplate.objects.filter(school=profile.school, purpose="bookings").order_by("name", "pk"))
    if tab == 'templates' and uses_template_workspace(profile):
        template_context(context, profile, request.GET.get('template'))
    return render(request, "scheduling/email_settings.html", context, status=400 if form.errors or brand_form.errors else 200)


class BookingTemplateForm(forms.ModelForm):
    booking_links = forms.MultipleChoiceField(label='Email links', required=False,
        choices=booking_templates.LINK_CHOICES, widget=forms.CheckboxSelectMultiple)
    subject = forms.CharField(max_length=200)
    body = forms.CharField(label="Message", max_length=20000, widget=forms.Textarea(attrs={"rows": 10}))

    class Meta:
        model = SchoolEmailTemplate
        fields = ("name", "booking_kind", "booking_link", "subject", "heading", "body", "booking_links")
        labels = {"booking_kind": "Available for", "booking_link": "Included button"}

    def __init__(self, *args, **kwargs):
        branded = kwargs.pop("branded", False)
        preview = kwargs.pop('preview', False)
        super().__init__(*args, **kwargs)
        self.branded = branded
        if branded:
            self.initial['body'] = booking_templates.editable_body(self.instance)
            self.initial['booking_links'] = booking_templates.selected_links(self.instance)
            for name in ('subject', 'heading', 'body'):
                self.initial[name] = (self.initial.get(name) or '').replace('{{school_name}}', '{{business_name}}').replace('{{full_name}}', '{{customer_name}}')
        if not branded:
            self.fields.pop("heading")
            self.fields.pop('booking_links')
        if self.instance.booking_event:
            self.fields["booking_kind"].disabled = self.fields["booking_link"].disabled = True
        if preview:
            for field in ('name', 'subject', 'body'):
                self.fields[field].required = False
        self.fields["booking_link"].required = False
        self.fields["booking_link"].choices = [("none", "None"), ("payment", "Payment"),
            ("guests", "Guest details / participant selections"), ("guide", "Design guide (PDF)")]

    def clean_booking_link(self):
        return self.cleaned_data["booking_link"] or "none"

    def clean_body(self):
        if not self.fields['body'].required and not self.cleaned_data['body'].strip():
            return ''
        return validate_body(self.cleaned_data["body"])

    def clean(self):
        data = super().clean()
        for field in ("subject", "heading", "body"):
            if any(token not in (*TOKENS, 'customer_name', 'business_name', *(key for key, _ in booking_templates.DETAIL_TOKENS)) for token in TOKEN.findall(data.get(field, ""))):
                self.add_error(field, "Choose a supported field from Insert details.")
        if "\r" in data.get("subject", "") or "\n" in data.get("subject", ""):
            self.add_error("subject", "Enter a single-line subject.")
        return data

    def _post_clean(self):
        if self.branded:
            self.instance.booking_details_in_body = True
        super()._post_clean()


def template_context(context, profile, selected=None, form=None):
    templates = SchoolEmailTemplate.objects.filter(school=profile.school, purpose='bookings').order_by('name', 'pk')
    if form is not None:
        template = form.instance
    elif selected == 'new':
        template = SchoolEmailTemplate(school=profile.school, purpose='bookings')
    elif selected:
        if not str(selected).isdigit():
            raise Http404
        template = get_object_or_404(SchoolEmailTemplate, pk=selected, school=profile.school, purpose='bookings')
    else:
        template = templates.first()
    context.update(email_tab='templates', email_templates=templates, template_workspace=True)
    groups = [('Customer', {'customer_name', 'first_name', 'email'}),
        ('Booking', {'program', 'package_name', 'participant_count', 'status'}),
        ('When & where', {'booking_date', 'booking_time', 'starts_at', 'ends_at', 'location', 'room'}),
        ('Business', {'business_name'})]
    context['template_token_groups'] = [(label, [(key, title) for key, title in BOOKING_EDITOR_TOKENS if key in keys])
        for label, keys in groups]
    if template is not None:
        context.update(template_form=form or BookingTemplateForm(instance=template, branded=True),
            selected_template=template, template_tokens=BOOKING_EDITOR_TOKENS,
            template_preview=booking_templates.preview(profile, template),
            template_action=reverse('scheduling:email_template_edit', kwargs={'school_slug': profile.school.slug, 'pk': template.pk})
                if template.pk else reverse('scheduling:email_template_new', kwargs={'school_slug': profile.school.slug}))


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def template_edit(request, school_slug, pk=None):
    profile, role = require_access(request.user, school_slug, "setup.edit", capability="workshops")
    get_object_or_404(scope_schools(SchedulingProfile.objects.all(), request, "school__"), pk=profile.pk)
    template = get_object_or_404(SchoolEmailTemplate, pk=pk, school=profile.school, purpose="bookings") if pk else SchoolEmailTemplate(school=profile.school, purpose="bookings")
    event = request.GET.get('event') if not pk else None
    if event:
        if event not in booking_templates.DEFAULTS:
            raise Http404
        template = SchoolEmailTemplate.objects.filter(school=profile.school, purpose='bookings', booking_event=event).first() or booking_templates.default_template(profile.school, event)
    workspace = uses_template_workspace(profile) or bool(template.booking_event)
    action = request.POST.get("action", "save")
    if request.method == 'POST' and template.booking_event and not template.is_active:
        if len(request.POST.getlist('action')) != 1:
            return HttpResponseBadRequest("Choose a template action.")
    if request.method == 'POST' and action == 'delete':
        if not pk or template.booking_event or request.POST.get('confirm_delete') != 'yes':
            return HttpResponseBadRequest('Only saved messages can be deleted. Confirm the deletion first.')
        with transaction.atomic():
            SchedulingProfile.objects.select_for_update().get(pk=profile.pk)
            template = get_object_or_404(SchoolEmailTemplate.objects.select_for_update(), pk=pk, school=profile.school, purpose='bookings', booking_event='')
            log_admin_audit(request=request, action='delete', obj=template, changes={}, extra={'name': 'email_template_deleted'})
            template.delete()
        messages.success(request, 'Saved message deleted.')
        return redirect(reverse('scheduling:guest_communication', args=[school_slug]) + '?notification_tab=saved')
    if request.method == "POST" and action not in {"save", "preview", "send_test"}:
        return HttpResponseBadRequest("Choose a valid template action.")
    form = BookingTemplateForm(request.POST if request.method == "POST" else None, instance=template,
        branded=workspace, preview=action == 'preview')
    if request.method == 'POST' and action == 'send_test':
        return send_template_test(request, profile, form)
    if request.method == "POST" and action == "preview":
        if not workspace:
            return HttpResponseBadRequest("Enable booking email branding before previewing.")
        if not form.is_valid():
            return JsonResponse({"errors": form.errors}, status=400)
        return JsonResponse(booking_templates.preview(profile, form.instance))
    if request.method == "POST" and form.is_valid():
        # Activate wording only. Delivery preferences and captured messages are independent.
        existing = bool(template.pk)
        changes = {}
        if template.booking_event and not template.is_active:
            template.is_active = True
            changes['is_active'] = {'from': False, 'to': True}
        form.save()
        log_admin_audit(request=request, action="change" if existing else "add", obj=template, changes=changes,
            extra={"name": "email_template_updated" if existing else "email_template_created", "template_name": template.name})
        messages.success(request, "Email template saved.")
        path = reverse('scheduling:email_settings', kwargs={'school_slug': school_slug})
        return redirect(path + f'?tab=templates&template={template.pk}' if workspace else path)
    context = _context(request, profile, role, "email_settings")
    context.update(template_form=form, dashboard_location_form=None, template_tokens=BOOKING_EDITOR_TOKENS if workspace else BOOKING_TOKENS,
        school=profile.school, can_manage_branding=True, email_settings_url=reverse('scheduling:email_settings', kwargs={'school_slug': school_slug}),
        email_tab_prefix=reverse('scheduling:email_settings', kwargs={'school_slug': school_slug}) + '?tab=',
        email_scope_label='Booking and template emails',
        automatic_template=bool(template.booking_event), template_event=template.get_booking_event_display(),
        template_preview=booking_templates.preview(profile, template),
        template_heading="Edit email template" if pk else "Add email template")
    if workspace:
        template_context(context, profile, form=form)
        if event and not template.pk:
            context['template_action'] += '?event=' + event
        return render(request, 'scheduling/email_settings.html', context, status=400 if form.errors else 200)
    return render(request, "scheduling/email_template_form.html", context, status=400 if form.errors else 200)


def send_template_test(request, profile, form):
    return shared_send_test(request, profile.school, form,
        lambda template: booking_templates.preview(profile, template), audit_object=profile)
