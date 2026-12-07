from io import StringIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse

from core.models import Lead, School, SchoolProgram, StudentTag, Submission
from core.services.config_loader import load_school_config
from core.views_broadcast import _build_audience
from scheduling.models import SchedulingProfile

pytestmark = pytest.mark.django_db
SLUG = 'south-bay-music-review'


def seed():
    with patch('core.management.commands.seed_configured_school_demo.assert_local_preview'):
        call_command('seed_configured_school_demo', school=SLUG, password='admin', stdout=StringIO())
    return School.objects.get(slug=SLUG)


def test_review_seed_is_isolated_idempotent_and_has_no_default_tags(mailoutbox):
    live = School.objects.create(slug='south-bay-music', is_demo=False, feature_flags={'broadcast_enabled': True})
    before = School.objects.filter(pk=live.pk).values().get()
    school = seed()
    assert school.is_demo and school.features.student_tags_enabled and school.features.broadcast_enabled
    assert not school.features.email_notifications_enabled
    assert not SchedulingProfile.objects.filter(school=school).exists()
    assert not StudentTag.objects.filter(school=school).exists()
    assert SchoolProgram.objects.filter(school=school).count() == 4
    records = Submission.objects.filter(school=school)
    assert records.count() == 24 and Lead.objects.filter(school=school).count() == 24
    assert len({(s.data['student_first_name'], s.data['student_last_name']) for s in records}) == 24
    assert all(s.data['guardian_email'].endswith('@example.invalid') for s in records)
    assert all('french_level' not in s.data and s.data['instrument'] == s.program.code for s in records)
    record = records.first()
    record.status = 'Archived'; record.save(update_fields=['status'])
    user = get_user_model().objects.get(username='sbmc_review_admin')
    user.set_password('reviewer-changed-password'); user.save(update_fields=['password'])
    seed()
    record.refresh_from_db(); user.refresh_from_db()
    assert record.status == 'Archived' and user.check_password('reviewer-changed-password')
    assert records.count() == 24
    assert School.objects.filter(pk=live.pk).values().get() == before
    assert not mailoutbox


def test_review_reuses_shared_tags_broadcast_and_contact_identity(client):
    school = seed()
    client.force_login(get_user_model().objects.get(username='sbmc_review_admin'))
    for name, template in [('school_submissions', 'school_admin/submissions.html'),
                           ('school_broadcast', 'school_admin/broadcast.html')]:
        result = client.get(reverse(name, args=[SLUG]))
        assert result.status_code == 200
        assert template in [t.name for t in result.templates]
        assert b'admin/dashboard.css' in result.content
    page = client.get(reverse('school_broadcast', args=[SLUG]))
    assert b'id="bc-contact-search"' in page.content
    assert b'demo/plushumi/assets/lucide.js' in page.content
    assert b'Undo exclusions' not in page.content and b'Find included recipients' not in page.content
    student = Submission.objects.get(school=school, data__demo_key='registration-0')
    tag = StudentTag.objects.create(school=school, name='Monday')
    student.tags.add(tag)
    recipients, _ = _build_audience(school, False, True, {}, {'tags':[tag.pk]})
    assert len(recipients) == 1
    assert recipients[0]['name'] == 'Jordan Morgan'
    assert recipients[0]['student_names'] == 'Avery Morgan'
    assert recipients[0]['email'] == 'avery.1@example.invalid'
    other = School.objects.create(slug='other-demo', is_demo=True, feature_flags={'broadcast_enabled':True, 'student_tags_enabled':True})
    assert client.get(reverse('school_broadcast', args=[other.slug])).status_code == 404


def test_review_configuration_cannot_provision_production():
    with override_settings(PORTAL_DEPLOYMENT_ENV='production'), pytest.raises(CommandError, match='demo review only'):
        call_command('provision_configured_school', school=SLUG, environment='production',
                     plan='custom', admin_username='review-owner', admin_email='owner@example.invalid')
    assert not School.objects.filter(slug=SLUG).exists()


def test_review_config_preserves_live_forms_and_external_trial_fallback():
    live = load_school_config('south-bay-music')
    review = load_school_config(SLUG)
    assert review.raw['admin'] == live.raw['admin']
    assert review.raw['branding'] == live.raw['branding']
    assert live.raw['leads']['redirect_url']
    assert review.raw['leads']['redirect_url'] == live.raw['leads']['redirect_url']
    assert review.raw['leads']['redirect_url_map'] == live.raw['leads']['redirect_url_map']
    assert not review.raw['leads']['confirmation_enabled']
    assert review.raw['provisioning']['demo_only'] is True


def test_review_can_be_provisioned_and_seeded_on_demo(monkeypatch, mailoutbox):
    monkeypatch.setenv('PONTORA_INITIAL_ADMIN_PASSWORD', 'Review-only-Random-47!')
    with override_settings(PORTAL_DEPLOYMENT_ENV='demo'):
        call_command('provision_configured_school', school=SLUG, environment='demo',
                     admin_username='hosted-review-owner', admin_email='owner@example.invalid', stdout=StringIO())
        call_command('seed_hosted_enrollment_demo', school=SLUG, stdout=StringIO())
    school = School.objects.get(slug=SLUG)
    assert school.is_demo and school.features.student_tags_enabled
    assert Submission.objects.filter(school=school).count() == 24
    assert not mailoutbox
