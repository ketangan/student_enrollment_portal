from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse

from core.forms_email import EmailBrandForm, EmailBrandPresetForm
from core.models import School, SchoolEmailTemplate, SchoolCustomToken
from core.services.email_branding import brand, presentation
from core.services.notifications import send_admin_message
from core.tests.test_sbmc_review_demo import seed, SLUG
from core.tests.test_email_workspace import workspace
from scheduling.models import LessonTeacher, LessonSeries, SchedulingProfile

pytestmark = pytest.mark.django_db


def prepare(**kwargs):
    with override_settings(PORTAL_DEPLOYMENT_ENV='demo'):
        call_command('prepare_school_review', school=SLUG, admin_username='sbmc_review_admin',
                     stdout=StringIO(), **kwargs)


def test_configured_trial_examples_are_repeatable_and_not_paid_or_sent(mailoutbox):
    from scheduling.appointment_models import LessonBooking
    from scheduling.school_workspace import _agenda_page, _calendar_event
    from scheduling.lesson_models import LessonOccurrence
    school = seed()
    prepare(with_trials=True, dry_run=True)
    assert not LessonBooking.objects.filter(series__profile__school=school).exists()
    prepare(with_trials=True)
    rows = LessonBooking.objects.filter(series__profile__school=school).select_related('order')
    assert rows.count() == 3
    assert {row.booked_student.name for row in rows} == {'Nora Ellis', 'Leo Bennett', 'Maya Chen'}
    assert all(row.order.total_cents == 3000 for row in rows)
    assert not mailoutbox
    prepare(with_trials=True)
    assert rows.count() == 3
    from scheduling.models import Session
    agenda = _agenda_page((LessonOccurrence.objects.filter(series__profile__school=school), Session.objects.none()))
    trial_events = [_calendar_event(row) for row in agenda if row['kind'] == 'Trial lesson']
    assert len(trial_events) == 3
    assert all(row.series.snapshot['duration_minutes'] == 30 for row in rows)
    assert set(LessonSeries.objects.filter(profile__school=school, predecessor__isnull=True,
        student__household__email__startswith='lesson-').values_list('snapshot__duration_minutes', flat=True)) == {60}


def test_explicit_duration_refresh_is_scoped_repeatable_and_preserves_trials(mailoutbox):
    from datetime import timedelta
    from scheduling.appointment_models import LessonBooking
    from scheduling.lesson_models import LessonOccurrence, LessonService
    school = seed()
    prepare(with_trials=True)
    regular = LessonSeries.objects.filter(profile__school=school, student__household__email__startswith='lesson-')
    for series in regular:
        series.snapshot = {**series.snapshot, 'duration_minutes':30}
        series.save(update_fields=['snapshot'])
        for row in series.occurrences.all():
            row.ends_at = row.starts_at + timedelta(minutes=30)
            row.save(update_fields=['ends_at'])
    LessonService.objects.filter(profile__school=school, name__in=['Piano lesson','Violin lesson','Viola lesson','Cello lesson']).update(duration_minutes=30)
    trials = list(LessonBooking.objects.filter(series__profile__school=school).values())
    trial_occurrences = LessonOccurrence.objects.filter(
        series__profile__school=school, series__self_bookings__isnull=False).distinct()
    trial_dates = list(trial_occurrences.values())
    assert len(trial_dates) == 3
    prepare(refresh_lesson_durations=True, dry_run=True)
    assert regular.first().snapshot['duration_minutes'] == 30
    prepare(refresh_lesson_durations=True)
    assert {s.snapshot['duration_minutes'] for s in regular.all()} == {60}
    assert all(r.ends_at-r.starts_at == timedelta(hours=1) for r in LessonOccurrence.objects.filter(series__in=regular))
    before = list(LessonOccurrence.objects.filter(series__in=regular).values())
    prepare(refresh_lesson_durations=True)
    assert list(LessonOccurrence.objects.filter(series__in=regular).values()) == before
    assert list(LessonBooking.objects.filter(series__profile__school=school).values()) == trials
    assert list(trial_occurrences.values()) == trial_dates
    assert not mailoutbox


def test_duration_refresh_conflicts_roll_back_all_changes():
    from datetime import timedelta
    from scheduling.lesson_models import LessonOccurrence
    school = seed()
    prepare()
    series = LessonSeries.objects.filter(profile__school=school).first()
    row = series.occurrences.first()
    # Another existing appointment occupies the last half of the proposed hour.
    row.ends_at = row.starts_at + timedelta(minutes=30)
    row.save(update_fields=['ends_at'])
    LessonOccurrence.objects.create(series=series, starts_at=row.ends_at,
        ends_at=row.ends_at+timedelta(minutes=30), state='scheduled')
    before = list(LessonOccurrence.objects.values())
    with pytest.raises(CommandError, match='conflict'):
        prepare(refresh_lesson_durations=True)
    assert list(LessonOccurrence.objects.values()) == before


