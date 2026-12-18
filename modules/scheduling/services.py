"""Create the default periodic tasks; called by the data migration with historical models."""

from typing import Any

from modules.scheduling.constants import DEFAULT_PERIODIC_TASKS, SCHEDULE_TIMEZONE
from modules.scheduling.schemas import CrontabScheduleSpec, IntervalScheduleSpec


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
                **schedule_fields(apps, spec.schedule),
            },
        )


def schedule_fields(
    apps: Any, schedule: CrontabScheduleSpec | IntervalScheduleSpec
) -> dict[str, Any]:
    """PeriodicTask fields pointing at the stored crontab or interval of `schedule`."""
    if isinstance(schedule, IntervalScheduleSpec):
        IntervalSchedule = apps.get_model("django_celery_beat", "IntervalSchedule")
        interval, _ = IntervalSchedule.objects.get_or_create(
            every=schedule.every, period=schedule.period
        )
        return {"interval": interval}
    CrontabSchedule = apps.get_model("django_celery_beat", "CrontabSchedule")
    crontab, _ = CrontabSchedule.objects.get_or_create(
        **schedule.model_dump(), timezone=SCHEDULE_TIMEZONE
    )
    return {"crontab": crontab}


def delete_default_periodic_tasks(apps: Any) -> None:
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    PeriodicTask.objects.filter(name__in=[spec.name for spec in DEFAULT_PERIODIC_TASKS]).delete()
