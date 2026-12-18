"""Decide at startup whether the daily price sync was missed, so it can be queued now.

Prices count as current when the newest fetched price or FX rate is from the last day the
daily sync should have stored: today once its run time has passed, otherwise yesterday.
Stock exchanges and NBP publish nothing on weekends, so Saturday and Sunday fall back to
Friday. A holiday can queue one sync too many, which only refetches nothing.
"""

import datetime as dt

from django.db.models import Max
from django_celery_beat.models import PeriodicTask

from modules.pricing.constants import FETCHED_SOURCES
from modules.pricing.models import FxRate, PricePoint
from modules.pricing.schemas import CatchUpCheck
from modules.scheduling.constants import DAILY_PRICE_SYNC_TIME, FETCH_PRICES_TASK

SATURDAY = 5


def daily_sync_time() -> dt.time:
    """Time of day of the fetch_prices schedule, as edited in the admin.

    Falls back to DAILY_PRICE_SYNC_TIME without a crontab schedule or when its hour or
    minute is not a single number (e.g. "*/6").
    """
    task = (
        PeriodicTask.objects.filter(task=FETCH_PRICES_TASK, crontab__isnull=False)
        .select_related("crontab")
        .order_by("-enabled", "name")
        .first()
    )
    crontab = task.crontab if task is not None else None
    if crontab is None or not (crontab.hour.isdigit() and crontab.minute.isdigit()):
        return DAILY_PRICE_SYNC_TIME
    return dt.time(int(crontab.hour), int(crontab.minute))


def expected_price_day(now: dt.datetime, sync_time: dt.time) -> dt.date:
    """Last day the daily sync should have stored prices for at `now` (weekends -> Friday)."""
    day = now.date() if now.time() >= sync_time else now.date() - dt.timedelta(days=1)
    while day.weekday() >= SATURDAY:
        day -= dt.timedelta(days=1)
    return day


def last_fetched_day() -> dt.date | None:
    """Newest day with a fetched (not manual) price or FX rate."""
    prices = PricePoint.objects.filter(source__in=FETCHED_SOURCES).aggregate(last=Max("date"))
    rates = FxRate.objects.filter(source__in=FETCHED_SOURCES).aggregate(last=Max("date"))
    days = [day for day in (prices["last"], rates["last"]) if day is not None]
    return max(days, default=None)


def check_prices(now: dt.datetime) -> CatchUpCheck:
    """Whether stored prices reach the day the daily sync should have covered by `now`."""
    return CatchUpCheck(
        expected=expected_price_day(now, daily_sync_time()), last_fetched=last_fetched_day()
    )
