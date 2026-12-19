import os
from types import SimpleNamespace

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from core.models import DraftSubmission, SchoolEmailTemplate, Submission
from core.tests.factories import SchoolFactory, SchoolAdminMembershipFactory
from testing.browser import assert_fits, db_call, sign_in

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(os.environ.get('PONTORA_BROWSER_QA') != '1', reason='Browser stage')]


@pytest.mark.parametrize('width', [1440, 390])
def test_legacy_editor_saves_the_visible_message(live_server, browser_page, width):
    def seed():
        school = SchoolFactory(feature_flags={'enable_email_branding': False})
        return school, SchoolAdminMembershipFactory(school=school, role='owner').user
    school, user = db_call(seed)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    sign_in(page, live_server, user)
    page.goto(live_server.url + reverse('school_email_template_create', args=[school.slug]))
    page.locator('#id_name').fill('Browser message')
    page.locator('#id_subject').fill('Hello {{first_name}}')
    page.locator('#body-editor').fill('The message typed by staff.')
    assert_fits(page)
    page.get_by_role('button', name='Save Template', exact=True).tap()
    expect(page).to_have_url(live_server.url + reverse('school_settings', args=[school.slug]))
    template = db_call(lambda: SchoolEmailTemplate.objects.get(school=school, name='Browser message'))
    assert 'The message typed by staff.' in template.body
    page.goto(live_server.url + reverse('school_email_template_edit', args=[school.slug, template.pk]))
    expect(page.locator('#body-editor')).to_contain_text('The message typed by staff.')
    page.locator('#body-editor').fill('Changed message.')
    page.get_by_role('button', name='Save Changes', exact=True).tap()
    expect(page).to_have_url(live_server.url + reverse('school_settings', args=[school.slug]))
    assert 'Changed message.' in db_call(lambda: SchoolEmailTemplate.objects.get(pk=template.pk).body)


@pytest.mark.parametrize('width', [1440, 390])
def test_invalid_payment_shows_error_without_completing(live_server, browser_page, monkeypatch, width):
    def seed():
        school = SchoolFactory(slug='maplewood-learning', plan='pro')
        return school, DraftSubmission.objects.create(school=school, data={'contact_email': 'parent@example.invalid'})
    school, draft = db_call(seed)
    intent = SimpleNamespace(id='pi_wrong', status='succeeded', amount=5000, amount_received=5000,
        currency='usd', metadata={'school_slug': school.slug, 'draft_token': 'different-draft'})
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', lambda **kwargs: intent)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(live_server.url + reverse('apply_payment_confirm', args=[school.slug, draft.token]) + '?payment_intent=pi_wrong')
    expect(page.get_by_text('Payment was not completed. Please try again.', exact=True)).to_be_visible()
    assert_fits(page)
    assert not db_call(lambda: Submission.objects.filter(school=school).exists())
    assert db_call(lambda: DraftSubmission.objects.get(pk=draft.pk).submitted_at) is None


@pytest.mark.parametrize('width', [1440, 390])
def test_intake_closed_payment_review(live_server, browser_page, monkeypatch, width):
    from core.services.config_loader import SchoolConfig
    school = db_call(lambda: SchoolFactory(plan='pro', program_field_key='program'))
    config = SchoolConfig({'school': {'slug': school.slug, 'display_name': 'Test school'},
        'form': {'sections': [{'fields': [{'key': 'program', 'type': 'text'}]}]}})
    monkeypatch.setattr('core.views_public.load_school_config', lambda slug: config)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    for suffix in ('', '?embed=1'):
        assert page.goto(live_server.url + reverse('apply', args=[school.slug]) + suffix).ok
        expect(page.get_by_text('No programs are currently available', exact=False)).to_be_visible()
        expect(page.locator('form[method=post]')).to_have_count(0)
        assert_fits(page)
    page.screenshot(path=f'test-results/browser/unavailable-embed-{width}.png', full_page=True)
    config.raw.pop('form')
    draft = db_call(lambda: DraftSubmission.objects.create(school=school, payment_quote={'amount_cents': 2500}))
    assert page.goto(live_server.url + reverse('apply_resume', args=[school.slug, draft.token])).ok
    review = page.get_by_role('link', name='Review payment')
    expect(review).to_have_attribute('href', reverse('apply_payment', args=[school.slug, draft.token]))
    assert_fits(page)
    page.screenshot(path=f'test-results/browser/payment-review-{width}.png', full_page=True)


@pytest.mark.parametrize('width', [1440, 390])
def test_payment_retry_preserves_draft_then_confirms(live_server, browser_page, monkeypatch, settings, width):
    settings.DEV_SKIP_PAYMENT = False

    def seed():
        school = SchoolFactory(slug='maplewood-learning', plan='pro',
            app_fee_stripe_public_key='pk_test_fake', app_fee_stripe_secret_key='sk_test_fake')
        return school, DraftSubmission.objects.create(school=school,
            data={'student_first_name': 'Ada', 'contact_email': 'parent@example.invalid'})

    school, draft = db_call(seed)
    monkeypatch.setattr('core.views_public.create_application_fee_intent',
                        lambda **kwargs: ('secret', 'pi_browser'))
    state = {'status': 'unavailable'}

    def retrieve(**kwargs):
        if state['status'] == 'unavailable':
            raise TimeoutError('Temporary outage')
        saved = DraftSubmission.objects.get(pk=draft.pk)
        return SimpleNamespace(id='pi_browser', status=state['status'], amount=5000,
            amount_received=5000 if state['status'] == 'succeeded' else 0, currency='usd',
            metadata=saved.payment_quote['metadata'])

    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', retrieve)
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(live_server.url + reverse('apply_payment', args=[school.slug, draft.token]))
    expect(page.get_by_text("We couldn't confirm your payment.", exact=False)).to_be_visible()
    assert_fits(page)
    retry = page.get_by_role('link', name='Retry', exact=True)
    assert retry.bounding_box()['height'] >= 44
    page.screenshot(path=f'test-results/browser/application-payment-error-{width}.png', full_page=True)
    state['status'] = 'processing'
    retry.tap()
    expect(page.get_by_text('Your payment is processing.', exact=False)).to_be_visible()
    assert_fits(page)
    assert not db_call(lambda: Submission.objects.filter(school=school).exists())
    page.screenshot(path=f'test-results/browser/application-payment-pending-{width}.png', full_page=True)
    state['status'] = 'succeeded'
    page.get_by_role('link', name='Check payment', exact=True).tap()
    expect(page).to_have_url(live_server.url + reverse('apply_success', args=[school.slug]), timeout=10000)
    assert db_call(lambda: Submission.objects.get(school=school).payment_status) == 'paid'
