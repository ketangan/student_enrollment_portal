from io import StringIO
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.test import override_settings
from django.test import Client
from django.utils import timezone
from django.urls import reverse

from core.models import Lead
from core.tests.test_sbmc_review_demo import seed, SLUG
from scheduling.appointment_models import LessonBookingOffer, TrialIntake
from scheduling.trial_intake import current

pytestmark = pytest.mark.django_db


@pytest.fixture
def demo(settings):
    school = seed()
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    settings.APP_BASE_URL = settings.DEMO_BASE_URL = 'https://demo.example.invalid'
    call_command('prepare_school_review', school=SLUG, admin_username='sbmc_review_admin', stdout=StringIO())
    school.refresh_from_db()
    add_open_piano_session(school)
    return school


def add_open_piano_session(school):
    from django.contrib.auth import get_user_model
    from scheduling import session_editor
    from scheduling.lesson_models import LessonSeries
    series = LessonSeries.objects.filter(profile__school=school, service__subject='Piano').select_related(
        'profile', 'teacher', 'service', 'location', 'room').first()
    owner = get_user_model().objects.get(username='sbmc_review_admin')
    return session_editor.save(owner, school.slug, 'trial', dict(
        service=series.service_id, teacher=series.teacher_id, location=series.location_id,
        room=series.room_id, first_date=str(series.first_date), start_time='16:00',
        duration_minutes=30, repeats='once',
        revision=session_editor.revision_token(owner, series.profile, 'trial')))


@pytest.mark.parametrize('embed', [False, True])
@pytest.mark.parametrize('disabled', ['enabled', 'lessons_enabled', 'capabilities'])
def test_disabled_scheduling_restores_configured_external_handoff(demo, client, embed, disabled, mailoutbox):
    from scheduling.models import SchedulingProfile
    SchedulingProfile.objects.filter(school=demo).update(**{disabled: [] if disabled == 'capabilities' else False})
    url = reverse('school_lead_form', args=[SLUG]) + ('?embed=1' if embed else '')
    page = client.get(url)
    assert page.status_code == 200
    assert page.context['cta_text'] == 'Continue to Scheduling →'
    response = client.post(url, dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid',
        phone='5550104321', instrument='piano'))
    from core.services.config_loader import load_school_config, apply_overrides, get_lead_form_config
    config = apply_overrides(load_school_config(SLUG), demo.config_overrides)
    destination = get_lead_form_config(config.raw)['redirect_url_map']['piano']
    if embed:
        assert response.status_code == 200
        assert f'href="{destination}"'.encode() in response.content
    else:
        assert response.status_code == 302
        assert response['Location'] == destination
    assert Lead.objects.filter(school=demo, email='morgan.ellis@example.invalid').count() == 1
    assert not TrialIntake.objects.filter(lead__school=demo).exists()
    assert not mailoutbox


def test_disabled_scheduling_preserves_independent_school_workspace(demo, client):
    from django.contrib.auth import get_user_model
    from core.models import Submission, StudentTag
    from core.views_broadcast import _build_audience
    from scheduling.models import SchedulingProfile, LessonSeries, LessonTeacher
    profile = SchedulingProfile.objects.get(school=demo)
    before = (LessonSeries.objects.filter(profile=profile).count(), LessonTeacher.objects.filter(profile=profile).count())
    profile.enabled = False
    profile.save(update_fields=['enabled'])
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    schedule_url = reverse('scheduling:school_schedule', args=[SLUG])
    for name in ['school_dashboard', 'school_submissions', 'school_leads', 'school_reports', 'school_broadcast']:
        response = client.get(reverse(name, args=[SLUG]))
        assert response.status_code == 200, name
        assert response.context['scheduling_entry'] is None
        assert f'href="{schedule_url}"'.encode() not in response.content
    for tab in ['general', 'email', 'team', 'billing']:
        assert client.get(reverse('school_settings', args=[SLUG]), {'tab': tab}).status_code == 200
    for name in ['school_schedule', 'school_programs', 'lesson_setup', 'lesson_trials']:
        assert client.get(reverse('scheduling:' + name, args=[SLUG])).status_code == 404
    assert client.get(reverse('apply', args=[SLUG])).status_code == 200
    student = Submission.objects.get(school=demo, data__demo_key='registration-0')
    tag = StudentTag.objects.create(school=demo, name='Monday')
    student.tags.add(tag)
    recipients, _ = _build_audience(demo, False, True, {}, {'tags': [tag.pk]})
    assert len(recipients) == 1 and recipients[0]['student_names'] == 'Avery Morgan'
    assert before == (LessonSeries.objects.filter(profile=profile).count(), LessonTeacher.objects.filter(profile=profile).count())
    profile.enabled = True
    profile.save(update_fields=['enabled'])
    assert client.get(schedule_url).status_code == 200


