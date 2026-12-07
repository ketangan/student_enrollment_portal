import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("scheduling", "0073_room_programs"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(model_name="lessonseries", name="student",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                to="scheduling.lessonstudent")),
        migrations.AddField(model_name="lessonseries", name="session_format",
            field=models.CharField(blank=True, default="", max_length=7,
                choices=[("", "Legacy"), ("private", "Private"), ("trial", "Trial")])),
        migrations.AddConstraint(model_name="lessonseries",
            constraint=models.CheckConstraint(condition=models.Q(session_format__in=["", "private", "trial"]),
                name="lesson_series_format_valid")),
        migrations.AddConstraint(model_name="lessonseries",
            constraint=models.CheckConstraint(condition=~models.Q(session_format="trial") | models.Q(student__isnull=True),
                name="trial_series_no_student")),
        migrations.AddField(model_name="lessonoccurrence", name="student",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="assigned_occurrences", to="scheduling.lessonstudent")),
        migrations.CreateModel(name="LessonStudentEnrollment", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("verified_at", models.DateTimeField(auto_now_add=True)),
            ("student", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                related_name="enrollment_links", to="scheduling.lessonstudent")),
            ("submission", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,
                related_name="scheduling_student_link", to="core.submission")),
            ("verified_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                to=settings.AUTH_USER_MODEL)),
        ]),
    ]
