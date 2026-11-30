from unittest.mock import patch
from html.parser import HTMLParser
import uuid

import pytest
from django.test import Client
from django.urls import reverse

from core.models import School
from scheduling import messaging as msg, appointments as ap
from scheduling.message_forms import MessageSettingsForm
from scheduling.message_models import BookingMessage
from scheduling.models import SchedulingMembership, SchedulingProfile
from scheduling.tests.test_messaging import enabled, capture
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer, booked

pytestmark = pytest.mark.django_db


def route(profile,name,**extra):
    return reverse("scheduling:"+name,kwargs={"school_slug":profile.school.slug,**extra})


class PreviewFrame(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag == 'iframe':
            self.frame = dict(attrs)


def rendered_preview(response):
    parser = PreviewFrame()
    parser.feed(response.content.decode())
    assert parser.frame['sandbox'] == ''
    return parser.frame['srcdoc']


def test_inbox_owner_settings_process_and_stale_edit(enabled,booking_member,booking_user,client,mailoutbox):
    client.force_login(booking_user)
    url=route(enabled,"messages")
    response=client.get(url)
    assert response.status_code==200 and b"No confirmation messages yet" in response.content
    assert "no-store" in response["Cache-Control"]
    revision=response.context["settings_form"].fields["edit_revision"].initial
    assert client.post(url,{"action":"settings","edit_revision":revision}).status_code==302
    assert client.post(url,{"action":"settings","edit_revision":revision,"message_preview_enabled":"on"}).status_code==400
    enabled.refresh_from_db();assert not enabled.message_preview_enabled
    item=capture(enabled)
    fresh=client.get(url).context["settings_form"].fields["edit_revision"].initial
    client.post(url,{"action":"settings","edit_revision":fresh,"message_preview_enabled":"on"})
    item.refresh_from_db();assert item.state=="draft"
    msg.change_message(booking_user,enabled.school.slug,item.public_id,"queue")
    assert client.post(url,{"action":"process","limit":1,"outcome":"success"}).status_code==302
    item.refresh_from_db();assert item.state=="simulated" and len(mailoutbox)==1
    assert client.post(url,{"action":"process","limit":100,"outcome":"live"}).status_code==400
    assert client.post(url,{"action":"bad"}).status_code==400


@pytest.mark.parametrize("role",["scheduler","viewer"])
def test_read_only_message_roles(enabled,booking_member,booking_user,client,role):
    booking_member.role=role;booking_member.save()
    item=capture(enabled)
    client.force_login(booking_user)
    for url in [route(enabled,"messages"),route(enabled,"message_detail",public_id=item.public_id)]:
        response=client.get(url)
        assert response.status_code==200
        assert b"Save settings" not in response.content and b"Queue local attempt" not in response.content
        assert client.post(url,{"action":"suppress","confirm":"yes"}).status_code==404


def test_detail_confirm_retry_suppression_and_scope(enabled,booking_member,booking_user,client):
    item=capture(enabled)
    client.force_login(booking_user)
    url=route(enabled,"message_detail",public_id=item.public_id)
    assert client.post(url,{"action":"suppress"}).status_code==400
    assert client.post(url,{"action":"bad","confirm":"yes"}).status_code==400
    msg.process_batch(enabled.pk,outcome="retry")
    response=client.get(url)
    assert b"Next local attempt" in response.content and b"Not accepted; safe to retry" in response.content
    assert client.post(url,{"action":"suppress","confirm":"yes"}).status_code==302
    assert b"Suppress message" not in client.get(url).content
    other=SchedulingProfile.objects.create(school=School.objects.create(slug="hidden-mail"),enabled=True)
    foreign=capture(other)
    assert client.get(route(enabled,"message_detail",public_id=foreign.public_id)).status_code==404
    assert client.get(route(enabled,"message_detail",public_id=uuid.uuid4())).status_code==404


def test_inline_content_preserves_confirmation_errors_and_post_redirect(enabled, booking_member, booking_user, client):
    item = capture(enabled)
    client.force_login(booking_user)
    path = route(enabled, 'message_detail', public_id=item.public_id)
    response = client.get(path)
    html = response.content.decode()
    assert f'data-message-content data-message-id="{item.public_id}"' in html
    assert f'id="message-confirm-{item.public_id}"' in html
    assert f'action="{path}"' in html
    invalid = client.post(path, {'action':'suppress'})
    assert invalid.status_code == 400
    assert b'data-message-content' in invalid.content
    assert b'Confirm the message action first.' in invalid.content
    saved = client.post(path, {'action':'suppress', 'confirm':'yes'}, follow=True)
    assert saved.redirect_chain == [(path, 302)]
    assert b'data-message-status' in saved.content and b'Suppressed' in saved.content
    assert b'Suppress message' not in saved.content
    item.refresh_from_db()
    assert item.state == 'suppressed'


def test_unknown_and_empty_attempt_history(enabled,booking_member,booking_user,client):
    item=capture(enabled)
    client.force_login(booking_user)
    url=route(enabled,"message_detail",public_id=item.public_id)
    assert b"No delivery attempts" in client.get(url).content
    msg.process_batch(enabled.pk,outcome="uncertain")
    result=client.get(url)
    assert b"outcome is unknown" in result.content and b"Queue local attempt" not in result.content


@pytest.mark.parametrize("branded", [True, False])
def test_detail_reuses_saved_email_preview_without_current_branding(enabled, booking_member, booking_user, client, branded):
    from django.utils.html import escape
    from scheduling.booking_email_templates import presentation
    layout = {"branded": branded, "brand": "Saved business name", "color": "#ff8a92",
        "heading": "Your booking", "details": [["Participants", "3"]],
        "actions": [{"label": "Add guest details", "url": "https://example.invalid/private-guests", "kind": "guests"},
                    {"label": "Make payment", "url": "https://example.invalid/private-payment", "kind": "payment"},
                    {"label": "Design guide (PDF)", "url": "https://example.invalid/guide", "kind": "guide"}]}
    item = capture(enabled, body="<p>Hello <strong>Sam</strong></p>", email_layout=layout)
    client.force_login(booking_user)
    response = client.get(route(enabled, "message_detail", public_id=item.public_id))
    assert response.status_code == 200
    assert "style-src-attr 'unsafe-inline'" in response["Content-Security-Policy"]
    assert "default-src 'self'" in response["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in response["Content-Security-Policy"]
    assert "no-store" in response["Cache-Control"]
    html = response.content.decode()
    preview = rendered_preview(response)
    assert 'sandbox=""' in html
    assert f'srcdoc="{escape(preview)}"' in html
    assert preview == presentation(item.body, layout, preview=True)[1]
    assert '<strong>Sam</strong>' in preview
    assert "Participants" in preview and "3" in preview
    assert all(action['label'] in preview for action in layout['actions'])
    assert 'href=' not in preview
    assert ("Saved business name" in preview) is branded
    assert ("#ff8a92" in preview) is branded
    assert '<details class="email-default communication-delivery" >' in html
    assert '<table' not in html  # No empty delivery table; iframe markup is escaped.
    item.refresh_from_db()
    assert item.state == "queued" and item.attempts == 0
    assert "style-src-attr" not in client.get(route(enabled, "messages"))["Content-Security-Policy"]


@pytest.mark.parametrize("is_html", [True, False])
def test_detail_formats_legacy_bodies_without_running_html(enabled, booking_member, booking_user, client, is_html):
    body = '<p>Hello <strong>Sam</strong></p><script>alert(1)</script>' if is_html else 'Hello Sam\n\n2 < 3\n<fake>literal</fake>'
    item = capture(enabled, body=body)
    item.is_html = is_html
    item.save(update_fields=['is_html'])
    client.force_login(booking_user)
    response = client.get(route(enabled, "message_detail", public_id=item.public_id))
    preview = rendered_preview(response)
    assert '<script' not in preview
    assert "Hello" in preview
    if is_html:
        assert '<strong>Sam</strong>' in preview
    else:
        assert "2 &lt; 3" in preview and "&lt;fake&gt;literal&lt;/fake&gt;" in preview
        assert '<br>' in preview
    assert "background:#ff8a92" not in preview


@pytest.mark.parametrize("unresolved", ["sending", "uncertain"])
def test_waiting_message_links_to_scoped_blocker(enabled, booking_member, booking_user, client, unresolved):
    older = capture(enabled)
    claimed = msg.claim(enabled.pk)
    if unresolved == "uncertain":
        msg.finish(claimed, "uncertain")
    newer = capture(enabled, event_key="booking:newer")
    client.force_login(booking_user)
    blocker_url = route(enabled, "message_detail", public_id=older.public_id)
    response = client.get(route(enabled, "messages"))
    assert b"Waiting for" in response.content and blocker_url.encode() in response.content
    response = client.get(route(enabled, "message_detail", public_id=newer.public_id))
    assert response.context["blocker"].pk == older.pk
    assert b"will not be processed until" in response.content
    assert blocker_url.encode() in response.content
    assert client.get(blocker_url).context["blocker"] is None
    msg.finish(claimed, "simulated") if unresolved == "sending" else msg.change_message(
        booking_user, enabled.school.slug, older.public_id, "suppress")
    assert b"Waiting for" not in client.get(route(enabled, "messages")).content
    assert client.get(route(enabled, "message_detail", public_id=newer.public_id)).context["blocker"] is None


def test_blocker_display_never_crosses_workspaces(enabled, booking_member, booking_user, client):
    other = SchedulingProfile.objects.create(
        school=School.objects.create(slug="other-message-workspace"), enabled=True, message_preview_enabled=True)
    foreign = capture(other)
    msg.process_batch(other.pk, outcome="uncertain")
    local = capture(enabled)
    assert local.group_key == foreign.group_key
    client.force_login(booking_user)
    response = client.get(route(enabled, "messages"))
    assert b"Waiting for" not in response.content
    assert str(foreign.public_id).encode() not in response.content
    assert client.get(route(enabled, "message_detail", public_id=local.public_id)).context["blocker"] is None


def test_csrf_and_guards(enabled,booking_member,booking_user,settings):
    client=Client(enforce_csrf_checks=True);client.force_login(booking_user)
    item=capture(enabled)
    url=route(enabled,"message_detail",public_id=item.public_id)
    assert client.post(url,{"confirm":"yes","action":"suppress"}).status_code==403
    settings.BOOKINGS_MESSAGE_PREVIEW=False
    assert client.get(url).status_code==404
    assert client.get(route(enabled,"messages")).status_code==404


def test_pagination_is_scoped(enabled,booking_member,booking_user,client):
    for n in range(26): capture(enabled,event_key=f"event:{n}",group_key=f"group:{n}")
    client.force_login(booking_user)
    result=client.get(route(enabled,"messages"),{"page":2})
    assert len(result.context["queued_messages"])==1 and b"Previous" in result.content
    assert b"Next" in client.get(route(enabled,"messages")).content


def test_legacy_notice_explicit_queue_latest_only(music,offer,settings,client):
    settings.BOOKINGS_MESSAGE_PREVIEW=True
    m=music
    item,_,_=booked(m,offer)
    notice=item.notices.get()
    # Simulate a notice saved before the additive outbox migration.
    old_delivery=notice.delivery
    notice.delivery=None;notice.save()
    old_delivery.delete()
    client.force_login(m["user"])
    url=route(m["profile"],"lesson_notice_queue",pk=notice.pk)
    assert client.get(url).status_code==405
    assert client.post(url,{"confirm":"yes"}).status_code==302
    notice.refresh_from_db();assert notice.delivery_id is None
    m["profile"].message_preview_enabled=True;m["profile"].save()
    assert client.post(url,{"confirm":"yes"}).status_code==302
    notice.refresh_from_db();assert notice.delivery.state=="queued"
    assert client.post(url,{"confirm":"yes"}).status_code==302
    assert BookingMessage.objects.count()==1
    ap.save_notice(item,"later","Lesson changed")
    client.post(url,{"confirm":"yes"})
    notice.refresh_from_db();assert notice.delivery.state=="superseded"
    detail=client.get(route(m["profile"],"lesson_booking_detail",public_id=item.public_id))
    assert b"Delivery history" in detail.content
    settings.BOOKINGS_MESSAGE_PREVIEW=False
    assert client.post(url,{"confirm":"yes"}).status_code==404
