import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0074_session_assignments")]
    operations = [
        migrations.CreateModel(name="TrialSessionClaim", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
            ("submission_key", models.UUIDField(editable=False, unique=True)),
            ("submission_digest", models.CharField(editable=False, max_length=64)),
            ("state", models.CharField(choices=[("held", "Held"), ("confirmed", "Confirmed"),
                ("released", "Released"), ("review", "Payment review")], default="held", max_length=9)),
            ("hold_until", models.DateTimeField(blank=True, null=True)),
            ("snapshot", models.JSONField(default=dict)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("occurrence", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                related_name="trial_claims", to="scheduling.lessonoccurrence")),
            ("student", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                related_name="trial_claims", to="scheduling.lessonstudent")),
            ("order", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="trial_session_claim", to="payments.paymentorder")),
        ], options={"constraints": [
            models.CheckConstraint(condition=models.Q(state__in=["held", "confirmed", "released", "review"]),
                name="trial_claim_state_valid"),
            models.CheckConstraint(condition=~models.Q(state="held") | models.Q(hold_until__isnull=False),
                name="trial_claim_hold_has_expiry"),
            models.UniqueConstraint(condition=models.Q(state__in=["held", "confirmed", "review"]),
                fields=("occurrence",), name="trial_occurrence_one_claim"),
        ]}),
    ]
