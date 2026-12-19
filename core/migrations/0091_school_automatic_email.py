from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0090_school_email_notifications_since')]
    operations = [
        migrations.AddField(
            model_name='school', name='automatic_email_preferences',
            field=models.JSONField(db_default={}, blank=True, editable=False),
        ),
        migrations.AddField(
            model_name='school', name='automatic_email_since',
            field=models.JSONField(default=dict, db_default={}, blank=True, editable=False),
        ),
    ]
