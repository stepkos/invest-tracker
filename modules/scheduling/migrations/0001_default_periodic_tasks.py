"""Create the default schedules once; later edits in the admin are kept."""

from django.db import migrations

from modules.scheduling.constants import DEFAULT_PERIODIC_TASKS
from modules.scheduling.services import create_default_periodic_tasks


def create_periodic_tasks(apps, schema_editor):
    create_default_periodic_tasks(apps)


def delete_periodic_tasks(apps, schema_editor):
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    PeriodicTask.objects.filter(name__in=[spec.name for spec in DEFAULT_PERIODIC_TASKS]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("django_celery_beat", "0019_alter_periodictasks_options"),
    ]

    operations = [
        migrations.RunPython(create_periodic_tasks, delete_periodic_tasks),
    ]
