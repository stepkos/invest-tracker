"""Shapes of scheduling data that is not stored as its own model."""

from modules.core.schemas import BaseFrozenSchema


class CrontabScheduleSpec(BaseFrozenSchema):
    """A crontab schedule; fields use cron syntax."""

    minute: str
    hour: str
    day_of_week: str = "*"
    day_of_month: str = "*"
    month_of_year: str = "*"


class IntervalScheduleSpec(BaseFrozenSchema):
    """An interval schedule: every `every` `period` (django-celery-beat period name)."""

    every: int
    period: str


class DefaultPeriodicTask(BaseFrozenSchema):
    """A periodic task created by migrate. A `one_off` task runs once when enabled."""

    name: str
    task: str
    description: str
    schedule: CrontabScheduleSpec | IntervalScheduleSpec
    one_off: bool = False
    enabled: bool = True
