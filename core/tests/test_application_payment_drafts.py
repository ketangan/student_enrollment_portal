from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import DraftSubmission, Submission
from core.tests.test_application_payment_protections import (
    application, assert_unsubmitted, paid_intent, route,
)

pytestmark = pytest.mark.django_db


def payment_url(school, draft):
    return reverse("apply_payment", args=[school.slug, draft.token])


def pending_intent(school, draft, status="requires_payment_method"):
    draft.refresh_from_db()
    return paid_intent(school, draft, status=status, amount_received=0,
                      metadata=draft.payment_quote["metadata"], client_secret="test_secret")


@pytest.mark.parametrize("missing", ["public", "secret", "provider"])
def test_setup_failure_keeps_draft_and_sends_nothing(client, application, monkeypatch, mailoutbox, missing):
    school, draft = application
    if missing in ("public", "secret"):
        setattr(school, f"app_fee_stripe_{missing}_key", "")
        school.save()
    create = Mock(side_effect=RuntimeError("Unavailable"))
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    response = client.get(payment_url(school, draft))
    assert response.status_code == 200
    assert response.context["payment_error"]
    assert b">Retry</a>" in response.content
    assert_unsubmitted(draft)
    assert not mailoutbox
    if missing == "public":
        create.assert_not_called()


def test_refresh_reuses_same_intent_and_frozen_quote(client, application, monkeypatch):
    school, draft = application
    create = Mock(return_value=("test_secret", "pi_owned"))
    retrieve = Mock(side_effect=lambda **kwargs: pending_intent(school, draft))
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent", retrieve)
    url = payment_url(school, draft)
    assert client.get(url).context["client_secret"] == "test_secret"
    quote = DraftSubmission.objects.get(pk=draft.pk).payment_quote
    draft.data["student_first_name"] = "Changed"
    draft.save(update_fields=["data"])
    school.config_overrides = {"application_fee": {"amount": 75}}
    school.save()
    response = client.get(url)
    assert response.context["client_secret"] == "test_secret"
    assert response.context["fee_cfg"]["amount"] == 50
    create.assert_called_once()
    assert create.call_args.kwargs["idempotency_key"] == quote["idempotency_key"]
    assert_unsubmitted(draft)


def test_existing_payment_survives_form_removal(client, application, monkeypatch):
    from core.services.config_loader import SchoolConfig

    school, draft = application
    create = Mock(return_value=("test_secret", "pi_owned"))
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent",
                        lambda **kwargs: pending_intent(school, draft))
    url = payment_url(school, draft)
    assert client.get(url).context["client_secret"] == "test_secret"
    config = SchoolConfig({"school": {"slug": school.slug}})
    monkeypatch.setattr("core.views_public.load_school_config", lambda slug: config)
    assert client.get(reverse("apply", args=[school.slug])).status_code == 404
    resume = client.get(reverse("apply_resume", args=[school.slug, draft.token]))
    assert resume.status_code == 200 and url.encode() in resume.content
    create.assert_called_once()
    assert client.get(url).context["client_secret"] == "test_secret"
    create.assert_called_once()
    intent = paid_intent(school, draft, livemode=False)
    event = {"id": "evt_paid", "livemode": False, "type": "payment_intent.succeeded",
             "data": {"object": vars(intent)}}
    monkeypatch.setattr("core.views_payment_events.construct_application_fee_event", lambda *args: event)
    monkeypatch.setattr("core.services.billing_stripe.retrieve_application_fee_intent", lambda **kwargs: intent)
    webhook = reverse("application_payment_webhook", args=[school.slug])
    for _ in range(2):
        assert client.post(webhook, data="{}", content_type="application/json").status_code == 200
    saved = Submission.objects.get(school=school)
    assert saved.data == draft.data and saved.payment_status == "paid"


def test_lost_creation_response_reuses_identical_request(client, application, monkeypatch):
    school, draft = application
    create = Mock(side_effect=[TimeoutError(), ("test_secret", "pi_owned")])
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent",
                        lambda **kwargs: pending_intent(school, draft))
    url = payment_url(school, draft)
    assert client.get(url).context["payment_error"]
    assert client.get(url).context["client_secret"] == "test_secret"
    assert create.call_args_list[0] == create.call_args_list[1]
    assert_unsubmitted(draft)


def test_old_ambiguous_attempt_never_creates_another_charge(client, application, monkeypatch):
    from hashlib import sha256
    school, draft = application
    draft.payment_quote = {"amount_cents": 5000, "metadata": {}, "idempotency_key": "old",
                           "account_key_fingerprint": sha256(school.app_fee_stripe_secret_key.encode()).hexdigest(),
                           "started_at": (timezone.now() - timedelta(days=2)).isoformat()}
    draft.save()
    create = Mock()
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    assert client.get(payment_url(school, draft)).context["payment_error"]
    create.assert_not_called()
    assert_unsubmitted(draft)


def test_account_change_cannot_retry_ambiguous_charge_on_another_account(client, application, monkeypatch):
    school, draft = application
    create = Mock(side_effect=TimeoutError())
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    url = payment_url(school, draft)
    assert client.get(url).context["payment_error"]
    school.app_fee_stripe_secret_key = "sk_test_changed"
    school.save()
    assert client.get(url).context["payment_error"]
    create.assert_called_once()
    assert_unsubmitted(draft)


