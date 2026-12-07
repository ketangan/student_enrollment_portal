from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0075_trial_session_claims")]
    operations = [
        migrations.AddField(model_name="session", name="class_name",
            field=models.CharField(blank=True, max_length=100)),
        migrations.AddField(model_name="requestparticipant", name="student",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="group_participations", to="scheduling.lessonstudent")),
    ]
