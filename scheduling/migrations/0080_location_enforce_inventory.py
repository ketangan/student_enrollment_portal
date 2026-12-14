from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0079_review_import_pending_materials")]
    operations = [migrations.AddField(
        model_name="location", name="enforce_inventory",
        field=models.BooleanField(default=True),
    )]