def test_review_setup_is_repeatable_and_preserves_existing_data(mailoutbox):
    live = School.objects.create(slug='south-bay-music', is_demo=False)
    original = SchoolEmailTemplate.objects.create(school=live, name='Emily original',
        subject='Original {{first_name}}', body='<p>Keep this exactly.</p>')
    before = School.objects.filter(pk=live.pk).values().get()
    school = seed()
    custom = SchoolCustomToken.objects.create(school=school, key='teacher_name', label='Teacher')
    kept = SchoolEmailTemplate.objects.create(school=school, name='Existing review template',
        subject='Preserve', body='<p>Existing wording</p>', is_active=False)
    prepare(dry_run=True)
    assert not SchedulingProfile.objects.filter(school=school).exists()
    school.refresh_from_db()
    assert not school.unified_program_catalog
    assert SchoolEmailTemplate.objects.filter(school=school).count() == 1
    prepare()
    school.refresh_from_db()
    assert school.use_email_branding and school.features.enable_email_branding
    assert school.unified_program_catalog
    from scheduling.models import LessonService
    from scheduling.appointment_models import LessonBookingOffer
    assert LessonService.objects.filter(profile__school=school).count() == 4
    assert not LessonService.objects.filter(profile__school=school, program__isnull=True).exists()
    assert not LessonBookingOffer.objects.filter(profile__school=school).exists()
    assert SchedulingProfile.objects.get(school=school).trial_fee_cents == 3000
    assert school.email_body_font == 'manrope' and school.email_heading_font == 'playfair'
    assert LessonTeacher.objects.filter(profile__school=school).count() == 6
    assert not LessonTeacher.objects.filter(profile__school=school, login_user__isnull=False).exists()
    assert LessonSeries.objects.filter(profile__school=school).count() == 12
    profile = SchedulingProfile.objects.get(school=school)
    assert profile.lessons_enabled and not profile.party_notifications_enabled
    assert not profile.workshop_notifications_enabled and not profile.native_reservations_enabled
    school.email_brand_color = '#112233'; school.use_email_branding = False
    school.save(update_fields=['email_brand_color', 'use_email_branding'])
    sample = SchoolEmailTemplate.objects.get(school=school, name='Welcome to SBMC')
    sample.body = 'Edited by reviewer'; sample.save(update_fields=['body'])
    teacher = LessonTeacher.objects.filter(profile=profile).first()
    teacher.name = 'Reviewer edited teacher'; teacher.save(update_fields=['name'])
    prepare()
    school.refresh_from_db(); sample.refresh_from_db(); kept.refresh_from_db(); original.refresh_from_db()
    assert school.email_brand_color == '#112233' and not school.use_email_branding
    assert sample.body == 'Edited by reviewer'
    assert kept.body == '<p>Existing wording</p>' and not kept.is_active
    assert original.body == '<p>Keep this exactly.</p>'
    assert School.objects.filter(pk=live.pk).values().get() == before
    assert SchoolCustomToken.objects.filter(pk=custom.pk).exists()
    assert LessonTeacher.objects.filter(profile=profile).count() == 6
    assert LessonSeries.objects.filter(profile=profile).count() == 12
    assert not mailoutbox


@pytest.mark.parametrize('unsafe', ['production', 'not-demo', 'smtp', 'notifications', 'payment', 'foreign-owner'])
def test_review_setup_rejects_unsafe_targets(unsafe):
    school = seed()
    if unsafe == 'not-demo': school.is_demo = False
    if unsafe == 'smtp': school.smtp_host = 'mail.example.invalid'
    if unsafe == 'notifications': school.feature_flags['email_notifications_enabled'] = True
    if unsafe == 'payment': school.stripe_customer_id = 'cus_real'
    school.save()
    with override_settings(PORTAL_DEPLOYMENT_ENV='production' if unsafe == 'production' else 'demo'):
        with pytest.raises(CommandError):
            call_command('prepare_school_review', school=SLUG,
                admin_username='missing-owner' if unsafe == 'foreign-owner' else 'sbmc_review_admin',
                enable_group_classes=True)
    assert not SchedulingProfile.objects.filter(school=school).exists()


def test_group_class_enablement_is_explicit_repeatable_and_dry_run_safe(mailoutbox):
    school = seed()
    prepare()
    profile = SchedulingProfile.objects.get(school=school)
    assert 'group_lessons' not in profile.capabilities and not profile.native_reservations_enabled
    prepare(enable_group_classes=True, dry_run=True)
    profile.refresh_from_db()
    assert 'group_lessons' not in profile.capabilities and not profile.native_reservations_enabled
    prepare(enable_group_classes=True)
    prepare(enable_group_classes=True)
    profile.refresh_from_db()
    assert {'lessons', 'workshops', 'reservations', 'group_lessons'} <= set(profile.capabilities)
    assert profile.native_reservations_enabled and not profile.workshop_notifications_enabled
    assert not profile.school.stripe_customer_id and not mailoutbox


