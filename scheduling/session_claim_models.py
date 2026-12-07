"""Independent claims on explicit trial occurrences; payment evidence is retained."""
import uuid

from django.core.exceptions import ValidationError
from django.db import models


class TrialSessionClaim(models.Model):
    ACTIVE_STATES = ("held", "confirmed", "review")
    STATES = [("held", "Held"), ("confirmed", "Confirmed"),
              ("released", "Released"), ("review", "Payment review")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    occurrence = models.ForeignKey("scheduling.LessonOccurrence", on_delete=models.PROTECT,
        related_name="trial_claims")
    student = models.ForeignKey("scheduling.LessonStudent", on_delete=models.PROTECT,
        related_name="trial_claims")
    order = models.OneToOneField("payments.PaymentOrder", null=True, blank=True,
        on_delete=models.PROTECT, related_name="trial_session_claim")
    submission_key = models.UUIDField(unique=True, editable=False)
    submission_digest = models.CharField(max_length=64, editable=False)
    state = models.CharField(max_length=9, choices=STATES, default="held")
    hold_until = models.DateTimeField(null=True, blank=True)
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(state__in=["held", "confirmed", "released", "review"]),
                name="trial_claim_state_valid"),
            models.CheckConstraint(condition=~models.Q(state="held") | models.Q(hold_until__isnull=False),
                name="trial_claim_hold_has_expiry"),
            models.UniqueConstraint(fields=["occurrence"], condition=models.Q(state__in=["held", "confirmed", "review"]),
                name="trial_occurrence_one_claim"),
        ]

    def clean(self):
        if not self.occurrence_id:
            return
        series = self.occurrence.series
        if series.session_format != "trial":
            raise ValidationError("Only explicit trial sessions can receive a trial claim.")
        if self.student_id and self.student.household.profile_id != series.profile_id:
            raise ValidationError("Choose a student in this workspace.")
        if self.order_id and (self.order.school_id != series.profile.school_id
                or self.order.purpose != "lesson_booking"):
            raise ValidationError("Choose a lesson payment order in this school.")
