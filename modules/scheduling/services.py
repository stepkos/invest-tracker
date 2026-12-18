"""Create the default periodic tasks; called by data migrations with historical models."""

from typing import Any

from modules.scheduling.constants import (
    DEFAULT_PERIODIC_TASKS,
    MANUAL_TASK_CLOCKED_TIME,
    SCHEDULE_TIMEZONE,
)
from modules.scheduling.schemas import DefaultPeriodicTask


def create_default_periodic_tasks(apps: Any) -> None:
    """Create each default task that does not exist yet (by name); existing ones are kept."""
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    for spec in DEFAULT_PERIODIC_TASKS:
        if PeriodicTask.objects.filter(name=spec.name).exists():
            continue
        PeriodicTask.objects.create(
            name=spec.name,
            task=spec.task,
            description=spec.description,
            enabled=spec.enabled,
            **schedule_fields(apps, spec),
        )


def schedule_fields(apps: Any, spec: DefaultPeriodicTask) -> dict[str, Any]:
    """The crontab of a scheduled task, or the one-off clocked schedule of a manual one."""
    if spec.is_manual:
        ClockedSchedule = apps.get_model("django_celery_beat", "ClockedSchedule")
        clocked, _ = ClockedSchedule.objects.get_or_create(clocked_time=MANUAL_TASK_CLOCKED_TIME)
        return {"clocked": clocked, "one_off": True}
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
