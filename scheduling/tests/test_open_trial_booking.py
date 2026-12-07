from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.utils import timezone

from scheduling import appointments as ap, trial_checkout as payment, trial_intake
from scheduling.appointment_models import LessonBooking
from scheduling.lesson_models import LessonOccurrence, LessonSeries
from scheduling.public_trial_availability import TrialAvailability
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer
from scheduling.tests.test_trial_checkout import trial, snapshot, attempt_for
from scheduling.tests.test_session_assignment_models import open_trial

pytestmark = pytest.mark.django_db


def activate_catalog(t):
    from core.models import SchoolProgram
    program, _ = SchoolProgram.objects.get_or_create(school=t.school, code='piano', defaults={'name': 'Piano'})
    t.m['service'].program = program
    t.m['service'].save(update_fields=['program'])
    t.m['data']['duration_minutes'] = t.m['service'].duration_minutes
    t.school.unified_program_catalog = True
    t.school.save(update_fields=['unified_program_catalog'])
    t.lead.interested_in_value = program.code
    t.lead.save(update_fields=['interested_in_value'])


def prepare(t):
    activate_catalog(t)
    t.config.raw['scheduling']['workflows']['open_trial_booking'] = True
    series = open_trial(t.m)
    from scheduling.session_trial_catalog import get
    t.offer = get(t.m['profile'], series.public_id)
    item = series.occurrences.first()
    day = item.starts_at.astimezone(TrialAvailability(t.offer).zone).date()
    rows = ap.day_slots(t.offer, day)
    assert len(rows) == 1
    t.token = ap.quote(t.offer, rows[0], None, None, ap.browser_secret(t.session))
    return series, item, day


def book(t):
    return ap.confirm_booking(t.school.slug, t.session, t.token, t.contact)


def test_config_alone_keeps_legacy_catalog_booking_and_payment(trial, client, monkeypatch):
    from django.urls import reverse
    from scheduling import trial_sessions
    trial.config.raw['scheduling']['workflows']['open_trial_booking'] = True
    assert not trial_sessions.enabled(trial.m['profile'])
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    catalogue = client.get(reverse('scheduling:lesson_trials', args=[trial.school.slug]))
    assert catalogue.status_code == 200
    assert [item.pk for item in catalogue.context['offers']] == [trial.offer.pk]
    selection = client.get(reverse('scheduling:lesson_trial_book', args=[trial.school.slug, trial.offer.public_id]))
    assert selection.status_code == 200 and selection.context['slots']
    booking = book(trial)
    assert booking.claim_id is None and booking.offer_id == trial.offer.pk
    assert book(trial).pk == booking.pk
    attempt = attempt_for(booking)
    monkeypatch.setattr(payment, 'recover_attempt', lambda attempt: False)
    activate_catalog(trial)
    receipt = client.get(reverse('scheduling:trial_payment', args=[trial.school.slug, booking.public_id]))
    assert receipt.status_code == 200
    payment.settle_snapshot(attempt, snapshot(attempt))
    booking.refresh_from_db()
    assert booking.booking_state == 'scheduled'
    assert booking.order.total_cents == 3000 and booking.order.entries.count() == 1


def test_activated_empty_catalog_does_not_fall_back_to_legacy_offers(trial, client):
    from django.http import Http404
    from django.urls import reverse
    legacy_id = trial.offer.public_id
    series, _, _ = prepare(trial)
    series.occurrences.update(state='canceled')
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    response = client.get(reverse('scheduling:lesson_trials', args=[trial.school.slug]))
    assert response.status_code == 200 and not response.context['offers']
    with pytest.raises(Http404):
        ap.get_offer(trial.m['profile'], legacy_id)


