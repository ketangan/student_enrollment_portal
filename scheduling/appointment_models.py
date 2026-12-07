"""Opt-in, single-lesson booking; orders remain owned by core.payments."""
import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class LessonBookingOffer(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    profile = models.ForeignKey("scheduling.SchedulingProfile", on_delete=models.PROTECT)
    title = models.CharField(max_length=100)
    service = models.ForeignKey("scheduling.LessonService", on_delete=models.PROTECT)
    teacher = models.ForeignKey("scheduling.LessonTeacher", on_delete=models.PROTECT)
    location = models.ForeignKey("scheduling.Location", on_delete=models.PROTECT)
    room = models.ForeignKey("scheduling.Room", null=True, blank=True, on_delete=models.PROTECT)
    published = models.BooleanField(default=False)
    public_trials = models.BooleanField(default=False)
    family_booking = models.BooleanField(default=False)
    makeup_eligible = models.BooleanField(default=False)
    notice_hours = models.PositiveSmallIntegerField(default=24, validators=[MaxValueValidator(720)])
    horizon_days = models.PositiveSmallIntegerField(default=60, validators=[MinValueValidator(1), MaxValueValidator(180)])
    interval_minutes = models.PositiveSmallIntegerField(default=30, choices=[(15, "15 minutes"), (30, "30 minutes"), (60, "60 minutes")])
    fee_cents = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(100000)])
    duration_minutes = models.PositiveSmallIntegerField(null=True, blank=True,
        validators=[MinValueValidator(10), MaxValueValidator(180)])

    @property
    def lesson_duration(self):
        return self.duration_minutes if self.duration_minutes is not None else self.service.duration_minutes

    class Meta:
        ordering = ["title", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(notice_hours__lte=720,
            horizon_days__gte=1, horizon_days__lte=180, interval_minutes__in=[15, 30, 60], fee_cents__lte=100000),
            name="lesson_offer_limits_valid")]

    @property
    def price(self):
        return Decimal(self.fee_cents) / 100

    def clean(self):
        if self.room_id and self.profile_id and self.service_id:
            from .room_policy import validate_room
            validate_room(self.profile, self.room, self.service)
        if self.teacher_id and self.profile_id:
            from .teacher_formats import validate_format
            validate_format(self.profile, self.teacher, 'trial')
        if self.service_id and self.profile_id:
            from .program_catalog import validate_service
            validate_service(self.profile, self.service)
        for name in ("service", "teacher", "location"):
            if getattr(self, name + "_id") and getattr(self, name).profile_id != self.profile_id:
                raise ValidationError({name: "Choose a value in this workspace."})
        if self.room_id and self.room.location_id != self.location_id:
            raise ValidationError({"room": "Choose a room at this location."})
        from .program_catalog import teacher_offers
        if self.teacher_id and self.service_id and not teacher_offers(self.teacher, self.service):
            from .terminology import staff_message
            raise ValidationError({"teacher": staff_message(self.profile.school, "This teacher does not offer this service.")})
        if self.published and not (self.public_trials or self.family_booking):
            raise ValidationError("Choose at least one booking audience before publishing.")


class TrialIntake(models.Model):
    """Short-lived, one-browser handoff from an embedded inquiry form."""
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    lead = models.ForeignKey('core.Lead', on_delete=models.PROTECT)
    program = models.ForeignKey('core.SchoolProgram', null=True, blank=True, on_delete=models.PROTECT)
    subject = models.CharField(max_length=100)
    contact = models.JSONField(default=dict)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    browser_hash = models.CharField(max_length=64, blank=True, editable=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class LessonBooking(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    offer = models.ForeignKey(LessonBookingOffer, null=True, blank=True, on_delete=models.PROTECT)
    series = models.ForeignKey("scheduling.LessonSeries", on_delete=models.PROTECT, related_name="self_bookings")
    claim = models.OneToOneField("scheduling.TrialSessionClaim", null=True, blank=True,
        on_delete=models.PROTECT, related_name="booking")
    grant = models.ForeignKey("scheduling.FamilyScheduleGrant", null=True, on_delete=models.PROTECT)
    order = models.OneToOneField("payments.PaymentOrder", null=True, on_delete=models.PROTECT)
    enrollment_submission = models.ForeignKey("core.Submission", null=True, blank=True,
        on_delete=models.PROTECT, related_name="lesson_bookings")
    contact_name = models.CharField(max_length=100)
    contact_email = models.EmailField()
    browser_hash = models.CharField(max_length=64, editable=False)
    intake = models.OneToOneField(TrialIntake, null=True, blank=True, on_delete=models.PROTECT)
    hold_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["series"], condition=models.Q(claim__isnull=True),
            name="legacy_lesson_booking_one_series")]

    @property
    def booked_student(self):
        return self.claim.student if self.claim_id else self.series.student

    @property
    def booked_snapshot(self):
        if not self.claim_id:
            return self.series.snapshot
        current = self.booked_occurrence.series.snapshot
        return {**self.claim.snapshot, **{key: current[key] for key in
            ('teacher', 'location', 'room', 'timezone') if key in current}}

    @property
    def booked_occurrence(self):
        if self.claim_id:
            item = self.claim.occurrence
            while item.replacement_id:
                item = item.replacement
            return item
        from .appointments import current_series
        return current_series(self.series).occurrences.get()

    @property
    def booking_state(self):
        if self.claim_id and self.claim.snapshot.get('payment_review'):
            return 'review'
        if self.claim_id and self.claim.state == "released":
            return "expired"
        if self.claim_id and self.claim.state == "review":
            return "review"
        return self.booked_occurrence.state

    def clean(self):
        if (self.enrollment_submission_id and self.series_id
                and self.enrollment_submission.school_id != self.series.profile.school_id):
            raise ValidationError({"enrollment_submission": "Choose an application in this school."})


class LessonBookingNotice(models.Model):
    """Durable message preview, committed with the schedule change; never falsely 'sent'."""
    booking = models.ForeignKey(LessonBooking, on_delete=models.PROTECT, related_name="notices")
    delivery = models.OneToOneField("scheduling.BookingMessage", null=True, blank=True, on_delete=models.PROTECT)
    event_key = models.CharField(max_length=80)
    recipient = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["booking", "event_key"], name="lesson_notice_event_unique")]
