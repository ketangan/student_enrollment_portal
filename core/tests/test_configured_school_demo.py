from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse

from core.management.commands.seed_configured_school_demo import assert_local_preview
from core.models import Lead, School, SchoolProgram, Submission
from scheduling.models import LessonBookingOffer, LessonOccurrence, LessonTeacher, SchedulingProfile

SLUG = "learn-french-with-brigitte"
COMMAND = "core.management.commands.seed_configured_school_demo.assert_local_preview"


def seed():
    with patch(COMMAND):
        call_command("seed_configured_school_demo", school=SLUG, password="admin")
    return School.objects.get(slug=SLUG)


@pytest.fixture
def demo(db):
    return seed()


def test_seed_rejects_nonlocal_environment():
    with override_settings(DEBUG=False), pytest.raises(CommandError):
        assert_local_preview()


@pytest.mark.django_db
def test_seed_preserves_other_schools_and_practice_edits():
    other = School.objects.create(slug="unrelated-demo", display_name="Unchanged", is_demo=True)
    before = School.objects.filter(pk=other.pk).values().get()
    school = seed()
    assert school.is_demo and not school.features.email_notifications_enabled
    assert not school.unified_program_catalog
    assert SchoolProgram.objects.filter(school=school).count() == 4
    assert Submission.objects.filter(school=school).count() == 24
    assert Lead.objects.filter(school=school).count() == 8
    assert LessonOccurrence.objects.filter(series__profile__school=school).count() == 8
    assert not LessonBookingOffer.objects.filter(profile__school=school).exists()
    sub = Submission.objects.filter(school=school).first()
    sub.status = "Archived"
    sub.save(update_fields=["status"])
    admin = get_user_model().objects.get(username="brigitte_admin")
    assert admin.check_password("admin")
    admin.set_password("changed-locally")
    admin.save(update_fields=["password"])
    seed()
    sub.refresh_from_db()
    admin.refresh_from_db()
    assert sub.status == "Archived"
    assert admin.check_password("changed-locally")
    assert Submission.objects.filter(school=school).count() == 24
    assert LessonOccurrence.objects.filter(series__profile__school=school).count() == 8
    assert School.objects.filter(pk=other.pk).values().get() == before


@pytest.mark.django_db
def test_seed_refuses_live_school():
    School.objects.create(slug=SLUG, display_name="Live school", is_demo=False)
    with pytest.raises(CommandError, match="live school"):
        seed()
    assert not get_user_model().objects.filter(username="brigitte_admin").exists()


@pytest.mark.django_db
def test_seed_refuses_unrelated_login_and_rolls_back():
    get_user_model().objects.create_user(username="brigitte_admin", password="private")
    with pytest.raises(CommandError, match="unrelated account"):
        seed()
    assert not School.objects.filter(slug=SLUG).exists()


def test_public_forms_create_records_without_email(client, demo, mailoutbox):
    kwargs = {"school_slug": SLUG}
    lead_url = reverse("school_lead_form", kwargs=kwargs)
    inquiry = client.get(lead_url)
    assert inquiry.status_code == 200
    assert b"Ask about French lessons" in inquiry.content
    assert b"Ask Brigitte" not in inquiry.content
    result = client.post(lead_url, {"name": "Local Review", "email": "review@example.invalid",
        "interested_in_value": "french_1", "message": "Interested in beginner classes"})
    assert result.status_code == 200
    assert Lead.objects.filter(school=demo, email="review@example.invalid").exists()
    form_url = reverse("apply", kwargs=kwargs)
    response = client.get(form_url)
    assert response.status_code == 200
    assert b"Book a trial" not in response.content
    assert b"School home" not in response.content
    assert b">Enroll</a>" not in response.content
    assert b"Share your learning goals and preferred class." in response.content
    assert b"Tell Brigitte" not in response.content
    result = client.post(form_url, {"student_first_name": "Local", "student_last_name": "Review",
        "student_group": "adult", "interested_in": "french_1", "french_level": "beginner",
        "contact_email": "registration@example.invalid"})
    assert result.status_code == 302
    sub = Submission.objects.get(school=demo, data__contact_email="registration@example.invalid")
    assert sub.status == "New"
    assert not mailoutbox
    assert client.get(f"/bookings/{SLUG}/trials/").status_code == 404
    home = client.get(f"/bookings/{SLUG}/school/")
    assert home.status_code == 404


