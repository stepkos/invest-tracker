"""Names of the Celery tasks and the schedules created on first migrate."""

import datetime as dt

from modules.scheduling.schemas import DefaultPeriodicTask

FETCH_PRICES_TASK = "pricing.fetch_prices"
REBUILD_VALUATIONS_TASK = "valuation.rebuild_valuations"

SCHEDULE_TIMEZONE = "Europe/Warsaw"
# When the daily price sync runs, after the US close; the startup catch-up uses it too.
DAILY_PRICE_SYNC_TIME = dt.time(22, 30)

# Created once by a data migration; edit or disable them in the admin afterwards.
DEFAULT_PERIODIC_TASKS: tuple[DefaultPeriodicTask, ...] = (
    DefaultPeriodicTask(
        name="Daily price sync",
        task=FETCH_PRICES_TASK,
        description="Fetch FX rates and prices, then rebuild daily values.",
        minute=str(DAILY_PRICE_SYNC_TIME.minute),
        hour=str(DAILY_PRICE_SYNC_TIME.hour),
    ),
    DefaultPeriodicTask(
        name="Rebuild all valuations",
        task=REBUILD_VALUATIONS_TASK,
        description="Recompute every daily value. Disabled; run it by hand when needed.",
        minute="0",
        hour="3",
        day_of_week="0",
        enabled=False,
    ),
)
