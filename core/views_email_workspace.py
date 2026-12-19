"""Enrollment adapter for the shared email settings/editor workspace."""
from django import forms
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.admin.audit import log_admin_audit
from core.forms_email import EmailBrandForm, SchoolEmailSettingsForm
from core.models import SchoolCustomToken, SchoolEmailTemplate
from core.services.email_branding import brand_preview
from core.services.email_content import ENROLLMENT_TOKENS, render_tokens, unresolved_fields, validate_body
from core.services.email_settings import notification_groups, update_branding, send_template_test
from core.services.school_permissions import require_school_role
from core.views_school_common import _school_admin_base_context


class EnrollmentTemplateForm(forms.ModelForm):
    class Meta:
        model = SchoolEmailTemplate
        fields = ('name', 'subject', 'body', 'is_active')
        labels = {'body': 'Message', 'is_active': 'Active'}

    def __init__(self, *args, preview=False, **kwargs):
        super().__init__(*args, **kwargs)
        if preview:
            for field in ('name', 'subject', 'body'):
                self.fields[field].required = False

    def clean_body(self):
        value = self.cleaned_data['body']
        return validate_body(value) if value.strip() or self.fields['body'].required else ''

    def clean_subject(self):
        value = self.cleaned_data['subject']
        if '\n' in value or '\r' in value:
            raise forms.ValidationError('Enter a single-line subject.')
        return value


def preview(school, template, *, test_delivery=False):
    from core.services.notifications import admin_message_bodies
    values = dict(full_name='Maya Chen', first_name='Maya', email='maya@example.invalid',
        program='Music lessons', status='New', school_name=school.display_name or school.slug)
    values.update({t.key: f'[{t.label}]' for t in SchoolCustomToken.objects.filter(school=school)})
    body = render_tokens(template.body, values, html=True)
    unresolved = unresolved_fields(template.subject + '\n' + template.body, values)
    return {'subject': render_tokens(template.subject, values),
        'links_active': test_delivery,
        'warning': ('Unrecognized fields: ' + ', '.join(unresolved) + '. Replace them using Insert Fields before sending.') if unresolved else '',
        'html': admin_message_bodies(message=body, school_name=school.display_name,
            school=school, is_html=True, preview=not test_delivery)[1]}


def workspace(request, school, *, template_id=None, create=False):
    if not school.features.enable_email_branding:
        raise Http404
    require_school_role(request, school, 'editor')
    path = reverse('school_settings', kwargs={'school_slug': school.slug})
    prefix = path + '?tab=email&email_tab='
    tab = request.GET.get('email_tab', 'templates')
    if tab not in {'templates', 'branding', 'delivery'}:
        tab = 'templates'
    selected = str(template_id) if template_id else ('new' if create else request.GET.get('template'))
    templates = SchoolEmailTemplate.objects.filter(school=school, purpose='enrollment').order_by('name', 'pk')
    if selected == 'new':
        template = SchoolEmailTemplate(school=school, purpose='enrollment')
    elif selected:
        if not selected.isdigit():
            raise Http404
        template = get_object_or_404(templates, pk=selected)
    else:
        template = templates.first() or SchoolEmailTemplate(school=school, purpose='enrollment')
    form = EnrollmentTemplateForm(instance=template)
    email_form = SchoolEmailSettingsForm(instance=school)
    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        if action in {'save_brand_mode', 'preview_brand', 'save_brand'}:
            require_school_role(request, school, 'owner')
            response = update_branding(request, school)
            return response if response is not None else redirect(prefix + 'branding')
        if action == 'save_delivery':
            require_school_role(request, school, 'owner')
            email_form = SchoolEmailSettingsForm(request.POST, instance=school)
            if email_form.is_valid():
                email_form.save()
                log_admin_audit(request=request, action='change', obj=school, changes={}, extra={'name': 'update_smtp'})
                messages.success(request, 'Email settings saved.')
                return redirect(prefix + 'delivery')
            tab = 'delivery'
        elif action in {'save', 'preview', 'send_test'}:
            form = EnrollmentTemplateForm(request.POST, instance=template, preview=action == 'preview')
            if action == 'send_test':
                return send_template_test(request, school, form, lambda t: preview(school, t, test_delivery=True))
            if form.is_valid():
                if action == 'preview':
                    return JsonResponse(preview(school, form.instance))
                form.save()
                log_admin_audit(request=request, action='change', obj=template, changes={}, extra={'name': 'email_template_updated'})
                messages.success(request, 'Email template saved.')
                return redirect(prefix + f'templates&template={template.pk}')
            if action == 'preview':
                return JsonResponse({'errors': form.errors}, status=400)
        else:
            return JsonResponse({'error': 'Choose a valid email settings action.'}, status=400)
    if tab in {'branding', 'delivery'}:
        require_school_role(request, school, 'owner')
    context = _school_admin_base_context(request, school, 'settings')
    context['active_tab'] = 'email'
    custom = list(SchoolCustomToken.objects.filter(school=school))
    action_url = reverse('school_email_template_edit', kwargs={'school_slug': school.slug, 'template_id': template.pk}) if template.pk else reverse('school_email_template_create', kwargs={'school_slug': school.slug})
    context.update(email_tab=tab, email_tab_prefix=prefix, email_settings_url=path + '?tab=email&email_tab=templates',
        can_manage_branding=context.get('is_owner'),
        notification_groups=notification_groups(school, request.user) if tab == 'delivery' else [],
        notification_to_emails=school.notification_to_emails,
        notification_cc_emails=school.notification_cc_emails,
        notification_bcc_emails=school.notification_bcc_emails,
        leads_notify_to_emails=school.leads_notify_to_emails,
        email_scope_label='Booking and template emails', email_templates=templates, template_workspace=True,
        template_form=form, selected_template=template, template_action=action_url,
        template_preview=preview(school, template), template_token_groups=[('Enrollment', ENROLLMENT_TOKENS),
            ('Custom fields', [(t.key, t.label) for t in custom])], custom_tokens=custom,
        email_form=email_form, delivery_save_action='save_delivery',
        delivery_test_url=reverse('school_smtp_test', kwargs={'school_slug': school.slug}),
        brand_form=EmailBrandForm(instance=school), brand_preview=brand_preview(school))
    return render(request, 'school_admin/email_workspace.html', context,
        status=400 if form.errors or email_form.errors else 200)