@pytest.mark.parametrize("variant", ["", "dedicated-page/", "bottom-section/", "modal/", "link-out/", "standalone-form/"])
def test_integration_pages(client, demo, variant):
    result = client.get(f"/demo/brigitte-demo/{variant}")
    assert result.status_code == 200
    assert b"Learn French with Brigitte" in result.content
    assert b"Book a trial" not in result.content
    assert b"Tell Brigitte" not in result.content


@override_settings(DEBUG=True, ALLOWED_HOSTS=["127.0.0.1"], PORTAL_DEPLOYMENT_ENV="shared")
def test_configured_demo_keeps_embedded_form_on_local_origin(client, demo):
    result = client.get("/demo/brigitte-demo/dedicated-page/", HTTP_HOST="127.0.0.1:8002")
    assert result.context["embed_form_url"] == f"http://127.0.0.1:8002/schools/{SLUG}/apply/?embed=1"
    assert b"data-demo-frame" in result.content
    assert b"demo/configured.js" in result.content


def test_demo_overview_and_integration_variants(client, demo):
    home = client.get("/demo/brigitte-demo/").content.decode()
    assert home.count('class="demo-option"') == 4
    assert 'class="demo-hero-image"' in home
    assert "learnfrench/assets/img/banner.jpg" in home
    assert home.count('<h1>') == 1
    assert 'href="https://learnfrenchwithbrigitte.com/" target="_blank"' in home
    assert '>Home</a>' in home
    assert 'Open the standalone form' not in home
    assert home.index('id="inquiry-heading"') > home.index('View linked form')
    assert f'href="/schools/{SLUG}/lead/?embed=1"' not in home
    assert f'href="/schools/{SLUG}/lead/"' in home
    assert 'View inquiry form' in home
    assert '>Inquiry form</h2>' in home
    assert 'Not ready to register?' not in home
    assert 'Brigitte can follow up from Leads' not in home
    assert client.get(f'/schools/{SLUG}/lead/?embed=1').status_code == 200
    modal = client.get("/demo/brigitte-demo/modal/").content.decode()
    assert 'id="registration-dialog"' in modal
    assert 'data-src=' in modal
    assert 'class="demo-course"' in modal
    linked = client.get("/demo/brigitte-demo/link-out/").content.decode()
    assert '<iframe' not in linked
    embedded = client.get("/demo/brigitte-demo/bottom-section/").content.decode()
    assert embedded.index('class="demo-course"') < embedded.index('<iframe')


def test_public_branding_does_not_load_in_staff_portal(client, demo):
    css = b"schools/learn-french-with-brigitte.css"
    assert css in client.get(f"/schools/{SLUG}/apply/").content
    assert css in client.get(reverse("school_lead_form", kwargs={"school_slug": SLUG})).content
    client.force_login(get_user_model().objects.get(username="brigitte_admin"))
    assert css not in client.get(f"/schools/{SLUG}/admin/").content


@pytest.mark.parametrize("portal_enabled", [False, True])
def test_registration_confirmation_links_only_to_enabled_status_portal(client, demo, portal_enabled):
    demo.feature_flags = {**demo.feature_flags, "family_portal_enabled": portal_enabled}
    demo.save(update_fields=["feature_flags"])
    session = client.session
    session[f"apply_receipt:{SLUG}"] = {"public_id": "test-reference"}
    session.save()
    response = client.get(reverse("apply_success", kwargs={"school_slug": SLUG}))
    assert response.status_code == 200
    assert b"test-reference" in response.content
    assert b"School home" not in response.content
    assert b">Enroll</a>" not in response.content
    status_url = reverse("school_status_login", kwargs={"school_slug": SLUG})
    assert (f'href="{status_url}"'.encode() in response.content) is portal_enabled
    assert client.get(status_url).status_code == (200 if portal_enabled else 404)


