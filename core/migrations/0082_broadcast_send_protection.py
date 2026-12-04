from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0081_student_tag_archive")]

    operations = [
        migrations.AddField(
            model_name="broadcastmessage", name="send_key",
            field=models.UUIDField(null=True, blank=True, unique=True, editable=False),
        ),
        migrations.AddField(
            model_name="broadcastmessage", name="delivery_state",
            field=models.CharField(max_length=20, default="complete", choices=[
                ("complete", "Complete"), ("started", "Delivery started"), ("review", "Needs review"),
            ]),
        ),
        migrations.AlterField(
            model_name="broadcastrecipient", name="status",
            field=models.CharField(max_length=16, default="sent", choices=[
                ("sent", "Sent"), ("skipped", "Skipped"), ("failed", "Failed"),
                ("pending", "Not attempted"), ("unconfirmed", "Delivery unconfirmed"),
            ]),
        ),
    ]
