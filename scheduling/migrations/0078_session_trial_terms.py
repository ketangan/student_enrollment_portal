from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('scheduling', '0077_occurrence_trial_bookings')]
    operations = [
        migrations.AddField(model_name='schedulingprofile', name='trial_fee_cents',
            field=models.PositiveIntegerField(default=3000,
                validators=[MinValueValidator(50), MaxValueValidator(100000)])),
        migrations.AlterField(model_name='lessonbooking', name='offer',
            field=models.ForeignKey(null=True, blank=True,
                on_delete=django.db.models.deletion.PROTECT, to='scheduling.lessonbookingoffer')),
    ]
