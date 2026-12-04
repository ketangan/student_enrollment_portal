from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0080_student_tags")]

    operations = [
        migrations.AddField(
            model_name="studenttag", name="is_archived",
            field=models.BooleanField(default=False),
        ),
    ]
