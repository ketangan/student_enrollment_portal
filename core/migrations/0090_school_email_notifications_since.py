from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0089_ops_error_index')]

    operations = [
        migrations.AddField(
            model_name='school',
            name='email_notifications_since',
            field=models.DateTimeField(null=True, editable=False),
        ),
    ]
