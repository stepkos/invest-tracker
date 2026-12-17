"""Sidebar badges (settings UNFOLD["SIDEBAR"]): each shows only when something needs a look.

Unfold calls them by import path on every admin page, so each is one small query. They
return None to hide the badge.
"""

import datetime as dt

from django.http import HttpRequest
from django_celery_results.models import TaskResult

from modules.bonds.constants import CPI_LAG_MONTHS, INFLATION_INDEXED_TYPES
from modules.bonds.models import BondSeries, InflationReading
from modules.bonds.utils import add_months
from modules.core.utils import get_local_date, get_local_datetime
from modules.dashboard.constants import FAILED_TASKS_WINDOW_DAYS, SNAPSHOT_REMINDER_DAYS
from modules.portfolio.models import Snapshot
from modules.valuation.models import DailyValuation


def snapshot_age(request: HttpRequest) -> str | None:
    """Days since the latest snapshot, once it is older than SNAPSHOT_REMINDER_DAYS."""
    latest = Snapshot.objects.order_by("-taken_on").values_list("taken_on", flat=True).first()
    if latest is None:
        return None
    days = (get_local_date() - latest).days
    return f"{days}d" if days > SNAPSHOT_REMINDER_DAYS else None


def missing_values(request: HttpRequest) -> str | None:
    """Holdings without a value (missing price or FX rate) on the latest valued day."""
    rows = DailyValuation.objects.all()
    last = rows.last_date()
    if last is None:
        return None
    count = rows.on(last).without_value().count()
    return str(count) if count else None


def stale_prices(request: HttpRequest) -> str | None:
    """Assets valued with a stale price (older than STALE_PRICE_DAYS) on the latest valued day."""
    rows = DailyValuation.objects.all()
    last = rows.last_date()
    if last is None:
        return None
    count = rows.on(last).stale_prices().values("holding__asset").distinct().count()
    return str(count) if count else None


def stale_fx_rates(request: HttpRequest) -> str | None:
    """Currencies whose FX rate is older than STALE_FX_RATE_DAYS on the latest valued day."""
    rows = DailyValuation.objects.all()
    last = rows.last_date()
    if last is None:
        return None
    count = rows.on(last).stale_fx_rates().values("price_currency").distinct().count()
    return str(count) if count else None


def failed_tasks(request: HttpRequest) -> str | None:
    """Celery runs that failed in the last FAILED_TASKS_WINDOW_DAYS."""
    since = get_local_datetime() - dt.timedelta(days=FAILED_TASKS_WINDOW_DAYS)
    count = TaskResult.objects.filter(status="FAILURE", date_done__gte=since).count()
    return str(count) if count else None


def inflation_due(request: HttpRequest) -> str | None:
    """'due' when inflation-indexed bonds are held and this month's CPI reading is missing.

    Interest periods starting this month use the reading from CPI_LAG_MONTHS earlier,
    which GUS has published long before.
    """
    if not BondSeries.objects.filter(bond_type__in=INFLATION_INDEXED_TYPES).exists():
        return None
    today = get_local_date()
    year, month = add_months(today.year, today.month, -CPI_LAG_MONTHS)
    known = InflationReading.objects.filter(year=year, month=month).exists()
    return None if known else "due"