def test_processing_payment_can_be_checked_then_completed_once(client, application, monkeypatch, mailoutbox):
    school, draft = application
    create = Mock(return_value=("test_secret", "pi_owned"))
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent",
                        lambda **kwargs: pending_intent(school, draft, "processing"))
    url = payment_url(school, draft)
    response = client.get(url)
    assert response.context["payment_pending"]
    assert not response.context["client_secret"]
    assert b"Check payment" in response.content
    assert_unsubmitted(draft)
    assert not mailoutbox
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent", lambda **kwargs: paid_intent(school, draft))
    assert client.get(url).status_code == 302
    assert client.get(url).status_code == 302
    create.assert_called_once()
    assert Submission.objects.get(school=school).payment_status == "paid"
    assert len(mailoutbox) == 2


@pytest.mark.parametrize("fee", [
    {"enabled": False},
    {"enabled": True, "amount": 50, "waived_for_forms": ["contact"]},
])
def test_explicit_free_or_waived_policy_completes_without_provider(client, application, monkeypatch, fee):
    from core.services.config_loader import load_school_config
    school, draft = application
    config = load_school_config(school.slug)
    config.raw["application_fee"] = fee
    monkeypatch.setattr("core.views_public.load_school_config", lambda slug: config)
    create = Mock()
    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    assert client.get(payment_url(school, draft)).status_code == 302
    assert Submission.objects.get(school=school).payment_status == ("waived" if fee["enabled"] else "")
    create.assert_not_called()


def test_tracked_quote_cannot_be_replaced_by_another_successful_intent(client, application, monkeypatch):
    school, draft = application
    draft.payment_intent_id = "pi_owned"
    draft.payment_quote = {"amount_cents": 5000}
    draft.save()
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent",
                        lambda **kwargs: paid_intent(school, draft, intent_id="pi_other"))
    assert client.get(route(school, draft), {"payment_intent": "pi_other"}).status_code == 200
    assert_unsubmitted(draft)


@pytest.mark.parametrize("response_lost", [False, True])
def test_webhook_completes_tracked_payment_after_browser_closes(client, application, monkeypatch, mailoutbox, response_lost):
    school, draft = application
    draft.payment_intent_id = None if response_lost else "pi_owned"
    draft.payment_quote = {"amount_cents": 5000}
    draft.token_expires_at = timezone.now() - timedelta(days=1)
    draft.save()
    intent = paid_intent(school, draft, livemode=False)
    event = {"id": "evt_paid", "livemode": False, "type": "payment_intent.succeeded",
             "data": {"object": vars(intent)}}
    monkeypatch.setattr("core.views_payment_events.construct_application_fee_event", lambda *args: event)
    monkeypatch.setattr("core.services.billing_stripe.retrieve_application_fee_intent", lambda **kwargs: intent)
    url = reverse("application_payment_webhook", args=[school.slug])
    assert client.post(url, data="{}", content_type="application/json").status_code == 200
    assert client.post(url, data="{}", content_type="application/json").status_code == 200
    saved = Submission.objects.get(school=school)
    assert (saved.payment_status, saved.payment_intent_id) == ("paid", "pi_owned")
    assert len(mailoutbox) == 2


@pytest.mark.parametrize("change", [{"amount_received": 1}, {"currency": "eur"},
                                    {"status": "processing"}, {"id": "pi_other"}])
def test_webhook_retrieves_and_rejects_bad_payment_evidence(client, application, monkeypatch, change):
    school, draft = application
    draft.payment_intent_id = "pi_owned"
    draft.payment_quote = {"amount_cents": 5000}
    draft.save()
    event = {"id": "evt_paid", "livemode": False, "type": "payment_intent.succeeded",
             "data": {"object": vars(paid_intent(school, draft, livemode=False))}}
    monkeypatch.setattr("core.views_payment_events.construct_application_fee_event", lambda *args: event)
    monkeypatch.setattr("core.services.billing_stripe.retrieve_application_fee_intent",
                        lambda **kwargs: paid_intent(school, draft, **change))
    url = reverse("application_payment_webhook", args=[school.slug])
    assert client.post(url, data="{}", content_type="application/json").status_code == 400
    assert_unsubmitted(draft)


