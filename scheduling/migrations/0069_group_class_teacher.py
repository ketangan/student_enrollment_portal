from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0068_demo_trial_checkout")]

    operations = [
        migrations.AddField(model_name="session", name="teacher", field=models.ForeignKey(
            to="scheduling.lessonteacher", null=True, blank=True, related_name="class_sessions",
            on_delete=django.db.models.deletion.PROTECT)),
        migrations.AddField(model_name="session", name="lesson_service", field=models.ForeignKey(
            to="scheduling.lessonservice", null=True, blank=True, on_delete=django.db.models.deletion.PROTECT)),
        migrations.AddField(model_name="session", name="teacher_snapshot",
            field=models.JSONField(default=dict, blank=True, editable=False)),
        migrations.AddConstraint(model_name="session", constraint=models.CheckConstraint(
            condition=(models.Q(teacher__isnull=True, lesson_service__isnull=True)
                | models.Q(teacher__isnull=False, lesson_service__isnull=False)), name="session_teacher_service_pair")),
    ]
