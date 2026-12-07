from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0085_email_background_enabled")]
    operations = [migrations.AddField(model_name="school", name="unified_program_catalog",
        field=models.BooleanField(default=False)),
        migrations.AddField(model_name="schoolprogram", name="public_forms_enabled",
            field=models.BooleanField(default=True))]
