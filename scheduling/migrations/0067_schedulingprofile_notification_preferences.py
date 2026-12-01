from django.db import migrations, models
import scheduling.notification_preferences


class Migration(migrations.Migration):
    dependencies = [('scheduling', '0066_schedulingprofile_payment_confirmations_enabled_and_more')]
    operations = [migrations.AddField(model_name='schedulingprofile', name='notification_preferences',
        field=models.JSONField(default=dict, blank=True,
            validators=[scheduling.notification_preferences.validate_preferences]))]
