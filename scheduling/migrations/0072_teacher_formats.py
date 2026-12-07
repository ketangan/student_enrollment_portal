from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('scheduling', '0071_offer_duration')]

    operations = [
        migrations.AddField(model_name='lessonteacher', name='email', field=models.EmailField(blank=True, max_length=254)),
        migrations.AddField(model_name='lessonteacher', name='allows_private', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='lessonteacher', name='allows_trial', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='lessonteacher', name='allows_group', field=models.BooleanField(default=True)),
    ]