def test_embedded_registration_validation_and_completion(client, demo, mailoutbox):
    url = reverse("apply", kwargs={"school_slug": SLUG}) + "?embed=1"
    assert f'action="{url}"'.encode() in client.get(url).content
    invalid = client.post(url, {"student_first_name": "Tablet"})
    assert invalid.status_code == 200
    assert invalid.context["embed_mode"]
    assert "student_last_name" in invalid.context["errors"]
    assert "contact_email" in invalid.context["errors"]
    assert f'action="{url}"'.encode() in invalid.content
    assert not Submission.objects.filter(school=demo, data__student_first_name="Tablet").exists()
    valid = client.post(url, {"student_first_name": "Tablet", "student_last_name": "Review",
        "student_group": "adult", "interested_in": "french_1", "french_level": "beginner",
        "contact_email": "tablet@example.invalid"}, follow=True)
    assert valid.status_code == 200
    assert b"Registration received" in valid.content
    assert Submission.objects.filter(school=demo, data__contact_email="tablet@example.invalid").count() == 1
    assert not mailoutbox


def test_standard_admin_without_scheduling(client, demo):
    SchedulingProfile.objects.filter(school=demo).update(enabled=False)
    client.force_login(get_user_model().objects.get(username="brigitte_admin"))
    submission = Submission.objects.filter(school=demo).first()
    lead = Lead.objects.filter(school=demo).first()
    for path in [f"/schools/{SLUG}/admin/", f"/schools/{SLUG}/admin/submissions/",
                 f"/schools/{SLUG}/admin/leads/", f"/schools/{SLUG}/admin/programs/",
                 f"/schools/{SLUG}/admin/reports/", f"/schools/{SLUG}/admin/settings/",
                 f"/schools/{SLUG}/admin/submissions/{submission.pk}/",
                 f"/schools/{SLUG}/admin/leads/{lead.pk}/"]:
        response = client.get(path, follow=True)
        assert response.status_code == 200, path
        assert b'admin/dashboard.css' in response.content
        assert b'school-journeys.css' not in response.content
        assert b'school-workspace.css' not in response.content
        assert b'>Schedule</a>' not in response.content
        assert b'>Scheduling</a>' not in response.content
    programs = client.get(f"/schools/{SLUG}/admin/programs/", follow=True)
    assert b"Add trial lesson" not in programs.content
    for path in ('lessons/', 'lessons/setup/', 'teacher/', 'school/schedule/'):
        assert client.get(f"/bookings/{SLUG}/{path}").status_code == 404
    assert LessonTeacher.objects.filter(profile__school=demo).exists()


