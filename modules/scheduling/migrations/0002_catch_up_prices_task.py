"""Add the manual "Catch up missed price sync" task; existing tasks are kept."""

from django.db import migrations

from modules.scheduling.services import (
    create_default_periodic_tasks,
    delete_default_periodic_tasks,
)


def create(apps, schema_editor):
    create_default_periodic_tasks(apps)


def delete(apps, schema_editor):
    delete_default_periodic_tasks(apps, ["Catch up missed price sync"])


class Migration(migrations.Migration):
    dependencies = [
        ("scheduling", "0001_default_periodic_tasks"),
    ]

    operations = [
        migrations.RunPython(create, delete),
    ]
