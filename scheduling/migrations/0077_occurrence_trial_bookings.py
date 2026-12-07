from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0076_group_student_links")]
    operations = [
        migrations.AddField(model_name="lessonbooking", name="claim",
            field=models.OneToOneField(null=True, blank=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="booking", to="scheduling.trialsessionclaim")),
        migrations.AlterField(model_name="lessonbooking", name="series",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                related_name="self_bookings", to="scheduling.lessonseries")),
        migrations.AddConstraint(model_name="lessonbooking",
            constraint=models.UniqueConstraint(fields=["series"], condition=models.Q(claim__isnull=True),
                name="legacy_lesson_booking_one_series")),
    ]
