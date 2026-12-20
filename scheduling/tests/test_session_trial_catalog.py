from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.http import Http404
from django.utils import timezone

from scheduling import appointments as ap
from scheduling.appointment_models import LessonBookingOffer
from scheduling.models import Room
from scheduling.session_trial_catalog import choices, get
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer
from scheduling.tests.test_trial_checkout import trial
from scheduling.tests.test_open_trial_booking import activate_catalog, prepare, book

pytestmark = pytest.mark.django_db


def test_session_room_duration_and_price_ignore_legacy_offer(trial):
    legacy = trial.offer
    series, item, day = prepare(trial)
    room = Room.objects.create(location=series.location, name='Other studio', capacity=2)
    series.room = room
    series.snapshot = {**series.snapshot, 'room': room.name}
    series.save()
    legacy.published = False
    legacy.fee_cents = 9900
    legacy.notice_hours = 720
    legacy.save()
    choice = get(trial.m['profile'], series.public_id)
    row = ap.day_slots(choice, day)[0]
    assert choice.room == room and choice.price == 30
    trial.token = ap.quote(choice, row, None, None, ap.browser_secret(trial.session))
    booking = book(trial)
    assert booking.offer_id is None
    assert booking.order.total_cents == 3000
    assert booking.booked_occurrence.pk == item.pk
    assert booking.series.room_id == room.pk


def test_catalog_without_offers_and_retirement_is_repeatable(trial):
    series, item, day = prepare(trial)
    report = StringIO()
    call_command('retire_trial_offers', school=trial.school.slug, stdout=report)
    assert LessonBookingOffer.objects.exists()
    for _ in range(2):
        call_command('retire_trial_offers', school=trial.school.slug, apply=True, stdout=report)
    assert not LessonBookingOffer.objects.exists()
    assert get(trial.m['profile'], series.public_id).public_id == series.public_id
    assert book(trial).claim.occurrence_id == item.pk


def test_session_dates_not_restricted_by_old_notice_or_window(trial, monkeypatch):
    series, item, day = prepare(trial)
    monkeypatch.setattr(timezone, 'now', lambda: item.starts_at - timedelta(minutes=5))
    choice = get(trial.m['profile'], series.public_id)
    assert ap.day_slots(choice, day)
    later = series.occurrences.last()
    later.starts_at += timedelta(days=100)
    later.ends_at += timedelta(days=100)
    later.save()
    choice = get(trial.m['profile'], series.public_id)
    assert choice.last_day == later.starts_at.astimezone(timezone.get_current_timezone()).date()


def test_other_school_session_cannot_be_selected(trial):
    series, _, _ = prepare(trial)
    from core.models import School
    from scheduling.models import SchedulingProfile
    other = SchedulingProfile.objects.create(school=School.objects.create(slug='other-session-workspace'))
    assert choices(other) == []
    with pytest.raises(Http404):
        get(other, series.public_id)


def test_retirement_preserves_booked_offer_and_payment_history(trial):
    from scheduling.tests.test_trial_checkout import reserve, attempt_for, snapshot
    from scheduling import trial_checkout
    booking = reserve(trial)
    attempt = attempt_for(booking)
    trial_checkout.settle_snapshot(attempt, snapshot(attempt))
    before = (booking.offer_id, booking.series_id, booking.order_id, booking.series.snapshot,
              list(booking.order.entries.values()))
    activate_catalog(trial)
    trial.config.raw['scheduling']['workflows']['open_trial_booking'] = True
    call_command('retire_trial_offers', school=trial.school.slug, apply=True, stdout=StringIO())
    booking.refresh_from_db()
    assert before == (booking.offer_id, booking.series_id, booking.order_id, booking.series.snapshot,
                      list(booking.order.entries.values()))
    assert LessonBookingOffer.objects.filter(pk=booking.offer_id).exists()


def test_booking_keeps_agreed_fee_when_default_changes(trial):
    from scheduling.tests.test_trial_checkout import attempt_for
    prepare(trial)
    booking = book(trial)
    profile = trial.m['profile']
    profile.trial_fee_cents = 4500
    profile.save(update_fields=['trial_fee_cents'])
    booking.refresh_from_db()
    assert booking.order.total_cents == 3000
    assert booking.claim.snapshot['booking_price_cents'] == 3000
    assert book(trial).pk == booking.pk
    assert attempt_for(booking).amount_cents == 3000