@pytest.mark.parametrize('mapped_catalog', [False, True])
def test_repeated_toggle_preserves_data_and_uses_booking_url_overrides(demo, client, mailoutbox, mapped_catalog):
    from django.contrib.auth import get_user_model
    from scheduling.models import SchedulingProfile, LessonSeries, LessonOccurrence
    profile = SchedulingProfile.objects.get(school=demo)
    if mapped_catalog:
        from core.models import SchoolProgram
        from scheduling.lesson_models import LessonService
        demo.unified_program_catalog = True
        demo.save(update_fields=['unified_program_catalog'])
        for service in LessonService.objects.filter(profile=profile):
            service.program = SchoolProgram.objects.get(school=demo, code=service.subject.lower())
            service.save(update_fields=['program'])
    demo.config_overrides = {**demo.config_overrides, 'booking_url_piano':
        'https://booking.example.invalid/piano'}
    demo.save(update_fields=['config_overrides'])
    before = list(LessonOccurrence.objects.filter(series__profile=profile).values())
    series = list(LessonSeries.objects.filter(profile=profile).values())
    offers = list(LessonBookingOffer.objects.filter(profile=profile).values())
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    url = reverse('school_lead_form', args=[SLUG])
    schedule = reverse('scheduling:school_schedule', args=[SLUG])
    for enabled in (False, True, False, True, False):
        profile.enabled = enabled
        profile.save(update_fields=['enabled'])
        assert client.get(schedule).status_code == (200 if enabled else 404)
        page = client.get(reverse('school_settings', args=[SLUG]), {'tab': 'forms'})
        assert page.status_code == 200 and b'id="programs"' in page.content
        assert (page.context['scheduling_entry'] is not None) == enabled
        for embed in (False, True):
            result = client.post(url + ('?embed=1' if embed else ''), dict(
                student_name='Toggle student', email='toggle@example.invalid',
                phone='5550104321', instrument='piano'))
            if embed:
                assert result.status_code == 200
                expected = '/trials/continue/#' if enabled else 'https://booking.example.invalid/piano'
                assert expected.encode() in result.content
            else:
                assert result.status_code == 302
                assert result['Location'] == (reverse('scheduling:lesson_trials', args=[SLUG])
                    if enabled else 'https://booking.example.invalid/piano')
    assert list(LessonOccurrence.objects.filter(series__profile=profile).values()) == before
    assert list(LessonSeries.objects.filter(profile=profile).values()) == series
    assert list(LessonBookingOffer.objects.filter(profile=profile).values()) == offers
    assert not mailoutbox


def test_no_external_destination_still_supports_inquiry_only(demo, client, monkeypatch):
    from copy import deepcopy
    from core.services.config_loader import load_school_config
    from scheduling.models import SchedulingProfile
    config = deepcopy(load_school_config(SLUG))
    config.raw['leads'].update(redirect_url='', redirect_url_map={})
    monkeypatch.setattr('core.views_public.load_school_config', lambda slug: config)
    SchedulingProfile.objects.filter(school=demo).update(enabled=False)
    url = reverse('school_lead_form', args=[SLUG])
    assert client.get(url).context['cta_text'] == 'Send My Request'
    response = client.post(url, dict(student_name='Inquiry student',
        email='inquiry-only@example.invalid', phone='5550104321', instrument='piano'))
    assert response.status_code == 200 and response.context['success'] is True