def test_existing_session_payment_survives_gate_disabled(trial, client, monkeypatch):
    from django.urls import reverse
    prepare(trial)
    booking = book(trial)
    attempt = attempt_for(booking)
    monkeypatch.setattr(payment, 'recover_attempt', lambda attempt: False)
    trial.school.unified_program_catalog = False
    trial.school.save(update_fields=['unified_program_catalog'])
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    response = client.get(reverse('scheduling:trial_payment', args=[trial.school.slug, booking.public_id]))
    assert response.status_code == 200
    payment.settle_snapshot(attempt, snapshot(attempt))
    booking.refresh_from_db()
    assert booking.booking_state == 'scheduled'
    assert booking.order.total_cents == 3000 and booking.order.entries.count() == 1


def test_offer_retirement_requires_catalog_activation(trial):
    from django.core.management import call_command, CommandError
    trial.config.raw['scheduling']['workflows']['open_trial_booking'] = True
    with pytest.raises(CommandError, match='not enabled'):
        call_command('retire_trial_offers', school=trial.school.slug, apply=True)
    assert ap.offers(trial.m['profile']).filter(pk=trial.offer.pk).exists()


def test_existing_occurrence_claimed_and_payment_confirms_same_calendar_item(trial):
    series, item, day = prepare(trial)
    before = (LessonSeries.objects.count(), LessonOccurrence.objects.count())
    assert TrialAvailability(trial.offer).slots(day)[0]['occurrence_id'] == item.pk
    booking = book(trial)
    assert booking.claim.occurrence_id == item.pk and booking.series_id == series.pk
    assert book(trial).pk == booking.pk
    assert (LessonSeries.objects.count(), LessonOccurrence.objects.count()) == before
    assert not ap.day_slots(trial.offer, day)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    payment.settle_snapshot(attempt, snapshot(attempt))
    item.refresh_from_db()
    assert item.state == 'scheduled' and item.student_id == booking.booked_student.pk
    assert series.student_id is None
    assert series.occurrences.exclude(pk=item.pk).filter(student__isnull=False).count() == 0
    assert booking.notices.count() == 1
    assert booking.order.entries.count() == 1
    assert booking.notices.get().body.find(booking.booked_student.name) >= 0


def test_second_occurrence_has_independent_customer(trial):
    series, item, day = prepare(trial)
    first = book(trial)
    second = series.occurrences.all()[1]
    trial.contact = {**trial.contact, 'student_name': 'Second student'}
    trial_intake.start(trial.school, trial.lead, 'Piano', trial.contact, trial.session)
    row = ap.day_slots(trial.offer, day + timedelta(days=7))[0]
    trial.token = ap.quote(trial.offer, row, None, None, ap.browser_secret(trial.session))
    other = book(trial)
    assert other.series_id == first.series_id
    assert other.claim.occurrence_id == second.pk
    assert other.booked_student.pk != first.booked_student.pk


@pytest.mark.parametrize('change', ['duration', 'assigned', 'cancel', 'private', 'other_teacher'])
def test_ineligible_inventory_not_exposed(trial, change):
    series, item, day = prepare(trial)
    if change == 'duration':
        item.ends_at += timedelta(minutes=15)
    elif change == 'assigned':
        item.student = trial.m['student']
    elif change == 'cancel':
        item.state = 'canceled'
    elif change == 'private':
        series.session_format = 'private'
        series.save()
    else:
        trial.offer.teacher.is_active = False
        trial.offer.teacher.save()
        assert not ap.offers(trial.m['profile']).exists()
        return
    item.save()
    assert not ap.day_slots(trial.offer, day)
    with pytest.raises(ValidationError):
        book(trial)
    assert not LessonBooking.objects.exists()


def test_verified_expiry_reopens_same_slot_without_erasing_payment_history(trial):
    series, item, day = prepare(trial)
    booking = book(trial)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt, 'expired'))
    booking.refresh_from_db()
    item.refresh_from_db()
    assert booking.booking_state == 'expired'
    assert item.state == 'scheduled' and item.student_id is None
    assert ap.day_slots(trial.offer, day)[0]['occurrence_id'] == item.pk
    assert booking.order.attempts.count() == 1