def test_payment_webhook_preserves_existing_admission_gate(client, application, monkeypatch, settings):
    from core.models import PaymentNotification
    from scheduling.models import AdmissionPolicy, SchedulingProfile
    settings.PAYMENT_ALERT_TEST_EVENTS = True
    school, draft = application
    policy = AdmissionPolicy.objects.create(profile=SchedulingProfile.objects.create(school=school), enabled=True)
    draft.payment_intent_id = "pi_owned"
    draft.payment_quote = {"amount_cents": 5000}
    draft.save()
    intent = paid_intent(school, draft, livemode=False)
    event = {"id": "evt_paid", "livemode": False, "type": "payment_intent.succeeded",
             "data": {"object": vars(intent)}}
    monkeypatch.setattr("core.views_payment_events.construct_application_fee_event", lambda *args: event)
    monkeypatch.setattr("core.services.billing_stripe.retrieve_application_fee_intent", lambda **kwargs: intent)
    url = reverse("application_payment_webhook", args=[school.slug])
    for _ in range(2):
        assert client.post(url, data="{}", content_type="application/json").status_code == 400
    assert_unsubmitted(draft)
    assert draft.payment_intent_id == "pi_owned" and draft.payment_quote["amount_cents"] == 5000
    assert PaymentNotification.objects.filter(school=school).count() == 1

    policy.enabled = False
    policy.save(update_fields=["enabled"])
    for _ in range(2):
        assert client.post(url, data="{}", content_type="application/json").status_code == 200
    assert Submission.objects.get(school=school).payment_intent_id == "pi_owned"
    assert PaymentNotification.objects.filter(school=school).count() == 1


def test_paid_amount_must_match_stored_quote_on_retry(client, application, monkeypatch):
    school, draft = application
    draft.payment_intent_id = "pi_owned"
    draft.payment_quote = {"amount_cents": 6000, "metadata": {}}
    draft.save()
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent", lambda **kwargs: paid_intent(school, draft))
    response = client.get(payment_url(school, draft))
    assert response.context["payment_error"]
    assert_unsubmitted(draft)


def test_dev_bypass_cannot_skip_existing_payment_attempt(client, application, settings):
    school, draft = application
    settings.DEV_SKIP_PAYMENT = True
    draft.payment_quote = {"amount_cents": 5000}
    draft.save()
    response = client.post(route(school, draft, "bypass"))
    assert response.status_code == 302
    assert response["Location"] == payment_url(school, draft)
    assert_unsubmitted(draft)


@pytest.mark.django_db(transaction=True)
def test_concurrent_payment_pages_use_one_idempotency_key(application, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections
    from django.test import Client

    school, draft = application
    barrier = Barrier(2)
    requests = []

    def create(**kwargs):
        requests.append(kwargs)
        barrier.wait(timeout=10)
        return "test_secret", "pi_owned"

    def retrieve(**kwargs):
        saved = DraftSubmission.objects.get(pk=draft.pk)
        return paid_intent(school, saved, status="requires_payment_method", amount_received=0,
                          metadata=saved.payment_quote["metadata"], client_secret="test_secret")

    monkeypatch.setattr("core.views_public.create_application_fee_intent", create)
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent", retrieve)

    def visit():
        close_old_connections()
        try:
            return Client().get(payment_url(school, draft)).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: visit(), range(2))) == [200, 200]
    assert len(requests) == 2 and requests[0] == requests[1]
    draft.refresh_from_db()
    assert draft.payment_intent_id == "pi_owned"
    assert_unsubmitted(draft)


def test_provider_receives_idempotency_key(application, monkeypatch):
    import stripe
    from core.services.billing_stripe import create_application_fee_intent
    school, draft = application
    create = Mock(return_value=SimpleNamespace(client_secret="secret", id="pi_owned"))
    monkeypatch.setattr(stripe.PaymentIntent, "create", create)
    create_application_fee_intent(school=school, amount_cents=5000, idempotency_key="attempt-key")
    assert create.call_args.kwargs["idempotency_key"] == "attempt-key"
    assert create.call_args.kwargs["api_key"] == school.app_fee_stripe_secret_key


def test_stale_request_cannot_start_payment_after_submission(application):
    from core.services.application_payment_attempts import prepare_attempt
    school, draft = application
    DraftSubmission.objects.filter(pk=draft.pk).update(submitted_at=timezone.now())
    with pytest.raises(ValueError, match="already been submitted"):
        prepare_attempt(draft, school=school, amount_cents=5000, metadata={})
    draft.refresh_from_db()
    assert draft.payment_quote == {} and draft.payment_intent_id is None


def test_separate_paid_drafts_do_not_discard_payment_evidence(client, application, monkeypatch):
    school, draft = application
    older = Submission.objects.create(school=school, form_key=draft.form_key, data=draft.data,
                                      payment_status="paid", payment_intent_id="pi_earlier")
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent", lambda **kwargs: paid_intent(school, draft))
    assert client.get(route(school, draft), {"payment_intent": "pi_owned"}).status_code == 302
    assert set(Submission.objects.filter(school=school).values_list("payment_intent_id", flat=True)) == {"pi_earlier", "pi_owned"}
    older.refresh_from_db()
    assert older.payment_status == "paid" and older.payment_intent_id == "pi_earlier"


def test_completion_failure_is_not_reported_as_a_payment_failure(client, application, monkeypatch):
    school, draft = application
    draft.payment_intent_id = "pi_owned"
    draft.payment_quote = {"amount_cents": 5000}
    draft.save()
    monkeypatch.setattr("core.views_public.retrieve_application_fee_intent", lambda **kwargs: paid_intent(school, draft))
    monkeypatch.setattr("core.views_public._complete_submission_from_draft", Mock(side_effect=RuntimeError("Completion failed")))
    with pytest.raises(RuntimeError, match="Completion failed"):
        client.get(payment_url(school, draft))