def test_staff_scheduling_shares_admin_header_and_keeps_public_booking_off(client, demo):
    client.force_login(get_user_model().objects.get(username="brigitte_admin"))
    profile = SchedulingProfile.objects.get(school=demo)
    assert profile.enabled and profile.lessons_enabled and profile.calendar_enabled
    for path in [f"/schools/{SLUG}/admin/", f"/bookings/{SLUG}/school/schedule/",
                 f"/bookings/{SLUG}/lessons/setup/?section=students",
                 f"/bookings/{SLUG}/lessons/setup/?section=teachers",
                 f"/bookings/{SLUG}/lessons/new/"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert 'school_admin/header.html' in [t.name for t in response.templates]
        assert b'>Submissions</a>' in response.content
        assert b'>Leads</a>' in response.content
        assert b'>Schedule</a>' in response.content
        assert b'>Studio prep</a>' not in response.content
        assert b'>Make-up credits</a>' not in response.content
    for kind in ('students', 'households'):
        response = client.get(reverse('scheduling:lesson_setup_new', kwargs={'school_slug': SLUG, 'kind': kind}))
        assert response.status_code == 200
        assert b'?section=students' in response.content
        assert b'school-lesson-editor' in response.content
    client.logout()
    assert client.get(f'/bookings/{SLUG}/trials/').status_code == 404
    assert client.get(f'/bookings/{SLUG}/school/').status_code == 404
    assert client.get(f'/bookings/{SLUG}/school/schedule/').status_code == 302


def test_demo_uses_same_default_capabilities_as_sbmc(demo):
    sbmc = School.objects.create(slug='south-bay-music', display_name='SBMC', plan='custom')
    for flag in ('status_enabled', 'reports_enabled', 'leads_enabled', 'csv_export_enabled',
                 'ai_summary_enabled', 'family_portal_enabled', 'file_uploads_enabled',
                 'waiver_enabled', 'save_resume_enabled', 'broadcast_enabled', 'enable_email_branding'):
        assert getattr(demo.features, flag) == getattr(sbmc.features, flag), flag


def test_configured_staff_can_schedule_cancel_and_cannot_double_book(client, demo, mailoutbox):
    from datetime import timedelta
    from django.utils import timezone
    from scheduling.models import LessonHousehold, LessonStudent, LessonSeries

    client.force_login(get_user_model().objects.get(username="brigitte_admin"))
    profile = SchedulingProfile.objects.get(school=demo)
    contact_url = reverse('scheduling:lesson_setup_new', kwargs={'school_slug': SLUG, 'kind': 'households'})
    response = client.post(contact_url, {'name': 'Elena Brooks', 'email': 'elena@example.invalid'})
    assert response.status_code == 302 and response.url.endswith('?section=students')
    household = LessonHousehold.objects.get(profile=profile, email='elena@example.invalid')
    student_url = reverse('scheduling:lesson_setup_new', kwargs={'school_slug': SLUG, 'kind': 'students'})
    assert client.post(student_url, {'name': 'Elena Brooks', 'household': household.pk}).status_code == 302
    student = LessonStudent.objects.get(household=household)
    target = reverse('scheduling:lesson_series_new', kwargs={'school_slug': SLUG})
    form = client.get(target).context['form']
    assert form.fields['location'].widget.is_hidden
    assert all(form.initial.get(name) for name in ('service', 'teacher', 'location', 'room'))
    day = timezone.localdate() + timedelta(days=35)
    day += timedelta(days=(2 - day.weekday()) % 7)
    data = {**form.initial, 'student': student.pk, 'first_date': str(day), 'last_date': str(day),
            'start_time': '09:00', 'interval_weeks': '1'}
    preview = client.post(target, {**data, 'action': 'preview'})
    assert preview.status_code == 200 and preview.context['can_confirm']
    confirm = {**data, 'action': 'confirm', 'preview_token': preview.context['token']}
    saved = client.post(target, confirm)
    assert saved.status_code == 302
    assert client.post(target, confirm).url == saved.url
    series = LessonSeries.objects.get(profile=profile, student=student)
    assert series.occurrences.count() == 1
    conflict = client.post(target, {**data, 'action': 'preview'})
    assert conflict.status_code == 200 and not conflict.context['can_confirm']
    assert 'conflict' in [row['state'] for row in conflict.context['rows']]
    occurrence = series.occurrences.get()
    cancel_url = reverse('scheduling:lesson_cancel', kwargs={'school_slug': SLUG, 'pk': occurrence.pk})
    cancel = {'scope': 'one', 'origin': 'family', 'reason': 'Student unavailable'}
    preview = client.post(cancel_url, cancel)
    assert preview.status_code == 200 and preview.context['token']
    assert client.post(cancel_url, {**cancel, 'action': 'confirm', 'preview_token': preview.context['token']}).status_code == 302
    occurrence.refresh_from_db()
    assert occurrence.state == 'canceled'
    assert not mailoutbox


def test_scheduling_fixtures_remain_opt_in(db):
    from core.services.config_loader import load_school_config
    config = load_school_config(SLUG)
    config.raw['demo_seed']['include_scheduling'] = False
    with patch('core.management.commands.seed_configured_school_demo.load_school_config', return_value=config):
        school = seed()
    assert not LessonOccurrence.objects.filter(series__profile__school=school).exists()
    assert not SchedulingProfile.objects.filter(school=school).exists()


def test_invalid_scheduling_seed_option_is_rejected(db):
    from core.services.config_loader import load_school_config
    config = load_school_config(SLUG)
    config.raw['demo_seed']['include_scheduling'] = 'false'
    with patch('core.management.commands.seed_configured_school_demo.load_school_config', return_value=config):
        with pytest.raises(CommandError, match='include_scheduling'):
            seed()
    assert not School.objects.filter(slug=SLUG).exists()


@pytest.mark.parametrize('catalog_option, message', [
    ('true', 'unified_program_catalog'),
    (True, 'program_code'),
])
def test_unified_seed_requires_explicit_valid_mapping(db, catalog_option, message):
    from core.services.config_loader import load_school_config
    config = load_school_config(SLUG)
    config.raw['demo_seed']['unified_program_catalog'] = catalog_option
    with patch('core.management.commands.seed_configured_school_demo.load_school_config', return_value=config):
        with pytest.raises(CommandError, match=message):
            seed()
    assert not School.objects.filter(slug=SLUG).exists()

