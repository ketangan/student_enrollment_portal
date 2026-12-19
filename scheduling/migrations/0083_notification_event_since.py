from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('scheduling', '0082_rollback_writer_defaults')]

    operations = [
        migrations.AddField(
            model_name='schedulingprofile',
            name='notification_event_since',
            field=models.JSONField(default=dict, db_default={}, blank=True, editable=False),
        ),
    ]
