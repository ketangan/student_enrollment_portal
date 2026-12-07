"""Public trial date discovery using one shared inventory snapshot per request."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.utils import timezone

from .appointments import slot_data, validate_day
from .lessons import SlotCalendar, local_datetime, plan_dates


class TrialAvailability:
    def __init__(self, offer):
        self.offer = offer
        self.zone = ZoneInfo(offer.location.timezone_name)
        now = timezone.now()
        self.threshold = now + timedelta(hours=offer.notice_hours)
        self.first_day = self.threshold.astimezone(self.zone).date()
        self.last_day = now.astimezone(self.zone).date() + timedelta(days=offer.horizon_days)
        self.data = slot_data(offer)
        self.calendar = None
        self._rows = {}
        self._room_calendars = {}
        from . import trial_sessions
        self.explicit = trial_sessions.enabled(offer.profile)
        self.inventory = list(trial_sessions.inventory(offer,
            datetime.combine(self.first_day, time.min, tzinfo=self.zone),
            datetime.combine(self.last_day + timedelta(days=1), time.min, tzinfo=self.zone))) if self.explicit else []

    def slots(self, day):
        validate_day(self.offer, day)
        if day < self.first_day:
            return []
        if day in self._rows:
            return self._rows[day]
        if self.calendar is None:
            self.calendar = SlotCalendar(self.data,
                datetime.combine(self.first_day, time.min, tzinfo=self.zone),
                datetime.combine(self.last_day + timedelta(days=1), time.min, tzinfo=self.zone))
        result = []
        if self.explicit:
            from .trial_sessions import row_for
            from .session_trial_catalog import SessionTrial
            self._room_calendars.setdefault(self.offer.series.room_id, self.calendar)
            for item in self.inventory:
                if item.starts_at.astimezone(self.zone).date() != day or item.starts_at < self.threshold:
                    continue
                try:
                    actual = SessionTrial(item.series, self.offer.last_day)
                    if item.series.room_id not in self._room_calendars:
                        self._room_calendars[item.series.room_id] = SlotCalendar(slot_data(actual),
                            datetime.combine(self.first_day, time.min, tzinfo=self.zone),
                            datetime.combine(self.last_day + timedelta(days=1), time.min, tzinfo=self.zone))
                    row = row_for(actual, item, calendar=self._room_calendars[item.series.room_id])
                except ValidationError:
                    continue
                if row['state'] == 'scheduled':
                    result.append(row)
            self._rows[day] = result
            return result
        windows = [window for window in self.calendar.windows if window.weekday == day.weekday()]
        if windows and not any(c.first_date <= day <= c.last_date for c in self.calendar.closures):
            for minute in range(0, 1440, self.offer.interval_minutes):
                wall = datetime.combine(day, time.min) + timedelta(minutes=minute)
                if not any(w.start_time <= wall.time() < w.end_time for w in windows):
                    continue
                try:
                    if local_datetime(day, wall.time(), self.zone) < self.threshold:
                        continue
                    row = plan_dates(self.data, [wall], calendar=self.calendar)[0]
                except ValidationError:
                    continue
                if row["state"] == "scheduled":
                    result.append(row)
        self._rows[day] = result
        return result

    def available_dates(self, limit=7):
        dates = []
        day = self.first_day
        while day <= self.last_day and (limit is None or len(dates) < limit):
            if self.slots(day):
                dates.append(day)
            day += timedelta(days=1)
        return dates
