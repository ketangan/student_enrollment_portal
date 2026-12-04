from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0084_email_brand_typography')]
    operations = [
        migrations.AddField(
            model_name='school', name='email_background_enabled',
            field=models.BooleanField(default=True, db_default=True),
        ),
    ]