def test_unknown_attempt_keeps_slot_held_after_clock_expiry(trial, monkeypatch):
    _, _, day = prepare(trial)
    booking = book(trial)
    attempt_for(booking)
    later = timezone.now() + timedelta(hours=1)
    monkeypatch.setattr(timezone, 'now', lambda: later)
    trial_intake.start(trial.school, trial.lead, 'Piano', trial.contact, trial.session)
    assert not ap.day_slots(trial.offer, day)
    booking.refresh_from_db()
    assert booking.booking_state == 'held'


def test_unattempted_hold_reopens_on_fresh_intake(trial, monkeypatch):
    _, item, day = prepare(trial)
    booking = book(trial)
    later = timezone.now() + timedelta(minutes=16)
    monkeypatch.setattr(timezone, 'now', lambda: later)
    trial_intake.start(trial.school, trial.lead, 'Piano', trial.contact, trial.session)
    assert ap.day_slots(trial.offer, day)[0]['occurrence_id'] == item.pk
    booking.refresh_from_db()
    assert booking.booking_state == 'expired'


@pytest.mark.django_db(transaction=True)
def test_racing_retries_claim_only_once(trial):
    _, item, _ = prepare(trial)
    def run(_):
        close_old_connections()
        try:
            return book(trial).pk
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(run, range(2)))
    assert ids[0] == ids[1]
    assert item.trial_claims.count() == LessonBooking.objects.count() == 1


def test_late_payment_after_release_does_not_take_rebooked_slot(trial):
    _, item, day = prepare(trial)
    first = book(trial)
    attempt = attempt_for(first)
    payment.settle_snapshot(attempt, snapshot(attempt, 'expired'))
    trial.contact = {**trial.contact, 'student_name': 'Another customer'}
    trial_intake.start(trial.school, trial.lead, 'Piano', trial.contact, trial.session)
    row = ap.day_slots(trial.offer, day)[0]
    trial.token = ap.quote(trial.offer, row, None, None, ap.browser_secret(trial.session))
    second = book(trial)
    payment.settle_snapshot(attempt, snapshot(attempt))
    item.refresh_from_db()
    first.refresh_from_db()
    assert item.student_id == second.booked_student.pk
    assert item.state == 'held'
    assert first.booking_state == 'review'
    assert first.notices.get().event_key == 'payment_review'


def test_payment_receipt_uses_occurrence_student_not_empty_series(trial, client):
    from django.urls import reverse
    _, _, _ = prepare(trial)
    booking = book(trial)
    session = client.session
    session.update(dict(trial.session.items()))
    session.save()
    url = reverse('scheduling:trial_payment', args=[trial.school.slug, booking.public_id])
    page = client.get(url)
    assert page.status_code == 200
    assert booking.booked_student.name.encode() in page.content
    payment.settle_snapshot(attempt_for(booking), snapshot(attempt_for(booking)))
    assert b'Trial lesson confirmed' in client.get(url).content
    client.cookies.clear()
    assert client.get(url).status_code == 404


def test_cancellation_preserves_claim_payment_and_sibling_occurrences(trial):
    from scheduling.lessons import cancel_lessons
    series, item, _ = prepare(trial)
    booking = book(trial)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    cancel_lessons(trial.m['user'], trial.school.slug, item.pk, 'one', 'Canceled by staff')
    item.refresh_from_db()
    assert item.state == 'canceled'
    assert series.occurrences.exclude(pk=item.pk).filter(state='scheduled').count() == 2
    assert booking.order.entries.count() == 1
    assert booking.notices.count() == 2


def test_payment_hold_remains_in_calendar_inventory(trial):
    from scheduling.school_workspace import _agenda_sources, _agenda_page
    from types import SimpleNamespace
    _, item, day = prepare(trial)
    booking = book(trial)
    location_filter = SimpleNamespace(filter=lambda qs, field: qs)
    sources = _agenda_sources(trial.m['profile'], {'lessons': True, 'workshops': False, 'camps': False},
        location_filter, day=day)
    rows = list(_agenda_page(sources))
    assert len(rows) == 1
    assert rows[0]['person'] == booking.booked_student.name
    assert rows[0]['status'] == 'Awaiting payment'
    assert rows[0]['kind'] == 'Trial lesson'


