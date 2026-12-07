"""Demo-only inquiry handoff; reuse trial offers and browser-bound booking access."""
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone

from core.services.portal_environment import deployment_environment, require_deployment_school
from core.payments.models import PaymentAttempt
from .appointment_forms import TrialContactForm
from .appointment_models import TrialIntake, LessonBooking
from .family_access import digest, TOKEN_PATTERN
from .school_navigation import workflow_policy

SESSION_KEY = 'trial_intakes'


def enabled(school):
    environment = deployment_environment()
    return (school.is_demo and school.is_active and environment != 'production'
        and (environment == 'demo' or settings.DEBUG)
        and workflow_policy(school)['demo_trial_checkout'])


def require_enabled(school):
    require_deployment_school(school)
    if not enabled(school):
        raise Http404


def validate_contact(lead_cfg, values, name, email, school=None):
    key = lead_cfg.get('booking_instrument_field')
    field = next((f for f in lead_cfg['fields'] if f['key'] == key), {})
    options = {str(o['value']): str(o['label']) for o in field.get('options', [])}
    subjects = lead_cfg.get('booking_subjects', {})
    subject = subjects.get(values.get(key)) if isinstance(subjects, dict) else None
    if school and school.unified_program_catalog:
        subject = str(values.get(key, ''))
    if values.get(key) not in options or not isinstance(subject, str) or not subject.strip() or len(subject) > 100:
        raise ValidationError('Choose one of the available instruments.')
    student = values.get(lead_cfg.get('name_field_key'), name)
    contact = {'contact_name': name or student, 'student_name': student, 'contact_email': email}
    form = TrialContactForm(contact, require_authority=False)
    if not form.is_valid():
        raise ValidationError('Check the student name and contact email before continuing.')
    return subject.strip(), {k: form.cleaned_data[k] for k in contact}


@transaction.atomic
def start(school, lead, subject, contact, session, *, embed=False):
    from .appointments import browser_secret
    require_enabled(school)
    from .models import SchedulingProfile
    from .trial_sessions import release_unattempted
    profile = SchedulingProfile.objects.select_for_update().get(school=school)
    release_unattempted(profile)
    program = None
    if school.unified_program_catalog:
        from core.models import SchoolProgram
        program = SchoolProgram.objects.filter(school=school, code=lead.interested_in_value,
            is_active=True, is_deleted=False).first()
        if program is None:
            raise ValidationError('Choose an active program.')
    browser = digest(browser_secret(session))
    existing = TrialIntake.objects.filter(pk=session.get(SESSION_KEY, {}).get(str(school.pk)),
        lead__school=school, browser_hash=browser, expires_at__gt=timezone.now()).first()
    booking = LessonBooking.objects.filter(intake=existing).first() if existing else None
    reusable = bool(existing)
    if booking:
        state = booking.booking_state
        reusable = state not in ('expired', 'canceled') and not (
            state == 'held' and booking.hold_until <= timezone.now()
            and not booking.order.attempts.filter(state__in=PaymentAttempt.ACTIVE).exists())
    if not embed and reusable and existing.subject == subject and existing.contact == contact and existing.program_id == (program.pk if program else None):
        return reverse('scheduling:lesson_trials', args=[school.slug])
    secret = secrets.token_urlsafe(32)
    intake = TrialIntake.objects.create(lead=lead, program=program, subject=subject, contact=contact,
        token_hash=digest(secret), browser_hash='' if embed else browser,
        expires_at=timezone.now() + timedelta(hours=2))
    if embed:
        return reverse('scheduling:trial_intake_entry', args=[school.slug]) + '#' + secret
    session[SESSION_KEY] = {**session.get(SESSION_KEY, {}), str(school.pk): intake.pk}
    return reverse('scheduling:lesson_trials', args=[school.slug])


@transaction.atomic
def redeem(school, token, session):
    from .appointments import browser_secret
    require_enabled(school)
    if not TOKEN_PATTERN.fullmatch(token):
        raise ValidationError('This trial link has expired. Please start the trial form again.')
    intake = TrialIntake.objects.select_for_update().filter(lead__school=school,
        token_hash=digest(token), expires_at__gt=timezone.now()).first()
    browser = digest(browser_secret(session))
    if not intake or (intake.browser_hash and not secrets.compare_digest(intake.browser_hash, browser)):
        raise ValidationError('This trial link has expired or was opened in another browser.')
    intake.browser_hash = browser
    intake.save(update_fields=['browser_hash'])
    session.cycle_key()
    session[SESSION_KEY] = {**session.get(SESSION_KEY, {}), str(school.pk): intake.pk}
    return intake


def current(school, session):
    from .appointments import BROWSER_KEY
    require_enabled(school)
    return get_object_or_404(TrialIntake.objects.select_related('lead'),
        pk=session.get(SESSION_KEY, {}).get(str(school.pk)), lead__school=school,
        browser_hash=digest(session.get(BROWSER_KEY, '')), expires_at__gt=timezone.now())


def resumable(school, session, form_key=None):
    """Resolve only this browser's unexpired intake, never a contact-email lookup."""
    if not enabled(school):
        return None
    try:
        intake = current(school, session)
    except Http404:
        return None
    return intake if intake.lead.form_key == (form_key or '') else None


def form_values(intake):
    lead = intake.lead
    values = dict(lead.data.get('form_fields', {}))
    values.update(name=lead.name, email=lead.email, phone=lead.phone,
        interested_in_value=lead.interested_in_value, interested_in_label=lead.interested_in_label,
        message=lead.data.get('message', ''))
    return {key: 'true' if value is True else value for key, value in values.items()}
