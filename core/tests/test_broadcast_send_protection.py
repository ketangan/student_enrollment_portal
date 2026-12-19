from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.db import close_old_connections
from django.db.models.query import QuerySet
from django.http import Http404
from django.test import RequestFactory
from django.urls import reverse

from core.models import BroadcastMessage, BroadcastRecipient
from core.tests.factories import SchoolFactory, UserFactory
from core.tests.test_broadcast_tags import audience, compose
from core.views_broadcast import _build_audience, _do_send, _reserve_broadcast


def prepared(client, audience):
    school, monday, *_ = audience
    compose(client, school, [monday])
    url = reverse("school_broadcast_preview", args=[school.slug])
    preview = client.get(url)
    return school, url, deepcopy(client.session["broadcast_draft"]), preview.context["preview_token"]


def restore_draft(client, draft):
    session = client.session
    session["broadcast_draft"] = deepcopy(draft)
    session.save()


@pytest.mark.parametrize("flag", ["email_notifications_enabled", "broadcast_enabled"])
def test_protected_send_stops_between_recipients_without_replaying(client, audience, flag):
    school, url, draft, token = prepared(client, audience)
    original = school.feature_flags

    def stop(**kwargs):
        school.feature_flags = {**original, flag: False}
        school.save(update_fields=["feature_flags"])
        return True

    with patch("core.views_broadcast.send_admin_message", side_effect=stop) as send:
        client.post(url, {"preview_token": token})
        school.feature_flags = original
        school.save(update_fields=["feature_flags"])
        restore_draft(client, draft)
        client.post(url, {"preview_token": token})
    assert send.call_count == 1
    bm = BroadcastMessage.objects.get()
    assert bm.delivery_state == "review" and bm.sent_count == 1
    assert list(bm.recipients.order_by("pk").values_list("status", flat=True)) == ["sent", "pending"]


@pytest.mark.parametrize("flag", ["broadcast_enabled", "leads_enabled", "email_notifications_enabled"])
def test_recheck_before_transport(client, audience, mailoutbox, flag):
    school, monday, *_ = audience
    school.feature_flags["leads_enabled"] = True
    school.save(update_fields=["feature_flags"])
    compose(client, school, [monday], extra_emails=["other@example.invalid"])
    url = reverse("school_broadcast_preview", args=[school.slug])
    token = client.get(url).context["preview_token"]

    def stop(_school):
        school.feature_flags[flag] = False
        school.save(update_fields=["feature_flags"])

    with patch("core.services.notifications.get_school_email_connection", side_effect=stop) as prepare:
        client.post(url, {"preview_token": token})
    prepare.assert_called_once()
    assert not mailoutbox
    assert BroadcastMessage.objects.get().delivery_state == "review"


@pytest.mark.parametrize("platform", [False, True])
def test_sender_losing_authority_during_preparation_stops_delivery(client, audience, mailoutbox, platform):
    from core.tests.factories import SchoolAdminMembershipFactory
    school = audience[0]
    if platform:
        revoke = get_user_model().objects.filter(is_superuser=True)
    else:
        membership = SchoolAdminMembershipFactory(school=school, role="editor")
        client.force_login(membership.user)
        revoke = school.admin_memberships.filter(pk=membership.pk)
    _, url, _, token = prepared(client, audience)
    def deactivate(_school):
        revoke.update(is_active=False)

    with patch("core.services.notifications.get_school_email_connection", side_effect=deactivate):
        client.post(url, {"preview_token": token})
    assert not mailoutbox
    assert BroadcastMessage.objects.get().delivery_state == "review"


def test_stale_session_repeated_send_does_not_resend(client, audience):
    school, url, draft, token = prepared(client, audience)
    with patch("core.views_broadcast.send_admin_message", return_value=True) as send:
        client.post(url, {"preview_token": token})
        restore_draft(client, draft)
        response = client.post(url, {"preview_token": token}, follow=True)
    assert send.call_count == 2
    assert BroadcastMessage.objects.count() == 1
    bm = BroadcastMessage.objects.get()
    assert bm.delivery_state == "complete" and bm.sent_count == 2
    assert bm.recipients.filter(status="sent").count() == 2
    assert b"no additional emails were sent" in response.content
    # A deliberately composed new broadcast is a distinct send, not blocked forever.
    compose(client, school, [audience[1]])
    assert client.session["broadcast_draft"]["send_key"] != draft["send_key"]


