"""Shapes of scheduling data that is not stored as its own model."""

from modules.core.schemas import BaseFrozenSchema


class DefaultPeriodicTask(BaseFrozenSchema):
    """A schedule created on first migrate; crontab fields use cron syntax."""

    name: str
    task: str
    description: str
    minute: str
    hour: str
    day_of_week: str = "*"
    enabled: bool = True
