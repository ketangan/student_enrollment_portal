import uuid
from datetime import timedelta
import pytest
from scheduling import reservation_cancellation as notices, party_notifications, reservations
from scheduling.booking_email_templates import preview_content
from scheduling.message_models import BookingMessage
from scheduling.models import PartyRequest
from scheduling.tests.test_staff_workshops import intake, create
from scheduling.tests.test_inventory import stock, url
from scheduling.tests.test_session_changes import HEADER
from scheduling.tests.test_reservations import inventory, path
from scheduling.tests.test_checkout import merchant
from scheduling.tests.test_payment_recovery import paid, refund_for

pytestmark = pytest.mark.django_db


def data(s, item, **extra):
    form = notices.form_for(s.user, item)
    return {**{f.name: f.value() or '' for f in form.hidden_fields()},
        'resolution': 'without_refund', 'reason': 'Private note', 'email_customers': 'on',
        'customer_message': 'Please contact us to rebook.', **extra}


@pytest.mark.parametrize('party', [False, True])
def test_individual_preview_delivery_retry_and_session_unchanged(intake, party):
    s = intake
    if party:
        s.profile.party_notifications_enabled = True
        s.profile.save()
        source = PartyRequest.objects.create(offering=s.offering, organizer_name='Morgan Test', organizer_email='party@example.invalid',
            starts_at=s.session.starts_at + timedelta(days=4), ends_at=s.session.ends_at + timedelta(days=4),
            group_size=2, space='exclusive', room=s.room, proposed_total=100, proposed_deposit=50, status='reviewed',
            offering_snapshot={'workshop':s.offering.name,'timezone':'UTC'}, submission_key=uuid.uuid4(),
            submission_digest='party',browser_digest='party')
        item = reservations.create_reservation(s.user,s.school.slug,'party',source.public_id)
        reservations.settle_offline(s.user,s.school.slug,item.public_id,key=uuid.uuid4(),kind='payment',amount_cents=5000,reference='Deposit')
        item.refresh_from_db()
    else:
        item = create(s)
    other = create(s)
    path = url(s,'reservation_cancel',public_id=item.public_id)
    values = data(s,item)
    page = s.client.get(path)
    assert b'>Cancel reservation</button>' in page.content
    assert b'and email' not in page.content
    assert b'data-cancel-with-email' not in page.content
    response = s.client.post(path,values,HTTP_X_CANCELLATION_PREVIEW='1')
    assert response.status_code == 200
    rendered = response.json()
    assert 'Your reservation has been canceled' in rendered['subject']
    assert 'Private note' not in rendered['html']
    assert not BookingMessage.objects.filter(notice_kind=notices.KIND).exists()
    assert s.client.post(path,values,**HEADER).json() == {'saved':True}
    assert s.client.post(path,values,**HEADER).json() == {'saved':True}
    message = BookingMessage.objects.get(reservation=item,notice_kind=notices.KIND)
    assert preview_content({'subject':message.subject,'body':message.body,'email_layout':message.email_layout}) == {k: rendered[k] for k in ('subject', 'html')}
    assert party_notifications.deliverable(message)
    s.session.refresh_from_db(); other.refresh_from_db()
    assert not s.session.canceled_at and other.state == 'confirmed'
    assert s.client.post(path,{**values,'customer_message':'Different'},**HEADER).status_code == 400


@pytest.mark.parametrize('change',['token','payment','email','disabled','long'])
def test_rejects_stale_invalid_or_disabled_sending(intake,change):
    s=intake; item=create(s); values=data(s,item)
    if change=='token': values['cancellation_token']='bad'
    if change=='long': values['customer_message']='x'*2001
    if change=='email':
        item.workshop_request.purchaser_email='changed@example.invalid'; item.workshop_request.save()
    if change=='payment':
        reservations.settle_offline(s.user,s.school.slug,item.public_id,key=uuid.uuid4(),kind='payment',amount_cents=100,reference='New')
    if change=='disabled':
        s.school.feature_flags = {**s.school.feature_flags, "email_notifications_enabled": False}
        s.school.save()
    response=s.client.post(url(s,'reservation_cancel',public_id=item.public_id),values,**HEADER)
    assert response.status_code==400
    item.refresh_from_db(); assert item.state=='confirmed'
    assert not BookingMessage.objects.filter(notice_kind=notices.KIND).exists()


def test_opt_out_keeps_existing_cancel_behavior(intake):
    s=intake; item=create(s)
    response=s.client.post(url(s,'reservation_cancel',public_id=item.public_id),data(s,item,email_customers=''),**HEADER)
    assert response.json()=={'saved':True}
    assert not BookingMessage.objects.filter(notice_kind=notices.KIND).exists()


