"""Shapes of scheduling data that is not stored as its own model."""

from modules.core.schemas import BaseFrozenSchema


class DefaultPeriodicTask(BaseFrozenSchema):
    """A schedule created by migrate.

    Set either the crontab fields (`minute`, `hour`, cron syntax) or `every_seconds` for an
    interval schedule. A `one_off` task runs once when enabled, then beat disables it again.
    """

    name: str
    task: str
    description: str
    minute: str | None = None
    hour: str | None = None
    day_of_week: str = "*"
    every_seconds: int | None = None
    one_off: bool = False
    enabled: bool = True
