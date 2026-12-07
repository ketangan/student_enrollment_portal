from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0085_email_background_enabled"),
        ("scheduling", "0069_group_class_teacher"),
    ]

    operations = [
        migrations.AddField(
            model_name="lessonservice",
            name="program",
            field=models.ForeignKey(blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lesson_services", to="core.schoolprogram"),
        ),
    ]