@pytest.mark.parametrize("failure", [False, RuntimeError("connection lost"), SystemExit("worker stopped")])
def test_uncertain_delivery_is_recorded_before_send_and_never_retried(client, audience, failure):
    school, url, draft, token = prepared(client, audience)
    def uncertain(**kwargs):
        assert BroadcastMessage.objects.get().delivery_state == "started"
        assert BroadcastRecipient.objects.filter(status="unconfirmed").count() == 1
        if isinstance(failure, BaseException):
            raise failure
        return failure
    with patch("core.views_broadcast.send_admin_message", side_effect=uncertain) as send:
        if isinstance(failure, SystemExit):
            with pytest.raises(SystemExit):
                client.post(url, {"preview_token": token})
        else:
            client.post(url, {"preview_token": token})
        restore_draft(client, draft)
        client.post(url, {"preview_token": token})
    assert send.call_count == 1
    assert list(BroadcastRecipient.objects.order_by("pk").values_list("status", flat=True)) == ["unconfirmed", "pending"]
    history = client.get(reverse("school_broadcast", args=[school.slug]), {"tab": "sent"})
    assert b"Delivery unconfirmed" in history.content
    assert b"Not attempted" in history.content
    assert b"will not retry automatically" in history.content


def test_partial_send_preserves_confirmed_outcomes(client, audience):
    school, url, draft, token = prepared(client, audience)
    with patch("core.views_broadcast.send_admin_message", side_effect=[True, False]) as send:
        client.post(url, {"preview_token": token})
        restore_draft(client, draft)
        client.post(url, {"preview_token": token})
    assert send.call_count == 2
    bm = BroadcastMessage.objects.get()
    assert bm.sent_count == 1 and bm.delivery_state == "review"
    assert list(bm.recipients.order_by("pk").values_list("status", flat=True)) == ["sent", "unconfirmed"]


def test_outcome_write_failure_never_repeats_accepted_email(client, audience):
    _, url, draft, token = prepared(client, audience)
    original_update = QuerySet.update
    def update(queryset, **kwargs):
        if queryset.model is BroadcastRecipient and kwargs.get("status") == "sent":
            raise RuntimeError("database unavailable after SMTP accepted message")
        return original_update(queryset, **kwargs)
    with patch("core.views_broadcast.send_admin_message", return_value=True) as send:
        with patch.object(QuerySet, "update", update):
            with pytest.raises(RuntimeError):
                client.post(url, {"preview_token": token})
        restore_draft(client, draft)
        client.post(url, {"preview_token": token})
    assert send.call_count == 1
    assert BroadcastMessage.objects.get().sent_count == 0
    assert list(BroadcastRecipient.objects.order_by("pk").values_list("status", flat=True)) == ["unconfirmed", "pending"]


def test_no_delivery_when_reservation_audit_fails(client, audience):
    _, url, _, token = prepared(client, audience)
    with patch("core.views_broadcast.log_admin_audit", side_effect=RuntimeError("audit unavailable")), patch("core.views_broadcast.send_admin_message") as send:
        with pytest.raises(RuntimeError):
            client.post(url, {"preview_token": token})
    send.assert_not_called()
    assert not BroadcastMessage.objects.exists()


def request_for(user, draft):
    request = RequestFactory().post("/broadcast/preview/")
    request.user = user
    request.session = {"broadcast_draft": deepcopy(draft)}
    request._messages = FallbackStorage(request)
    return request


@pytest.mark.django_db(transaction=True)
def test_concurrent_requests_admit_one_sender(client, audience):
    school, _, draft, _ = prepared(client, audience)
    user_id = client.session["_auth_user_id"]
    recipients, skipped = _build_audience(school, False, True, {}, draft["submissions_filter"])
    barrier = Barrier(2)
    def deliver():
        close_old_connections()
        try:
            user = get_user_model().objects.get(pk=user_id)
            request = request_for(user, draft)
            barrier.wait(timeout=10)
            return _do_send(request, school, deepcopy(draft), school.slug, recipients, skipped).status_code
        finally:
            close_old_connections()
    with patch("core.views_broadcast.send_admin_message", return_value=True) as send:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: deliver(), range(2)))
    assert results == [302, 302]
    assert send.call_count == 2
    assert BroadcastMessage.objects.count() == 1
    assert BroadcastMessage.objects.get().sent_count == 2


def test_send_key_cannot_be_reused_by_other_school_or_staff(client, audience):
    school, _, draft, _ = prepared(client, audience)
    user = get_user_model().objects.get(pk=client.session["_auth_user_id"])
    request = request_for(user, draft)
    _reserve_broadcast(request, school, draft, [], 0)
    with pytest.raises(Http404):
        _reserve_broadcast(request, SchoolFactory(), draft, [], 0)
    with pytest.raises(Http404):
        _reserve_broadcast(request_for(UserFactory(), draft), school, draft, [], 0)
