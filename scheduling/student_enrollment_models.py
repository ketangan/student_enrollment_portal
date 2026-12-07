"""Verified identity links, not a second student or enrollment catalog."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class LessonStudentEnrollment(models.Model):
    student = models.ForeignKey("scheduling.LessonStudent", on_delete=models.PROTECT,
        related_name="enrollment_links")
    submission = models.OneToOneField("core.Submission", on_delete=models.PROTECT,
        related_name="scheduling_student_link")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL)
    verified_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.student_id and self.submission_id:
            if self.student.household.profile.school_id != self.submission.school_id:
                raise ValidationError("Student and enrollment must belong to the same school.")
