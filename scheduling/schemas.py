"""Shapes of scheduling data that is not stored as its own model."""

from pydantic import BaseModel, ConfigDict


class DefaultPeriodicTask(BaseModel):
    """A schedule created on first migrate; crontab fields use cron syntax."""

    model_config = ConfigDict(frozen=True)

    name: str
    task: str
    description: str
    minute: str
    hour: str
    day_of_week: str = "*"
    enabled: bool = True