@pytest.mark.parametrize('embed', [False, True])
def test_trial_fee_follows_active_checkout_without_overwriting_external_copy(demo, client, embed):
    from scheduling.models import SchedulingProfile

    demo.config_overrides = {**demo.config_overrides, 'trial_lesson_fee': '$19'}
    demo.save(update_fields=['config_overrides'])
    profile = SchedulingProfile.objects.get(school=demo)
    url = reverse('school_lead_form', args=[SLUG]) + ('?embed=1' if embed else '')
    for enabled, cents, expected in [(True, 4250, '$42.50'), (False, 4250, '$19'), (True, 3500, '$35.00')]:
        profile.enabled, profile.trial_fee_cents = enabled, cents
        profile.save(update_fields=['enabled', 'trial_fee_cents'])
        assert f'({expected})' in client.get(url).context['form_description']
    demo.refresh_from_db()
    assert demo.config_overrides['trial_lesson_fee'] == '$19'
    demo.unified_program_catalog = False
    demo.save(update_fields=['unified_program_catalog'])
    assert '($19)' in client.get(url).context['form_description']


def test_inquiry_teacher_time_flow_reuses_contact_and_scopes_instrument(demo, client):
    url = reverse('school_lead_form', args=[SLUG])
    assert client.get(url).context['cta_text'] == 'Continue to Scheduling →'
    data = dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid', phone='5550104321', instrument='piano')
    response = client.post(url, data)
    assert response.status_code == 302
    record = current(demo, client.session)
    assert record.subject == 'piano' and record.contact['student_name'] == 'Morgan Ellis'
    page = client.get(response.url)
    assert page.status_code == 200
    assert b'schools/south-bay-music.css' in page.content
    assert b'lead-form trial-journey' in page.content
    assert b'Milaena Martinez' in page.content and b'Emily Moore' not in page.content
    assert b'Pay at studio' not in page.content and b'Local booking preview' not in page.content
    from scheduling.models import LessonSeries
    offer = LessonSeries.objects.get(profile__school=demo, session_format='trial')
    first = offer.first_date
    slot_page = client.get(reverse('scheduling:lesson_trial_book', args=[SLUG, offer.public_id]))
    assert slot_page.status_code == 200
    assert b'Continue to payment' in slot_page.content
    assert b'type="hidden" name="student_name"' in slot_page.content
    assert b'morgan.ellis@example.invalid' in slot_page.content
    assert b'name="authority"' not in slot_page.content
    assert b'Contact the studio to change or cancel' not in slot_page.content
    assert b'Studio 2' not in slot_page.content and b'Studio 2' not in page.content
    assert b'Select a date &amp; time' in slot_page.content
    assert b'form="trial-confirm"' in slot_page.content
    assert b'Next available trial dates' not in slot_page.content
    assert slot_page.context['calendar_dates'] == [day.isoformat() for day in slot_page.context['available_dates']]
    assert slot_page.context['calendar_dates'] == [first.isoformat()]
    invalid = client.get(reverse('scheduling:lesson_trial_book', args=[SLUG, offer.public_id]), {'date': 'invalid'})
    assert invalid.status_code == 400
    assert b'trial-calendar' in invalid.content
    assert not invalid.context['slots']
    other = LessonSeries.objects.filter(profile__school=demo, service__subject='Violin').first()
    assert client.get(reverse('scheduling:lesson_trial_book', args=[SLUG, other.public_id])).status_code == 404
    assert client.post(url, data).status_code == 302
    assert TrialIntake.objects.filter(lead__school=demo).count() == 1


def test_embedded_handoff_absolute_and_invalid_instrument_rejected(demo, client):
    url = reverse('school_lead_form', args=[SLUG])+'?embed=1'
    data = dict(student_name='Jordan Ellis', email='jordan.ellis@example.invalid', phone='5550104321', instrument='invalid')
    response = client.post(url, data)
    assert b'Choose one of the available instruments' in response.content
    assert not Lead.objects.filter(school=demo, email=data['email']).exists()
    response = client.post(url, {**data, 'instrument':'violin'})
    assert response.status_code == 200
    assert b'http://testserver/bookings/south-bay-music-review/trials/continue/#' in response.content
    assert data['email'].encode() not in response.content


def test_setup_does_not_recreate_trial_offers(demo):
    offers = LessonBookingOffer.objects.filter(profile__school=demo)
    assert not offers.exists()
    with override_settings(PORTAL_DEPLOYMENT_ENV='demo'):
        call_command('prepare_school_review', school=SLUG, admin_username='sbmc_review_admin', stdout=StringIO())
    assert not offers.exists()


