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
    return school


@pytest.mark.parametrize('embed', [False, True])
@pytest.mark.parametrize('disabled', ['enabled', 'lessons_enabled', 'capabilities'])
def test_disabled_scheduling_keeps_inquiry_without_booking_handoff(demo, client, embed, disabled, mailoutbox):
    from scheduling.models import SchedulingProfile
    SchedulingProfile.objects.filter(school=demo).update(**{disabled: [] if disabled == 'capabilities' else False})
    url = reverse('school_lead_form', args=[SLUG]) + ('?embed=1' if embed else '')
    page = client.get(url)
    assert page.status_code == 200
    assert page.context['cta_text'] == 'Send My Request'
    response = client.post(url, dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid',
        phone='5550104321', instrument='piano'))
    assert response.status_code == 200
    assert response.context['success'] is True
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


def test_inquiry_teacher_time_flow_reuses_contact_and_scopes_instrument(demo, client):
    url = reverse('school_lead_form', args=[SLUG])
    assert client.get(url).context['cta_text'] == 'Choose a teacher'
    data = dict(student_name='Morgan Ellis', email='morgan.ellis@example.invalid', phone='5550104321', instrument='piano')
    response = client.post(url, data)
    assert response.status_code == 302
    record = current(demo, client.session)
    assert record.subject == 'Piano' and record.contact['student_name'] == 'Morgan Ellis'
    page = client.get(response.url)
    assert page.status_code == 200
    assert b'schools/south-bay-music.css' in page.content
    assert b'lead-form trial-journey' in page.content
    assert b'Milaena Martinez' in page.content and b'Emily Moore' not in page.content
    assert b'Pay at studio' not in page.content and b'Local booking preview' not in page.content
    offer = LessonBookingOffer.objects.get(profile__school=demo, service__subject='Piano')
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
    assert len(slot_page.context['calendar_dates']) > 7
    invalid = client.get(reverse('scheduling:lesson_trial_book', args=[SLUG, offer.public_id]), {'date': 'invalid'})
    assert invalid.status_code == 400
    assert b'trial-calendar' in invalid.content
    assert not invalid.context['slots']
    other = LessonBookingOffer.objects.filter(profile__school=demo, service__subject='Violin').first()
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


def test_setup_preserves_edited_trial_offers(demo):
    offers = LessonBookingOffer.objects.filter(profile__school=demo)
    assert offers.count() == 8
    offer = offers.first()
    offer.fee_cents = 4500
    offer.published = False
    offer.save()
    with override_settings(PORTAL_DEPLOYMENT_ENV='demo'):
        call_command('prepare_school_review', school=SLUG, admin_username='sbmc_review_admin', stdout=StringIO())
    offer.refresh_from_db()
    assert offers.count() == 8 and offer.fee_cents == 4500 and not offer.published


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
    assert revised.subject == 'Violin'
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
    assert current(demo, client.session).subject == 'Violin'
