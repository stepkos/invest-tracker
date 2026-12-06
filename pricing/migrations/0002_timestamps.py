import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("pricing", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(model_name="pricepoint", old_name="fetched_at", new_name="updated_at"),
        migrations.RenameField(model_name="fxrate", old_name="fetched_at", new_name="updated_at"),
        migrations.AddField(
            model_name="pricepoint",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="fxrate",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
    ]
