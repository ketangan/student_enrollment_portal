"""Test-only hosted checkout double. This URL configuration is never mounted by Pontora."""
from uuid import uuid4

import pytest
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect
from django.test import Client
from django.urls import path
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from config.urls import urlpatterns as site_urls
from core.payments import checkout
from core.payments.models import PaymentAttempt
from scheduling.tests.test_checkout import post_event, session_for
from .test_standalone_payments import event


def decline(attempt):
    data = event(attempt)
    data["type"] = "payment_intent.payment_failed"
    data["created"] = int(timezone.now().timestamp())
    data["data"]["object"].update(id="pi_" + uuid4().hex, amount=attempt.amount_cents, livemode=False)
    return data


@require_http_methods(["GET", "POST"])
def simulate(request, pk):
    from django.conf import settings
    attempt = get_object_or_404(PaymentAttempt, public_id=pk, order__purpose="payment_request")
    if request.method == "GET":
        return HttpResponse(
            '<title>Simulated checkout</title><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<h1>Simulated checkout</h1><form method="post">'
            f'<input type="hidden" name="csrfmiddlewaretoken" value="{get_token(request)}">'
            '<button name="result" value="pay">Simulate payment</button>'
            '<button name="result" value="decline">Simulate decline</button>'
            '<button name="result" value="cancel">Leave checkout</button>'
            '<button name="result" value="delay">Return before confirmation</button></form>')
    outcome = request.POST["result"]
    if outcome not in ("delay", "cancel"):
        evidence = event(attempt) if outcome == "pay" else decline(attempt)
        assert post_event(Client(), settings, evidence).status_code == 200
    return redirect(attempt.cancel_url if outcome == "cancel" else attempt.success_url)


urlpatterns = [path("simulator/<uuid:pk>/", simulate), *site_urls]


def request_session(attempt):
    session = session_for(attempt)
    session["metadata"]["purpose"] = "payment_request"
    return session


def session_response(*, params, options):
    attempt = PaymentAttempt.objects.get(public_id=params["metadata"]["payment_attempt"])
    session = session_for(attempt)
    session["metadata"] = params["metadata"]
    return session


@pytest.fixture
def simulator(studio, settings, monkeypatch, live_server):
    settings.ROOT_URLCONF = __name__
    settings.DEMO_BASE_URL = settings.APP_BASE_URL = live_server.url
    actor, school, api = studio
    api.checkout.sessions.create.side_effect = session_response
    api.checkout.sessions.retrieve.side_effect = lambda session_id: request_session(
        PaymentAttempt.objects.get(provider_session=session_id))
    original = checkout.open_checkout

    def open_local(attempt):
        destination = original(attempt)
        if not destination:
            return ""
        assert destination == session_for(attempt)["url"]
        return f"/simulator/{attempt.public_id}/"

    monkeypatch.setattr(checkout, "open_checkout", open_local)
    return actor, school, api
