"""Shared settings actions, independent of enrollment and booking permissions."""
from django import forms
from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.http import JsonResponse
from django.utils.html import strip_tags

from core.admin.audit import log_admin_audit
from core.forms_email import EmailBrandForm, SchoolEmailSettingsForm
from core.models import School
from core.services.email_branding import brand_preview
from core.services.notifications import delivery_allowed, get_school_email_connection


def test_delivery(request, school):
    """Validate unsaved credentials without changing the school's delivery settings."""
    if not delivery_allowed(school):
        return JsonResponse({'success': False, 'message': 'Email is disabled for this school.'})
    form = SchoolEmailSettingsForm(request.POST, instance=school)
    if not form.is_valid():
        return JsonResponse({'success': False, 'message': ' '.join(
            f'{form.fields[key].label if key in form.fields else "Email settings"}: {", ".join(errors)}'
            for key, errors in form.errors.items())})
    data = form.cleaned_data
    if not data['smtp_host']:
        return JsonResponse({'success': False, 'message': 'Enter an SMTP host before testing.'})
    if not request.user.email:
        return JsonResponse({'success': False, 'message': 'Add an email address to your account to receive the test.'})
    try:
        from django.core.mail.backends.smtp import EmailBackend
        from django.core.mail import EmailMessage
        connection = EmailBackend(host=data['smtp_host'], port=data['smtp_port'] or 587,
            username=data['smtp_username'], password=data['smtp_password'],
            use_tls=data['smtp_use_tls'], timeout=10, fail_silently=False)
        accepted = EmailMessage(subject=f'Pontora SMTP test - {school.display_name}',
            body='Your custom SMTP settings are working correctly.',
            from_email=data['smtp_from_email'] or data['smtp_username'] or settings.DEFAULT_FROM_EMAIL,
            to=[request.user.email], connection=connection).send(fail_silently=False)
        if accepted != 1:
            raise RuntimeError('Not accepted')
    except Exception:
        return JsonResponse({'success': False, 'message': 'Could not send the test. Check your SMTP settings.'})
    return JsonResponse({'success': True, 'message': f'Test email sent to {request.user.email}.'})


def update_branding(request, school):
    """Caller must enforce its existing school/settings write permission."""
    if not school.features.enable_email_branding:
        return JsonResponse({'error': 'Email branding is not enabled for this school.'}, status=403)
    action = request.POST.get('action')
    if action == 'save_brand_mode':
        mode = request.POST.get('branded_booking_email')
        if mode not in {'true', 'false'}:
            return JsonResponse({'error': 'Choose a valid branding mode.'}, status=400)
        with transaction.atomic():
            locked = School.objects.select_for_update().get(pk=school.pk)
            locked.use_email_branding = mode == 'true'
            locked.save(update_fields=['use_email_branding'])
            log_admin_audit(request=request, action='change', obj=locked, changes={},
                extra={'name': 'email_branding_mode_updated'})
        return JsonResponse({'branded': locked.use_email_branding})
    form = EmailBrandForm(request.POST, instance=school)
    if not form.is_valid():
        return JsonResponse({'errors': form.errors}, status=400)
    if action == 'preview_brand':
        return JsonResponse(brand_preview(school))
    with transaction.atomic():
        School.objects.select_for_update().get(pk=school.pk)
        school.save(update_fields=EmailBrandForm.Meta.fields)
        log_admin_audit(request=request, action='change', obj=school, changes={},
            extra={'name': 'email_branding_updated'})
    return None


def send_template_test(request, school, form, preview, *, audit_object=None):
    if not delivery_allowed(school):
        return JsonResponse({'error': 'Email is disabled for this school.'}, status=400)
    valid = form.is_valid()
    try:
        recipient = forms.EmailField(max_length=254).clean(request.POST.get('test_recipient', ''))
    except forms.ValidationError as exc:
        return JsonResponse({'errors': {'test_recipient': exc.messages}}, status=400)
    if not valid:
        return JsonResponse({'errors': form.errors}, status=400)
    if not cache.add(f'email-template-test:{school.pk}:{request.user.pk}', True, timeout=30):
        return JsonResponse({'error': 'Please wait 30 seconds before sending another test.'}, status=429)
    data = preview(form.instance)
    note = ('Test email with sample details. Website and contact links use the destinations saved in your template.'
        if data.get('links_active') else
        'Test email with sample details. Links are inactive; use a demo reservation to test booking actions.')
    try:
        email = EmailMultiAlternatives(subject='[Test] ' + data['subject'],
            body=note + '\n\n' + strip_tags(data['html']),
            from_email=school.smtp_from_email or settings.DEFAULT_FROM_EMAIL,
            to=[recipient], connection=get_school_email_connection(school))
        html = data['html']
        note_html = '<p>' + note + '</p>'
        html = html.replace('</body>', note_html + '</body>') if '</body>' in html else html + note_html
        email.attach_alternative(html, 'text/html')
        accepted = email.send(fail_silently=False)
    except Exception:
        return JsonResponse({'error': 'Delivery could not be confirmed. Check your inbox and delivery settings before retrying.'}, status=502)
    if accepted != 1:
        return JsonResponse({'error': 'The mail service did not accept the test email. Check delivery settings.'}, status=502)
    log_admin_audit(request=request, action='action', obj=audit_object or school, changes={},
        extra={'name': 'booking_template_test_sent' if audit_object else 'email_template_test_sent', 'template_id': form.instance.pk})
    local = email.connection.__class__.__module__ in {
        'django.core.mail.backends.locmem', 'django.core.mail.backends.console',
        'django.core.mail.backends.filebased', 'django.core.mail.backends.dummy'}
    return JsonResponse({'message': 'Test captured locally; no email was sent to an inbox.' if local
        else 'Test email accepted by the mail service. Check your inbox.'})
