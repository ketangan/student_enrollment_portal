"""Real completion/persistence with only the remote Stripe response substituted."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import close_old_connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import DraftSubmission, Submission
from core.tests.factories import SchoolFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def application(settings):
    settings.IS_PROD = False
    settings.DEV_SKIP_PAYMENT = False
    school = SchoolFactory(slug='maplewood-learning', plan='pro',
        app_fee_stripe_public_key='pk_test_fake', app_fee_stripe_secret_key='sk_test_fake')
    draft = DraftSubmission.objects.create(school=school, form_key='multi', last_form_key='contact',
        data={'student_first_name': 'Ada', 'student_last_name': 'Test', 'contact_email': 'ada@example.invalid'})
    return school, draft


def route(school, draft, kind='confirm'):
    return reverse('apply_payment_' + kind, args=[school.slug, draft.token])


def assert_unsubmitted(draft):
    draft.refresh_from_db()
    assert draft.submitted_at is None
    assert not Submission.objects.filter(school=draft.school).exists()


def paid_intent(school, draft, intent_id='pi_owned', **changes):
    values = dict(id=intent_id, status='succeeded', amount=5000, amount_received=5000, currency='usd',
        metadata={'school_slug': school.slug, 'draft_token': draft.token, 'application_fee_cents': '5000'})
    return SimpleNamespace(**{**values, **changes})


@pytest.mark.parametrize('change', [
    {'id': 'pi_other'}, {'currency': 'eur'}, {'amount': 4900}, {'amount': 5100},
    {'amount_received': 4900}, {'amount_received': 5100}, {'amount': '5000'},
    {'amount_received': True}, {'metadata': None},
    {'metadata_field': ('school_slug', 'other-school')},
    {'metadata_field': ('draft_token', 'other-draft')},
    *[{'metadata_field': ('application_fee_cents', value)} for value in
      ['', '0', '-1', '50.00', 'invalid', '9' * 100, 5000, '５０００']],
])
def test_mismatched_or_malformed_payment_evidence_cannot_complete(client, application, monkeypatch, mailoutbox, change):
    school, draft = application
    intent = paid_intent(school, draft)
    for field, value in change.items():
        if field == 'metadata_field':
            intent.metadata[value[0]] = value[1]
        else:
            setattr(intent, field, value)
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', Mock(return_value=intent))
    response = client.get(route(school, draft), {'payment_intent': 'pi_owned', 'redirect_status': 'succeeded'})
    assert response.status_code == 200 and response.context['payment_error']
    assert_unsubmitted(draft)
    assert not mailoutbox


def test_intent_quote_is_set_by_server_and_survives_later_fee_change(client, application, monkeypatch):
    from copy import deepcopy
    from core.services.config_loader import load_school_config
    school, draft = application
    create = Mock(return_value=('client_secret', 'pi_owned'))
    monkeypatch.setattr('core.views_public.create_application_fee_intent', create)
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent',
        lambda **kwargs: paid_intent(school, draft, status='requires_payment_method', amount_received=0,
            client_secret='client_secret', metadata=create.call_args.kwargs['metadata']))
    response = client.get(reverse('apply_payment', args=[school.slug, draft.token]), {'amount': '1'})
    assert response.status_code == 200 and response.context['client_secret'] == 'client_secret'
    values = create.call_args.kwargs
    assert values['amount_cents'] == 5000
    assert values['metadata']['application_fee_cents'] == '5000'
    intent = paid_intent(school, draft, metadata=values['metadata'])
    config = deepcopy(load_school_config(school.slug))
    config.raw['application_fee']['amount'] = 75
    monkeypatch.setattr('core.views_public.load_school_config', lambda slug: config)
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', Mock(return_value=intent))
    assert client.get(route(school, draft), {'payment_intent': 'pi_owned'}).status_code == 302
    assert Submission.objects.get(school=school).payment_status == 'paid'


@pytest.mark.parametrize('amount', [5000, 4900])
def test_preexisting_intent_without_quote_must_match_configured_fee(client, application, monkeypatch, amount):
    school, draft = application
    intent = paid_intent(school, draft, amount=amount, amount_received=amount)
    del intent.metadata['application_fee_cents']
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', Mock(return_value=intent))
    response = client.get(route(school, draft), {'payment_intent': 'pi_owned'})
    if amount == 5000:
        assert response.status_code == 302
        assert Submission.objects.get(school=school).payment_status == 'paid'
    else:
        assert response.status_code == 200
        assert_unsubmitted(draft)


def test_preexisting_intent_without_quote_or_current_fee_is_rejected(application):
    from core.services.application_fee_validation import matches_application_fee
    school, draft = application
    intent = paid_intent(school, draft)
    del intent.metadata['application_fee_cents']
    assert not matches_application_fee(intent, payment_intent_id=intent.id, school_slug=school.slug,
                                       draft_token=draft.token, legacy_amount_cents=None)


@pytest.mark.parametrize('status', ['requires_payment_method', 'processing', 'canceled', 'requires_action'])
def test_redirect_query_cannot_claim_payment_succeeded(client, application, monkeypatch, status, mailoutbox):
    school, draft = application
    retrieve = Mock(return_value=SimpleNamespace(status=status))
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', retrieve)
    response = client.get(route(school, draft), {'payment_intent': 'pi_unpaid', 'redirect_status': 'succeeded'})
    assert response.status_code == 200 and response.context['payment_error']
    retrieve.assert_called_once_with(school=school, payment_intent_id='pi_unpaid')
    assert_unsubmitted(draft)
    assert len(mailoutbox) == 0


def test_provider_failure_then_retry_preserves_payment_evidence(client, application, monkeypatch, mailoutbox):
    school, draft = application
    retrieve = Mock(side_effect=[RuntimeError('Provider unavailable'), paid_intent(school, draft)])
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', retrieve)
    url = route(school, draft)
    assert client.get(url, {'payment_intent': 'pi_owned'}).status_code == 200
    assert_unsubmitted(draft)
    assert not mailoutbox
    assert client.get(url, {'payment_intent': 'pi_owned'}).status_code == 302
    saved = Submission.objects.get(school=school)
    assert (saved.payment_intent_id, saved.payment_status) == ('pi_owned', 'paid')
    draft.refresh_from_db()
    assert draft.submitted_at is not None
    initial_messages = len(mailoutbox)
    assert initial_messages == 2
    assert client.get(url, {'payment_intent': 'pi_different'}).status_code == 302
    saved.refresh_from_db()
    assert (saved.payment_intent_id, saved.payment_status) == ('pi_owned', 'paid')
    assert Submission.objects.filter(school=school).count() == 1
    assert len(mailoutbox) == initial_messages
    assert retrieve.call_count == 2


@pytest.mark.parametrize('state', ['missing-intent', 'expired', 'foreign-draft'])
def test_invalid_confirmation_never_calls_provider(client, application, monkeypatch, state):
    school, draft = application
    if state == 'expired':
        draft.token_expires_at = timezone.now() - timedelta(seconds=1)
        draft.save()
    if state == 'foreign-draft':
        draft.school = SchoolFactory()
        draft.save()
    retrieve = Mock(side_effect=AssertionError('Must not contact Stripe'))
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', retrieve)
    response = client.get(route(school, draft), {} if state == 'missing-intent' else {'payment_intent': 'pi_any'})
    assert response.status_code == {'missing-intent': 302, 'expired': 200, 'foreign-draft': 404}[state]
    if state == 'expired':
        assert 'apply_expired.html' in [t.name for t in response.templates]
    assert_unsubmitted(draft)
    retrieve.assert_not_called()


@pytest.mark.parametrize('production,enabled', [(False, False), (True, False), (True, True)])
def test_payment_bypass_is_disabled_in_production_even_with_conflicting_settings(client, application, settings, production, enabled):
    school, draft = application
    settings.IS_PROD = production
    settings.DEV_SKIP_PAYMENT = enabled
    assert client.post(route(school, draft, 'bypass')).status_code == 404
    assert_unsubmitted(draft)


@pytest.mark.parametrize('state', ['expired', 'foreign-draft'])
def test_dev_bypass_cannot_complete_invalid_draft(client, application, settings, state, mailoutbox):
    school, draft = application
    settings.DEV_SKIP_PAYMENT = True
    if state == 'expired':
        draft.token_expires_at = timezone.now() - timedelta(seconds=1)
    else:
        draft.school = SchoolFactory()
    draft.save()
    response = client.post(route(school, draft, 'bypass'))
    assert response.status_code == (200 if state == 'expired' else 404)
    if state == 'expired':
        assert 'apply_expired.html' in [t.name for t in response.templates]
    assert_unsubmitted(draft)
    assert not mailoutbox


def test_dev_bypass_is_post_only_and_never_records_paid(client, application, settings, mailoutbox):
    school, draft = application
    settings.DEV_SKIP_PAYMENT = True
    url = route(school, draft, 'bypass')
    assert client.get(url).status_code == 405
    assert_unsubmitted(draft)
    assert client.post(url).status_code == 302
    saved = Submission.objects.get(school=school)
    assert saved.payment_status == 'dev_bypass' and not saved.payment_intent_id
    assert len(mailoutbox) == 2
    assert client.post(url).status_code == 302
    assert Submission.objects.filter(school=school).count() == 1 and len(mailoutbox) == 2


def test_notification_failure_does_not_duplicate_paid_submission_on_retry(client, application, monkeypatch):
    school, draft = application
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', Mock(return_value=paid_intent(school, draft)))
    notify = Mock(side_effect=RuntimeError('Email unavailable'))
    monkeypatch.setattr('core.views_public.send_submission_notification_email', notify)
    url = route(school, draft)
    assert client.get(url, {'payment_intent': 'pi_owned'}).status_code == 302
    assert client.get(url, {'payment_intent': 'pi_owned'}).status_code == 302
    saved = Submission.objects.get(school=school)
    assert (saved.payment_status, saved.payment_intent_id) == ('paid', 'pi_owned')
    notify.assert_called_once()


@pytest.mark.django_db(transaction=True)
def test_concurrent_confirmation_creates_one_submission_and_one_email_pair(application, monkeypatch, mailoutbox):
    school, draft = application
    barrier = Barrier(2)
    def retrieve(**kwargs):
        barrier.wait(timeout=10)
        return paid_intent(school, draft, 'pi_same')
    monkeypatch.setattr('core.views_public.retrieve_application_fee_intent', retrieve)
    def confirm():
        close_old_connections()
        try:
            return Client().get(route(school, draft), {'payment_intent': 'pi_same'}).status_code
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(confirm) for _ in range(2)]
        assert [future.result(timeout=20) for future in futures] == [302, 302]
    saved = Submission.objects.get(school=school)
    assert (saved.payment_intent_id, saved.payment_status) == ('pi_same', 'paid')
    assert len(mailoutbox) == 2
