from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0072_teacher_formats"), ("core", "0086_unified_program_catalog")]
    operations = [
        migrations.AddField(model_name="room", name="equipment", field=models.CharField(blank=True, max_length=1000)),
        migrations.AddField(model_name="room", name="is_active", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="room", name="programs", field=models.ManyToManyField(
            blank=True, related_name="scheduling_rooms", to="core.schoolprogram")),
    ]
