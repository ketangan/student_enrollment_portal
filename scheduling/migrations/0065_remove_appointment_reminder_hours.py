from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0064_schedulingprofile_appointment_reminder_hours_and_more")]

    operations = [
        migrations.RemoveField(model_name="schedulingprofile", name="appointment_reminder_hours"),
    ]
