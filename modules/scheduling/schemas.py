"""Shapes of scheduling data that is not stored as its own model."""

from modules.core.schemas import BaseFrozenSchema


class DefaultPeriodicTask(BaseFrozenSchema):
    """A schedule created by migrate; crontab fields use cron syntax.

    Without `minute` and `hour` the task is manual: it gets no crontab, only a disabled
    one-off clocked schedule (django-celery-beat needs one), and runs with "Run now".
    """

    name: str
    task: str
    description: str
    minute: str | None = None
    hour: str | None = None
    day_of_week: str = "*"
    enabled: bool = True

    @property
    def is_manual(self) -> bool:
        return self.minute is None or self.hour is None