def test_branded_preview_test_and_actual_delivery_match_without_template_rewrite(client, mailoutbox):
    from django.contrib.auth import get_user_model
    school = seed(); prepare(); school.refresh_from_db()
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    template = SchoolEmailTemplate.objects.get(school=school, name='Welcome to SBMC')
    saved = SchoolEmailTemplate.objects.filter(pk=template.pk).values().get()
    data = dict(name=template.name, subject='Hello', body='<p>Hi Maya</p>', is_active='on', action='preview')
    url = reverse('school_email_template_edit', args=[school.slug, template.pk])
    preview = client.post(url, data)
    assert preview.status_code == 200
    html = preview.json()['html']
    for expected in ['#193d8f', '#fdf5e7', '#f8a327', 'Manrope,Arial,sans-serif', 'Playfair']:
        assert expected in html
    note = '<p>Test email with sample details. Website and contact links use the destinations saved in your template.</p>'
    assert client.post(url, {**data, 'action':'send_test', 'test_recipient':'review@example.invalid'}).status_code == 400
    assert not send_admin_message(to_email='review@example.invalid', subject='Hello', message=data['body'],
        school_name=school.display_name, school=school, is_html=True)
    assert not mailoutbox
    school.feature_flags = {**school.feature_flags, 'email_notifications_enabled': True}
    school.save(update_fields=['feature_flags'])
    assert client.post(url, {**data, 'action':'send_test', 'test_recipient':'review@example.invalid'}).status_code == 200
    assert mailoutbox[0].alternatives[0].content == html.replace('</body>', note + '</body>')
    assert send_admin_message(to_email='review@example.invalid', subject='Hello', message=data['body'],
        school_name=school.display_name, school=school, is_html=True)
    assert mailoutbox[1].alternatives[0].content == html
    assert SchoolEmailTemplate.objects.filter(pk=template.pk).values().get() == saved
    assert client.get(workspace(school, 'branding')).status_code == 200


def test_style_fields_validate_and_old_posts_preserve_new_preferences():
    school = School(email_body_font='manrope', email_heading_font='playfair')
    data = dict(email_brand_name='School', email_brand_color='#123456', email_signoff='Thanks')
    form = EmailBrandForm(data, instance=school)
    assert form.is_valid() and form.instance.email_body_font == 'manrope'
    assert set(form.fields) == {'email_brand_name', 'email_brand_color', 'email_signoff', 'email_background_enabled'}
    for invalid in [{'email_body_font': 'Arial;display:none'}, {'email_text_color': 'red'},
                    {'email_logo_url':'http://insecure.example/logo.png'}]:
        assert not EmailBrandPresetForm({**data, **invalid}, instance=school).is_valid()
    html = presentation('<p>Hello</p>', {**brand(School()), 'branded':True,
        'body_font':'evil;display:none', 'background':'url(evil)', 'logo_url':'javascript:alert(1)'})[1]
    assert 'evil' not in html and 'javascript:' not in html
    assert 'Arial,sans-serif' in html and 'background:#f3f4f6' in html


def test_simple_background_preserves_theme_and_ignores_removed_controls(client):
    from django.contrib.auth import get_user_model
    school = seed(); prepare(); school.refresh_from_db()
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    saved = {key: getattr(school, key) for key in ('email_body_font', 'email_heading_font',
        'email_background_color', 'email_text_color', 'email_accent_color', 'email_logo_url')}
    data = dict(email_brand_name=school.email_brand_name, email_brand_color=school.email_brand_color,
        email_signoff=school.email_signoff, email_background_enabled='False', action='preview_brand',
        email_text_color='#ffffff', email_body_font='georgia', email_logo_url='https://example.invalid/unwanted.png')
    url = workspace(school, 'branding')
    response = client.post(url, data)
    assert response.status_code == 200 and 'background:#ffffff' in response.json()['html']
    school.refresh_from_db()
    assert school.email_background_enabled
    assert client.post(url, {**data, 'action':'save_brand'}).status_code == 302
    school.refresh_from_db()
    assert not school.email_background_enabled
    assert saved == {key:getattr(school, key) for key in saved}
    response = client.post(url, {**data, 'email_background_enabled':'True'})
    assert response.status_code == 200 and 'background:#fdf5e7' in response.json()['html']
    assert client.post(url, {**data, 'email_background_enabled':'invalid'}).status_code == 400


def test_clean_labels_and_empty_insert_group(client):
    from django.contrib.auth import get_user_model
    school = seed(); prepare(); school.refresh_from_db()
    assert school.display_name == 'South Bay Music Conservatory'
    assert not SchoolEmailTemplate.objects.filter(school=school, name__startswith='Sample').exists()
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    content = client.get(workspace(school, 'templates')).content.decode()
    assert '<div class="email-field-group">Custom fields</div>' not in content
    SchoolCustomToken.objects.create(school=school, key='teacher', label='Teacher')
    content = client.get(workspace(school, 'templates')).content.decode()
    assert '<div class="email-field-group">Custom fields</div>' in content


def test_review_schedule_uses_existing_school_shell_and_keeps_public_booking_off(client):
    from django.contrib.auth import get_user_model
    school = seed(); prepare()
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    response = client.get(reverse('scheduling:school_schedule', args=[school.slug]))
    assert response.status_code == 200
    assert b'admin/dashboard.css' in response.content
    assert b'Emily Moore' in response.content
    assert client.get(reverse('scheduling:school_public', args=[school.slug])).status_code == 404