def test_preview_validates_refund_and_message_without_canceling(intake):
    s=intake; item=create(s); path=url(s,'reservation_cancel',public_id=item.public_id)
    assert s.client.post(path,data(s,item,customer_message='x'*2001),HTTP_X_CANCELLATION_PREVIEW='1').status_code==400
    assert s.client.post(path,data(s,item,resolution='with_refund'),HTTP_X_CANCELLATION_PREVIEW='1').status_code==400
    item.refresh_from_db(); assert item.state=='confirmed'
    s.client.logout()
    assert s.client.post(path,data(s,item),HTTP_X_CANCELLATION_PREVIEW='1').status_code==302


def test_stale_delivery_and_inflight_guard(intake):
    s=intake; item=create(s); path=url(s,'reservation_cancel',public_id=item.public_id)
    existing=BookingMessage.objects.filter(reservation=item).first()
    existing.state='uncertain'; existing.save()
    assert s.client.post(path,data(s,item),**HEADER).status_code==400
    existing.state='suppressed'; existing.save()
    assert s.client.post(path,data(s,item),**HEADER).status_code==200
    message=BookingMessage.objects.get(reservation=item,notice_kind=notices.KIND)
    item.workshop_request.purchaser_email='new@example.invalid'; item.workshop_request.save()
    assert not party_notifications.deliverable(message)


@pytest.mark.parametrize('branded', [False, True])
@pytest.mark.parametrize('imported', [False, True])
def test_worker_delivers_once_through_existing_transport(intake, settings, monkeypatch, branded, imported):
    s = intake
    item = create(s)
    settings.DEBUG = False
    settings.BOOKINGS_PARTY_EMAIL_ENABLED = True
    s.school.is_demo = False
    s.school.feature_flags = {**s.school.feature_flags, 'enable_email_branding': branded}
    s.school.use_email_branding = branded
    s.school.save()
    item.order.environment = 'live'
    if imported:
        from django.utils import timezone
        item.order.review_only = True
        item.order.import_source = 'wix'
        item.order.import_reference = 'cancel-test'
        item.order.import_notifications_from = timezone.now()
    item.order.save()
    sent = []

    class Transport:
        def send_messages(self, messages):
            sent.extend(messages)
            return len(messages)

    monkeypatch.setattr(party_notifications, 'get_school_email_connection', lambda *args: Transport())
    target = url(s, 'reservation_cancel', public_id=item.public_id)
    values = data(s, item)
    assert s.client.post(target, values, **HEADER).json() == {'saved': True}
    message = BookingMessage.objects.get(reservation=item, notice_kind=notices.KIND)
    assert message.state == 'queued'
    assert message.email_layout['branded'] == branded
    party_notifications.process(s.profile.pk)
    party_notifications.process(s.profile.pk)
    message.refresh_from_db()
    assert message.state == 'sent' and len(sent) == 1
    assert sent[0].to == ['phone@example.invalid']
    assert 'Please contact us to rebook.' in sent[0].body
    assert 'Private note' not in sent[0].body


def test_refund_completion_does_not_drop_notice(inventory, merchant, booking_member, client, monkeypatch):
    from types import SimpleNamespace
    from core.payments.models import Refund
    from core.payments.service import totals
    from core.services import billing_stripe as gateway

    booking_member.profile.workshop_notifications_enabled = True
    booking_member.profile.save()
    item, attempt = paid(inventory, booking_member)
    client.force_login(booking_member.user)
    monkeypatch.setattr(gateway, 'create_order_refund', refund_for)
    values = data(SimpleNamespace(user=booking_member.user), item, resolution='with_refund')
    target = path(booking_member, 'reservation_cancel', public_id=item.public_id)
    preview = client.post(target, values, HTTP_X_CANCELLATION_PREVIEW='1').json()
    assert 'A refund has been requested' in preview['html']
    assert client.post(target, values).status_code == 302
    message = BookingMessage.objects.get(reservation=item, notice_kind=notices.KIND)
    assert preview_content({'subject': message.subject, 'body': message.body, 'email_layout': message.email_layout}) == {k: preview[k] for k in ('subject', 'html')}
    assert totals(item.order)['refunded_cents'] == attempt.amount_cents
    assert party_notifications.deliverable(message)
    assert client.post(target, values).status_code == 302
    assert Refund.objects.filter(attempt=attempt).count() == 1
    assert BookingMessage.objects.filter(reservation=item, notice_kind=notices.KIND).count() == 1
