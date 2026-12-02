from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0078_alter_schoolemailtemplate_booking_event")]

    operations = [
        migrations.AddField(
            model_name="draftsubmission", name="payment_quote",
            field=models.JSONField(default=dict, blank=True),
        ),
        migrations.AddField(
            model_name="draftsubmission", name="payment_intent_id",
            field=models.CharField(max_length=255, null=True, blank=True, unique=True),
        ),
    ]
