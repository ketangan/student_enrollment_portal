"""Characterize the current demo blocker; replace when occurrence booking ships."""
from datetime import date

import pytest

from scheduling import appointments
from scheduling.tests.test_lessons import music
from scheduling.tests.test_appointments import offer
from scheduling.tests.test_session_assignment_models import open_trial


@pytest.mark.django_db
def test_open_staff_trial_is_currently_blocked_not_bookable(music, offer):
    before = appointments.day_slots(offer, date(2030, 1, 7))
    series = open_trial(music)
    item = series.occurrences.first()
    assert item.assigned_student_id is None
    assert any(row["starts_at"] == item.starts_at for row in before)
    after = appointments.day_slots(offer, date(2030, 1, 7))
    assert not any(row["starts_at"] == item.starts_at for row in after)
    assert not item.trial_claims.exists()
