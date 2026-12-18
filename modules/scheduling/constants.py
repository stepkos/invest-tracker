"""Names of the Celery tasks, the default schedules and the periodic tasks using them."""

import datetime as dt

from modules.scheduling.schemas import (
    CrontabScheduleSpec,
    DefaultPeriodicTask,
    IntervalScheduleSpec,
)

FETCH_PRICES_TASK = "pricing.fetch_prices"
CATCH_UP_PRICES_TASK = "pricing.catch_up_prices"
REBUILD_VALUATIONS_TASK = "valuation.rebuild_valuations"

SCHEDULE_TIMEZONE = "Europe/Warsaw"
# When the daily price sync runs, after the US close; the startup catch-up uses it too.
DAILY_PRICE_SYNC_TIME = dt.time(22, 30)

# Default schedules (crontabs in SCHEDULE_TIMEZONE).
DAILY_PRICE_SYNC_SCHEDULE = CrontabScheduleSpec(
    minute=str(DAILY_PRICE_SYNC_TIME.minute), hour=str(DAILY_PRICE_SYNC_TIME.hour)
)
WEEKLY_SUNDAY_3AM_SCHEDULE = CrontabScheduleSpec(minute="0", hour="3", day_of_week="0")
EVERY_SECOND_SCHEDULE = IntervalScheduleSpec(every=1, period="seconds")

# Created once by the data migration; edit or disable them in the admin afterwards.
DEFAULT_PERIODIC_TASKS: tuple[DefaultPeriodicTask, ...] = (
    DefaultPeriodicTask(
        name="Daily price sync",
        task=FETCH_PRICES_TASK,
        description="Fetch FX rates and prices, then rebuild daily values.",
        schedule=DAILY_PRICE_SYNC_SCHEDULE,
    ),
    DefaultPeriodicTask(
        name="Rebuild all valuations",
        task=REBUILD_VALUATIONS_TASK,
        description="Recompute every daily value. Disabled; run it by hand when needed.",
        schedule=WEEKLY_SUNDAY_3AM_SCHEDULE,
        enabled=False,
    ),
    DefaultPeriodicTask(
        name="Catch up missed price sync",
        task=CATCH_UP_PRICES_TASK,
        description=(
            "Run catch_up_prices --force: queue the daily price sync if its last run was "
            "missed. One-off: enable it (or use Run now) and it runs once."
        ),
        schedule=EVERY_SECOND_SCHEDULE,
        one_off=True,
        enabled=False,
    ),
)
