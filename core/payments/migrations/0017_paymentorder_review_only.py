from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0016_terminal_payment_descriptions")]

    operations = [
        migrations.AddField(
            model_name="paymentorder", name="review_only",
            field=models.BooleanField(default=False, editable=False),
        ),
    ]
