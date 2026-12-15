"""Names of the Celery tasks and the schedules created on first migrate."""

from scheduling.schemas import DefaultPeriodicTask

FETCH_PRICES_TASK = "pricing.fetch_prices"
REBUILD_VALUATIONS_TASK = "valuation.rebuild_valuations"

SCHEDULE_TIMEZONE = "Europe/Warsaw"

# Created once by a data migration; edit or disable them in the admin afterwards.
DEFAULT_PERIODIC_TASKS: tuple[DefaultPeriodicTask, ...] = (
    {
        "name": "Daily price sync",
        "task": FETCH_PRICES_TASK,
        "description": "Fetch FX rates and prices, then rebuild daily values.",
        "minute": "30",
        "hour": "22",
        "day_of_week": "*",
        "enabled": True,
    },
    {
        "name": "Rebuild all valuations",
        "task": REBUILD_VALUATIONS_TASK,
        "description": "Recompute every daily value. Disabled; run it by hand when needed.",
        "minute": "0",
        "hour": "3",
        "day_of_week": "0",
        "enabled": False,
    },
)
