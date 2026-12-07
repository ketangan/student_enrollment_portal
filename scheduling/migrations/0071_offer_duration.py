from django.db import migrations, models
import django.core.validators
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0070_lessonservice_program"), ("core", "0086_unified_program_catalog")]
    operations = [migrations.AddField(model_name="lessonbookingoffer", name="duration_minutes",
        field=models.PositiveSmallIntegerField(null=True, blank=True, validators=[
            django.core.validators.MinValueValidator(10), django.core.validators.MaxValueValidator(180)])),
        migrations.AddField(model_name="trialintake", name="program",
            field=models.ForeignKey(null=True, blank=True, to="core.schoolprogram",
                on_delete=django.db.models.deletion.PROTECT))]