def test_old_room_mapping_does_not_block_session_based_room_removal(trial):
    from scheduling.room_management import impact
    activate_catalog(trial)
    trial.config.raw['scheduling']['workflows']['open_trial_booking'] = True
    assert not impact(trial.m['profile'], trial.m['room'])['offers'].exists()
    trial.config.raw['scheduling']['workflows']['open_trial_booking'] = False
    assert impact(trial.m['profile'], trial.m['room'])['offers'].exists()


def two_room_trials(trial):
    from scheduling.tests.test_lessons import book as staff_book
    first, _, day = prepare(trial)
    room = Room.objects.create(location=first.location, name='Second session room', capacity=2)
    second = staff_book(trial.m, {**trial.m['data'], 'start_time': '12:00', 'room': str(room.pk)})
    second.student = None
    second.session_format = 'trial'
    second.save()
    return first, second, day


def test_second_room_requires_the_fee_displayed_on_the_calendar(trial, client, monkeypatch):
    from django.urls import reverse
    from core.payments.models import PaymentOrder
    from scheduling import session_trial_catalog
    from scheduling.appointment_models import LessonBooking
    from scheduling.session_claim_models import TrialSessionClaim

    first, second, day = two_room_trials(trial)
    item = second.occurrences.first()
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    url = reverse('scheduling:lesson_trial_book', args=[trial.school.slug, first.public_id])
    select = session_trial_catalog.selection

    def change_fee_before_grouping(choice):
        profile = trial.m['profile']
        profile.trial_fee_cents = 4500
        profile.save(update_fields=['trial_fee_cents'])
        return select(choice)

    def reserve_second_room(page):
        slot = next(row for row in page.context['slots'] if row['occurrence_id'] == item.pk)
        return client.post(url, {'slot': slot['token'], 'date': day.isoformat()})

    with monkeypatch.context() as patch:
        patch.setattr(session_trial_catalog, 'selection', change_fee_before_grouping)
        page = client.get(url, {'date': day.isoformat()})
    assert page.status_code == 200 and b'$30.00' in page.content
    stale = reserve_second_room(page)
    assert stale.status_code == 400 and ap.PREVIEW_ERROR in stale.content.decode()
    assert not LessonBooking.objects.exists()
    assert not TrialSessionClaim.objects.exists()
    assert not PaymentOrder.objects.exists()
    assert b'$45.00' in stale.content
    assert reserve_second_room(stale).status_code == 302
    booking = LessonBooking.objects.get()
    assert booking.booked_occurrence.pk == item.pk
    assert booking.order.total_cents == booking.claim.snapshot['booking_price_cents'] == 4500


@pytest.mark.parametrize('blocked', [False, True])
def test_instructor_choice_combines_rooms_but_books_actual_session(trial, blocked, django_assert_num_queries):
    from django.core.exceptions import ValidationError
    from scheduling.models import Offering, Session
    from scheduling.public_trial_availability import TrialAvailability
    from scheduling.session_trial_catalog import group_choices, selection
    first, second, day = two_room_trials(trial)
    room = second.room
    item = second.occurrences.first()
    grouped = group_choices(choices(trial.m['profile']))
    assert len(grouped) == 1
    choice = selection(get(trial.m['profile'], grouped[0].public_id))
    assert set(choice.series_ids) == {first.pk, second.pk}
    if blocked:
        Session.objects.create(offering=Offering.objects.create(location=first.location, name='Room occupied'),
            room=room, starts_at=item.starts_at, ends_at=item.ends_at, capacity=1, is_published=True)
    rows = TrialAvailability(choice).slots(day)
    assert len(rows) == (1 if blocked else 2)
    if not blocked:
        row = next(row for row in rows if row['occurrence_id'] == item.pk)
        browser = ap.browser_secret(trial.session)
        with pytest.raises(ValidationError, match=ap.PREVIEW_ERROR):
            ap.quote(get(trial.m['profile'], first.public_id), row, None, None, browser)
        with django_assert_num_queries(0):
            token = ap.quote(choice, row, None, None, browser)
        booking = ap.confirm_booking(trial.school.slug, trial.session, token, trial.contact,
                                     expected_offer=choice.public_id)
        assert booking.series_id == second.pk
        assert booking.booked_occurrence.pk == item.pk
        assert booking.series.room_id == room.pk
        assert booking.offer_id is None and booking.order.total_cents == 3000
