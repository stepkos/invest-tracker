"""Create the default periodic tasks; called by data migrations with historical models."""

from typing import Any

from modules.scheduling.constants import DEFAULT_PERIODIC_TASKS, SCHEDULE_TIMEZONE
from modules.scheduling.schemas import DefaultPeriodicTask


def create_default_periodic_tasks(apps: Any) -> None:
    """Create each default task that does not exist yet (by name); existing ones are kept."""
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    for spec in DEFAULT_PERIODIC_TASKS:
        PeriodicTask.objects.get_or_create(
            name=spec.name,
            defaults={
                "task": spec.task,
                "description": spec.description,
                "one_off": spec.one_off,
                "enabled": spec.enabled,
                **schedule_fields(apps, spec),
            },
        )


def schedule_fields(apps: Any, spec: DefaultPeriodicTask) -> dict[str, Any]:
    """The interval schedule of `spec` when it has `every_seconds`, else its crontab."""
    if spec.every_seconds is not None:
        IntervalSchedule = apps.get_model("django_celery_beat", "IntervalSchedule")
        interval, _ = IntervalSchedule.objects.get_or_create(
            every=spec.every_seconds, period="seconds"
        )
        return {"interval": interval}
    CrontabSchedule = apps.get_model("django_celery_beat", "CrontabSchedule")
    crontab, _ = CrontabSchedule.objects.get_or_create(
        minute=spec.minute,
        hour=spec.hour,
        day_of_week=spec.day_of_week,
        day_of_month="*",
        month_of_year="*",
        timezone=SCHEDULE_TIMEZONE,
    )
    return {"crontab": crontab}


def delete_default_periodic_tasks(apps: Any, names: list[str]) -> None:
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    PeriodicTask.objects.filter(name__in=names).delete()