def test_change_instrument_restores_all_values_and_updates_same_inquiry(demo, client):
    url = reverse('school_lead_form', args=[SLUG])
    data = dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid', phone='5550104321',
        student_age='12', instrument='piano')
    response = client.post(url, data)
    original = current(demo, client.session)
    page = client.get(response.url)
    assert f'{url}?resume=trial'.encode() in page.content
    restored = client.get(url + '?resume=trial')
    assert all(restored.context['form_data'][key] == value for key, value in data.items())
    assert 'no-store' in restored['Cache-Control']
    assert client.get(url).context['form_data'] == {}
    changed = {**data, 'instrument': 'violin'}
    response = client.post(url + '?resume=trial', changed)
    assert response.status_code == 302
    revised = current(demo, client.session)
    assert revised.subject == 'violin'
    assert revised.lead_id == original.lead_id
    assert Lead.objects.filter(school=demo, email=data['email']).count() == 1
    assert client.get(url + '?resume=trial').context['form_data']['instrument'] == 'violin'
    invalid = client.post(url + '?resume=trial', {**changed, 'email': ''})
    assert invalid.status_code == 200
    assert invalid.context['form_data']['email'] == ''
    assert invalid.context['form_data']['student_name'] == data['student_name']


def test_resume_does_not_expose_another_browser_expired_or_other_form(demo, client):
    from scheduling.trial_intake import SESSION_KEY, resumable
    url = reverse('school_lead_form', args=[SLUG])
    client.post(url, dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid',
        phone='5550104321', instrument='piano'))
    intake = current(demo, client.session)
    other = Client()
    state = other.session
    state[SESSION_KEY] = client.session[SESSION_KEY]
    state.save()
    assert other.get(url + '?resume=trial').context['form_data'] == {}
    assert resumable(demo, client.session, 'another-form') is None
    intake.expires_at = timezone.now() - timedelta(seconds=1)
    intake.save(update_fields=['expires_at'])
    assert client.get(url + '?resume=trial').context['form_data'] == {}


def test_resuming_requires_csrf_before_editing_saved_inquiry(demo):
    client = Client(enforce_csrf_checks=True)
    url = reverse('school_lead_form', args=[SLUG])
    data = dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid',
        phone='5550104321', instrument='piano')
    assert client.post(url, data).status_code == 302
    intake = current(demo, client.session)
    resume_url = url + '?resume=trial'
    client.get(resume_url)
    assert client.post(resume_url, {**data, 'instrument': 'violin'}).status_code == 403
    intake.lead.refresh_from_db()
    assert intake.lead.data['form_fields']['instrument'] == 'piano'
    token = client.cookies['csrftoken'].value
    assert client.post(resume_url, {**data, 'instrument': 'violin', 'csrfmiddlewaretoken': token}).status_code == 302
    assert current(demo, client.session).subject == 'violin'


def test_unified_program_trial_and_disabled_scheduling_forms(demo, client):
    from django.contrib.auth import get_user_model
    from core.models import SchoolProgram
    from scheduling.models import SchedulingProfile, LessonService
    demo.unified_program_catalog = True
    demo.save(update_fields=['unified_program_catalog'])
    for service in LessonService.objects.filter(profile__school=demo):
        service.program = SchoolProgram.objects.get(school=demo, code=service.subject.lower())
        service.save(update_fields=['program'])
    url = reverse('school_lead_form', args=[SLUG])
    response = client.post(url, dict(student_name='Morgan Ellis', email='morgan@example.invalid',
        phone='5550104321', instrument='piano'))
    assert response.status_code == 302
    record = current(demo, client.session)
    assert record.program.code == 'piano'
    page = client.get(response.url)
    assert b'Milaena Martinez' in page.content and b'Emily Moore' not in page.content
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    settings_url = reverse('school_settings', args=[SLUG]) + '?tab=forms'
    page = client.get(settings_url)
    assert page.status_code == 200
    assert reverse('school_program_create', args=[SLUG]).encode() in page.content
    for name in ['school_reports', 'school_broadcast', 'school_submissions', 'school_leads']:
        assert client.get(reverse(name, args=[SLUG])).status_code == 200
    editor = client.get(reverse('scheduling:lesson_booking_offer_edit', args=[SLUG, 1]))
    assert editor.status_code == 404
    profile = SchedulingProfile.objects.get(school=demo)
    profile.enabled = False
    profile.save(update_fields=['enabled'])
    assert client.get(settings_url).status_code == 200
    assert client.get(url).context['cta_text'] == 'Continue to Scheduling →'