@pytest.mark.django_db(transaction=True)
def test_different_customers_cannot_claim_same_occurrence(trial):
    from django.contrib.sessions.backends.db import SessionStore
    _, item, day = prepare(trial)
    other_session = SessionStore()
    contact = {**trial.contact, 'student_name': 'Other student'}
    trial_intake.start(trial.school, trial.lead, 'Piano', contact, other_session)
    token = ap.quote(trial.offer, ap.day_slots(trial.offer, day)[0], None, None, ap.browser_secret(other_session))
    def run(args):
        close_old_connections()
        try:
            return ap.confirm_booking(trial.school.slug, *args).pk
        except ValidationError:
            return None
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [(trial.session, trial.token, trial.contact), (other_session, token, contact)]))
    assert sum(result is not None for result in results) == 1
    assert item.trial_claims.count() == 1


def test_confirmed_trial_moves_through_shared_editor_preserving_claim(trial):
    from scheduling import session_editor
    from scheduling.tests.test_session_editor import data
    from types import SimpleNamespace
    series, item, day = prepare(trial)
    booking = book(trial)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    item.refresh_from_db()
    trial.config.raw['scheduling']['workflows']['session_editor'] = True
    s = SimpleNamespace(**trial.m)
    values = data(s, student=booking.booked_student.pk, first_date=day.isoformat(), last_date=day.isoformat(),
        start_time='12:00', revision=session_editor.revision_token(s.user, s.profile, 'trial', item))
    replacement = session_editor.save(s.user, s.slug, 'trial', values, item.pk)
    booking.refresh_from_db()
    assert booking.booked_occurrence.series_id == replacement.pk
    assert booking.booked_occurrence.student_id == booking.booked_student.pk
    assert booking.claim.occurrence_id == item.pk
    assert booking.order.entries.count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_occurrence_booking_migration_preserves_legacy_payment_and_student(trial):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    booking = book(trial)
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    original = (booking.series_id, booking.order_id, booking.series.student_id, booking.series.snapshot)
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([('scheduling', '0076_group_student_links')])
        MigrationExecutor(connection).migrate(latest)
        booking.refresh_from_db()
        assert (booking.series_id, booking.order_id, booking.series.student_id, booking.series.snapshot) == original
        assert booking.claim_id is None
        assert booking.order.entries.count() == 1
        assert booking.booked_occurrence.state == 'scheduled'
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_explicit_trial_credit_keeps_occurrence_student(trial):
    from scheduling.tests.test_credits import enable, cancel, redeem
    from scheduling.credit_models import LessonCredit
    _, item, day = prepare(trial)
    booking = book(trial)
    # Historical eligibility remains attached to the booking, not a live offer.
    booking.claim.snapshot['makeup_eligible'] = True
    booking.claim.save(update_fields=['snapshot'])
    attempt = attempt_for(booking)
    payment.settle_snapshot(attempt, snapshot(attempt))
    item.refresh_from_db()
    enable(trial.m)
    cancel(trial.m, item)
    credit = LessonCredit.objects.get(source=item)
    assert credit.snapshot['student'] == booking.booked_student.name
    replacement = redeem(trial.m, credit, first_date=day.isoformat(), start_time='12:00')
    assert replacement.student_id == booking.booked_student.pk


def test_review_claim_keeps_inventory_reserved(trial):
    from scheduling.lessons import capacity_lessons
    _, item, _ = prepare(trial)
    booking = book(trial)
    booking.claim.state = 'review'
    booking.claim.save()
    item.state = 'review'
    item.save()
    assert capacity_lessons().filter(pk=item.pk).exists()
